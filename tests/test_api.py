import json, time
import boto3
from moto import mock_aws
from app import lambda_handler


def post(**changes):
    req = dict(
        arrival="21:10",
        departure="23:05",
        backup="06:15",
        delay=55,
        platform=15,
        extra=10,
        fog="dense",
    )
    req.update(changes)
    response = lambda_handler({"body": json.dumps(req)})
    return response["statusCode"], json.loads(response["body"])


def test_bad_input():
    for bad in [
        dict(arrival="25:00"),
        dict(delay=-1),
        dict(fog="bad"),
        dict(backup="23:05"),
    ]:
        assert post(**bad)[0] == 400


def test_backup():
    code, data = post()
    assert code == 200 and data["backup_gap"] == 430
    assert data["backup_probability"] >= data["p_make_connection"]


@mock_aws
def test_updates(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("TRIPS_TABLE", "Trips")
    table = boto3.resource("dynamodb").create_table(
        TableName="Trips",
        KeySchema=[dict(AttributeName="trip_id", KeyType="HASH")],
        AttributeDefinitions=[dict(AttributeName="trip_id", AttributeType="S")],
        BillingMode="PAY_PER_REQUEST",
    )
    topic = boto3.client("sns").create_topic(Name="Demo")["TopicArn"]
    monkeypatch.setenv("ALERT_TOPIC", topic)
    now = int(time.time())
    key = {"trip_id": "1" * 32}
    assert not post(**key, observed=now - 3)[1]["alert"]
    assert post(**key, observed=now - 2, delay=85)[1]["pending"] == "PLAN_B"
    assert post(**key, observed=now - 2, delay=85)[0] == 409
    assert post(**key, observed=now - 1, delay=88)[1]["alert"]
    assert not post(**key, observed=now, delay=55)[1]["alert"]
    monkeypatch.setattr(time, "time", lambda: now + 1900)
    lambda_handler({"source": "aws.events"})
    assert "pending" not in table.get_item(Key=key)["Item"]
    monkeypatch.setattr(time, "time", lambda: now + 90000)
    lambda_handler({"source": "aws.events"})
    assert "Item" not in table.get_item(Key=key)
