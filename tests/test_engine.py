import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app import simulate, alert_decision


def test_demo_night():
    r55 = simulate("21:10", "23:05", delay=55)  # dense fog, luggage
    r85 = simulate("21:10", "23:05", delay=85)
    assert 0.80 <= r55["p_make_connection"] < 0.95
    assert r85["p_make_connection"] < 0.40
    assert r85["p_make_connection"] < r55["p_make_connection"]


def test_probability_falls_monotonically_with_delay():
    ps = [
        simulate("21:10", "23:05", delay=d)["p_make_connection"]
        for d in (0, 30, 60, 90, 120)
    ]
    assert ps == sorted(ps, reverse=True)


def test_reproducible_same_seed_same_answer():
    assert simulate("21:10", "23:05", delay=55) == simulate("21:10", "23:05", delay=55)


def test_after_midnight_connection():
    r = simulate("23:50", "00:40", delay=0, fog="clear", platform=8, extra=0)
    assert r["p_make_connection"] > 0.95


def test_hysteresis_ignores_single_patchy_flip():
    alert, confirmed, pending = alert_decision("TIGHT", None, "RISKY")
    assert not alert and confirmed == "TIGHT"
    alert, confirmed, pending = alert_decision(confirmed, pending, "TIGHT")
    assert not alert  # flipped back: traveller never spammed


def test_hysteresis_alerts_on_confirmed_change():
    _, confirmed, pending = alert_decision("TIGHT", None, "RISKY")
    alert, confirmed, _ = alert_decision(confirmed, pending, "RISKY")
    assert alert and confirmed == "RISKY"


def test_scheduled_event_does_not_crash():
    from app import lambda_handler

    assert lambda_handler({"source": "aws.events"})["statusCode"] == 200


def test_dynamo_safe_converts_floats():
    from decimal import Decimal
    from app import _dynamo_safe

    out = _dynamo_safe({"p": 0.88, "nested": {"q": 0.5}})
    assert isinstance(out["p"], Decimal) and isinstance(out["nested"]["q"], Decimal)
