"""Fog Mode — probabilistic connection-risk engine (AWS Lambda).

The deterministic "55 minutes late" is not the answer in fog: delay grows
and transfer time varies. This engine Monte-Carlo simulates the night
(20,000 runs, seeded => reproducible) and returns P(make the connection),
slack percentiles, and sensitivity to further delay.

Alerting uses hysteresis: notify only when the verdict band changes AND
the next check confirms it. Patchy updates therefore cannot spam the
traveller. EventBridge cleans up old trip states;
DynamoDB stores the last confirmed band; SNS sends the rare real alert.

POST /simulate {"arrival":"21:10","departure":"23:05","delay":55,
                "fog":"dense","platform":15,"extra":10,"backup":"06:15"}
"""

import json
import os
import random
import re
import time
import uuid
from decimal import Decimal
from pathlib import Path

import boto3
from aws_lambda_powertools import Logger

logger = Logger(service="fog-mode")

FOG = {  # (mean, sd) of *additional* delay growth, minutes
    "clear": (2, 3),
    "light": (8, 7),
    "dense": (18, 14),
    "severe": (32, 24),
}
BANDS = [(0.90, "SAFE"), (0.70, "TIGHT"), (0.40, "RISKY"), (0.0, "PLAN_B")]


def _mins(t):
    h, m = map(int, t.split(":"))
    return h * 60 + m


def band(p):
    return next(name for floor, name in BANDS if p >= floor)


def simulate(
    arrival,
    departure,
    delay=0,
    fog="dense",
    platform=15,
    extra=10,
    runs=20000,
    seed=42,
    backup_gap=None,
):
    arr, dep = _mins(arrival), _mins(departure)
    if dep < arr:
        dep += 1440  # connection leaves after midnight
    fog_mean, fog_sd = FOG[fog]
    transfer = platform + extra
    rng = random.Random(seed)
    slacks = sorted(
        dep
        - arr
        - delay
        - max(0.0, rng.gauss(fog_mean, fog_sd))  # fog delay only grows
        - max(3.0, rng.gauss(transfer, 4))  # platform/crowd/luggage
        for _ in range(runs)
    )
    p = sum(s > 0 for s in slacks) / runs
    pct = lambda q: round(slacks[int(q * runs)])
    return {
        "p_make_connection": round(p, 3),
        "verdict": band(p),
        "slack_minutes": {"p10": pct(0.10), "p50": pct(0.50), "p90": pct(0.90)},
        "sensitivity": {  # same samples, delay grows further
            "delay_plus_15": round(sum(s > 15 for s in slacks) / runs, 3),
            "delay_plus_30": round(sum(s > 30 for s in slacks) / runs, 3),
        },
        "runs": runs,
        **(
            {
                "backup_probability": round(
                    sum(s > -backup_gap for s in slacks) / runs, 3
                )
            }
            if backup_gap
            else {}
        ),
    }


def alert_decision(confirmed_band, pending_band, new_band):
    """Hysteresis state machine. Returns (alert, confirmed, pending).

    Alert only on a band change confirmed by two consecutive checks.
    A single patchy update that flips back never reaches the traveller.
    """
    if confirmed_band is None:
        return False, new_band, None
    if new_band == confirmed_band:
        return False, confirmed_band, None
    if pending_band == new_band:
        return True, new_band, None
    return False, confirmed_band, new_band


