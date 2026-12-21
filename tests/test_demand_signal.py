from datetime import date, datetime, timezone

import pandas as pd
import pytest

from demand_signal import downloads, hubspot, signals


def payload(days, skip=None):
    dates = pd.date_range("2026-12-01", periods=days, freq="D")
    return {
        "data": [
            {"category": c, "date": d.date().isoformat(), "downloads": 100 + i}
            for i, d in enumerate(dates)
            if i != skip
            for c in ("with_mirrors", "without_mirrors")
        ]
    }


def test_parse_keeps_one_row_per_day_without_mirrors():
    frame = downloads.parse("statsforecast", payload(5))
    assert list(frame.columns) == ["unique_id", "ds", "y"]
    assert frame["y"].tolist() == [100, 101, 102, 103, 104]


def test_parse_refuses_a_series_with_gaps():
    with pytest.raises(ValueError, match="gaps"):
        downloads.parse("statsforecast", payload(5, skip=2))


def test_fetch_rejects_a_bad_package_name():
    with pytest.raises(ValueError):
        downloads.fetch("../etc/passwd")


def flagged():
    return pd.DataFrame(
        {
            "unique_id": ["a"] * 4,
            "ds": pd.to_datetime(["2026-12-01", "2026-12-17", "2026-12-18", "2026-12-19"]),
            "y": [900, 100, 900, 10],
            "TimeGPT": [100] * 4,
            "TimeGPT-lo-99": [50] * 4,
            "TimeGPT-hi-99": [150] * 4,
            "anomaly": [True, False, True, True],
        }
    )


def test_recent_anomalies_keeps_the_lookback_window_and_names_the_direction():
    found = signals.recent_anomalies(flagged(), lookback_days=7)
    assert [(a.day, a.kind) for a in found] == [
        (date(2026, 12, 18), "spike"),
        (date(2026, 12, 19), "drop"),
    ]
    assert (found[0].actual, found[0].low, found[0].high) == (900, 50, 150)


def test_recent_anomalies_refuses_a_band_that_flags_most_days():
    frame = flagged()
    frame["anomaly"] = True
    with pytest.raises(ValueError, match="flagged"):
        signals.recent_anomalies(frame, lookback_days=7)


def test_outlook_compares_the_forecast_with_the_same_number_of_past_days():
    history = pd.DataFrame(
        {"unique_id": "a", "ds": pd.date_range("2026-12-01", periods=4), "y": [1, 1, 10, 10]}
    )
    forecast = pd.DataFrame(
        {"unique_id": "a", "ds": pd.date_range("2026-12-05", periods=2), "TimeGPT": [12.0, 13.0]}
    )
    (o,) = signals.outlooks(history, forecast, horizon=2)
    assert (o.trailing, o.forecast, round(o.change_pct)) == (20, 25, 25)


class FakeSession:
    def __init__(self, existing):
        self.existing, self.created, self.owners = existing, [], []

    def post(self, url, json, headers, timeout):
        assert headers["Authorization"] == "Bearer t"
        if url.endswith("/search"):
            subject = json["filterGroups"][0]["filters"][0]["value"]
            return FakeResponse({"total": int(subject in self.existing)})
        self.created.append(json["properties"]["hs_task_subject"])
        self.owners.append(json["properties"].get("hubspot_owner_id"))
        return FakeResponse({})


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


def test_write_skips_a_task_that_is_already_in_hubspot():
    old = hubspot.anomaly_task(signals.Anomaly("a", date(2026, 12, 18), "spike", 900, 50, 150))
    new = hubspot.outlook_task(signals.Outlook("a", 14, 100, 110), "2026-12-19")
    session = FakeSession(existing={old["properties"]["hs_task_subject"]})
    assert hubspot.HubSpot("t", session).write([old, new]) == 1
    assert session.created == [new["properties"]["hs_task_subject"]]


def test_backtest_error_is_the_average_miss_on_each_window_total():
    cv = pd.DataFrame(
        {
            "unique_id": "a",
            "cutoff": pd.to_datetime(["2026-11-01"] * 2 + ["2026-11-15"] * 2),
            "y": [50, 50, 100, 100],
            "TimeGPT": [60.0, 60.0, 90.0, 70.0],
        }
    )
    assert signals.backtest_errors(cv) == {"a": pytest.approx(20.0)}  # misses of 20% and 20%


def test_outlook_task_says_when_the_change_is_within_the_usual_miss():
    within = hubspot.outlook_task(signals.Outlook("a", 14, 100, 105, backtest_error_pct=20.0), "2026-12-19")
    beyond = hubspot.outlook_task(signals.Outlook("a", 14, 100, 150, backtest_error_pct=20.0), "2026-12-19")
    assert "missed the 14-day total by 20% on average" in within["properties"]["hs_task_body"]
    assert "treat it as flat" in within["properties"]["hs_task_body"]
    assert "treat it as flat" not in beyond["properties"]["hs_task_body"]


def test_due_date_is_two_working_days_out_and_skips_the_weekend():
    thursday = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)
    friday = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
    assert hubspot.due_date(thursday).date() == date(2026, 12, 21)  # Monday
    assert hubspot.due_date(friday).date() == date(2026, 12, 22)  # Tuesday


def test_anomalies_are_high_priority_and_outlooks_medium():
    spike = hubspot.anomaly_task(signals.Anomaly("a", date(2026, 12, 18), "spike", 900, 50, 150))
    outlook = hubspot.outlook_task(signals.Outlook("a", 14, 100, 110), "2026-12-19")
    assert spike["properties"]["hs_task_priority"] == "HIGH"
    assert outlook["properties"]["hs_task_priority"] == "MEDIUM"


def test_write_assigns_the_owner_when_one_is_set():
    task = hubspot.outlook_task(signals.Outlook("a", 14, 100, 110), "2026-12-19")
    session = FakeSession(existing=set())
    hubspot.HubSpot("t", session, owner_id="123").write([task])
    assert session.owners == ["123"]


def test_owner_id_must_be_a_number():
    with pytest.raises(ValueError, match="owner"):
        hubspot.HubSpot("t", FakeSession(existing=set()), owner_id="me@example.com")
