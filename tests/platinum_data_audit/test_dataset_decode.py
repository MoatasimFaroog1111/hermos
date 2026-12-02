import copy

import pytest

pytest.importorskip("pandas", reason="optional platinum rebuild dependencies")
import pandas as pd

from scripts.platinum_data_audit.dataset_decode import decode_chart


def chart(times=None, frequency="hourly"):
    times = times or ["2026-11-30T10:30Z", "2026-11-30T11:30Z", "2026-11-30T12:30Z"]
    epochs = [int(pd.Timestamp(t).timestamp()) for t in times]
    n = len(times)
    return {"chart": {"error": None, "result": [{"meta": {
        "symbol": "PL=F", "instrumentType": "FUTURE", "currency": "USD",
        "exchangeTimezoneName": "America/New_York", "dataGranularity": "1d" if frequency=="daily" else "60m"},
        "timestamp": epochs, "indicators": {"quote": [{"open": [100.]*n, "high": [102.]*n,
        "low": [98.]*n, "close": [101.]*n, "volume": [10]*n}]}}]}}


def test_half_hour_epochs_and_null_values_are_preserved_not_filled():
    payload = chart()
    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"][1] = None
    before = copy.deepcopy(payload)
    result = decode_chart(payload, "hourly")
    assert result.timestamp_utc.iloc[0] == pd.Timestamp("2026-11-30T10:30Z")
    assert result.source_epoch.iloc[0] == payload["chart"]["result"][0]["timestamp"][0]
    assert pd.isna(result.close.iloc[1])
    assert payload == before


@pytest.mark.parametrize("field,value", [("symbol", "GC=F"), ("currency", "EUR"),
    ("instrumentType", "EQUITY"), ("exchangeTimezoneName", "Bogus/Zone"), ("dataGranularity", "1d")])
def test_wrong_metadata_cannot_enter_hourly_dataset(field, value):
    payload = chart()
    payload["chart"]["result"][0]["meta"][field] = value
    with pytest.raises(ValueError):
        decode_chart(payload, "hourly")


def test_mismatched_array_lengths_fail_instead_of_silently_aligning():
    payload = chart()
    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"].pop()
    with pytest.raises(ValueError, match="length"):
        decode_chart(payload, "hourly")


def test_conflicting_timestamp_duplicates_fail():
    payload = chart(["2026-11-30T10:30Z", "2026-11-30T10:30Z"])
    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"][1] = 101.5
    with pytest.raises(ValueError, match="conflicting"):
        decode_chart(payload, "hourly")


def test_invalid_timestamp_not_dropped():
    payload = chart()
    payload["chart"]["result"][0]["timestamp"][0] = None
    with pytest.raises(ValueError, match="timestamp"):
        decode_chart(payload, "hourly")


def test_daily_vendor_date_keeps_exchange_timezone_and_raw_epoch():
    payload = chart(["2026-11-30T05:00Z", "2026-12-01T05:00Z"], "daily")
    result = decode_chart(payload, "daily")
    assert result.vendor_date_label.iloc[0] == "2026-11-30"
    assert result.timestamp_utc.iloc[0].hour == 5


def test_daily_different_epochs_for_same_vendor_date_fail():
    payload = chart(["2026-11-30T05:00Z", "2026-11-30T13:00Z"], "daily")
    with pytest.raises(ValueError, match="daily date"):
        decode_chart(payload, "daily")


@pytest.mark.parametrize("indicators", [None, [], "bad"])
def test_malformed_indicators_are_explicit_validation_failures(indicators):
    payload = chart()
    payload["chart"]["result"][0]["indicators"] = indicators
    with pytest.raises(ValueError, match="indicators"):
        decode_chart(payload, "hourly")