def _dynamo_safe(value):
    """DynamoDB rejects float; convert recursively to Decimal."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _dynamo_safe(v) for k, v in value.items()}
    return value


def reply(data, status=200):
    return dict(
        statusCode=status,
        headers={"Content-Type": "application/json", "Cache-Control": "no-store"},
        body=json.dumps(data),
    )


def sweep(table, now):
    # Manual observations expire. A timer cannot confirm a new observation.
    args = {}
    count = 0
    while True:
        page = table.scan(**args)
        for row in page["Items"]:
            if row.get("pending") and now - 86400 < row["updated"] <= now - 1800:
                try:
                    table.update_item(
                        Key={"trip_id": row["trip_id"]},
                        UpdateExpression="REMOVE pending",
                        ConditionExpression="revision = :rev",
                        ExpressionAttributeValues={":rev": row["revision"]},
                    )
                except table.meta.client.exceptions.ConditionalCheckFailedException:
                    pass
            if row["updated"] <= now - 86400:
                try:
                    table.delete_item(
                        Key={"trip_id": row["trip_id"]},
                        ConditionExpression="revision = :rev",
                        ExpressionAttributeValues={":rev": row["revision"]},
                    )
                    count += 1
                except table.meta.client.exceptions.ConditionalCheckFailedException:
                    pass
        if "LastEvaluatedKey" not in page:
            return count
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def lambda_handler(event, context=None):
    if event.get("requestContext", {}).get("http", {}).get("method") == "GET":
        return dict(
            statusCode=200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            body=Path(__file__).with_name("index.html").read_text(encoding="utf8"),
        )
    table = None
    if os.getenv("TRIPS_TABLE"):
        table = boto3.resource("dynamodb").Table(os.environ["TRIPS_TABLE"])
    now = int(time.time())
    if event.get("source") == "aws.events":
        return reply({"expired": sweep(table, now) if table else 0})
    try:
        b = json.loads(event["body"])
        if not isinstance(b, dict):
            raise ValueError
        for k in ("arrival", "departure", "backup"):
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", b[k]):
                raise ValueError
        for k, limit in [("delay", 1440), ("platform", 120), ("extra", 120)]:
            if type(b[k]) is not int or not 0 <= b[k] <= limit:
                raise ValueError
        if b["fog"] not in FOG or b["departure"] == b["backup"]:
            raise ValueError
        trip = b.get("trip_id")
        if trip is not None and not re.fullmatch("[a-f0-9]{32}", trip):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return reply(
            {
                "error": "Check times, fog and whole minutes. Choose a distinct backup departure."
            },
            400,
        )
    params = {
        k: b[k] for k in ("arrival", "departure", "delay", "fog", "platform", "extra")
    }
    gap = (_mins(b["backup"]) - _mins(b["departure"])) % 1440
    result = simulate(**params, backup_gap=gap)
    result.update(
        backup_gap=gap,
        backend="AWS Lambda"
        if os.getenv("AWS_LAMBDA_FUNCTION_NAME")
        else "Local Python",
    )
    if trip and table is not None:
        key = {"trip_id": trip}
        prev = table.get_item(Key=key, ConsistentRead=True).get("Item", {})
        state = prev if now - prev.get("updated", 0) < 86400 else {}
        if (
            type(b.get("observed")) is not int
            or not now - 3600 <= b["observed"] <= now + 60
        ):
            return reply({"error": "Check your device clock and report time."}, 400)
        if state.get("observed", 0) >= b["observed"]:
            return reply({"error": "Already recorded. Wait for a newer report."}, 409)
        alert, confirmed, pending = alert_decision(
            state.get("confirmed"),
            state.get("pending") if now - state.get("updated", 0) < 1800 else None,
            result["verdict"],
        )
        condition = dict(ConditionExpression="attribute_not_exists(trip_id)")
        if prev:
            condition = dict(
                ConditionExpression="revision = :old",
                ExpressionAttributeValues={":old": prev["revision"]},
            )
        try:
            table.put_item(
                Item=dict(
                    **key,
                    updated=now,
                    observed=b["observed"],
                    revision=uuid.uuid4().hex,
                    confirmed=confirmed,
                    pending=pending,
                ),
                **condition,
            )
        except table.meta.client.exceptions.ConditionalCheckFailedException:
            return reply(
                {"error": "Concurrent update. Check the latest delay and retry."}, 409
            )
        result.update(alert=alert, pending=pending, confirmed=confirmed)
        if alert and os.getenv("ALERT_TOPIC"):
            try:
                boto3.client("sns").publish(
                    TopicArn=os.environ["ALERT_TOPIC"],
                    Message=f"Fog Mode demo {trip[:6]} changed to {confirmed}",
                )
            except Exception:  # state is saved; never turn a publish failure into a 500
                logger.exception("SNS publish failed")
                result["alert_delivered"] = False
    result.update(
        instrumentation="AWS Lambda Powertools · structured logs",
        storage=os.getenv(
            "DEMO_STORAGE", "DynamoDB" if table is not None else "Stateless"
        ),
    )
    logger.info(
        "Connection estimated",
        verdict=result["verdict"],
        runs=result["runs"],
        alert=result.get("alert", False),
        storage=result["storage"],
    )
    return reply(result)
