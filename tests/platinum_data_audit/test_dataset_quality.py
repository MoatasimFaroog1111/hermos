import pytest

pytest.importorskip("pandas", reason="optional platinum rebuild dependencies")
import pandas as pd

from scripts.platinum_data_audit.dataset_decode import decode_chart
from scripts.platinum_data_audit.dataset_quality import prepare_dataset
from tests.platinum_data_audit.test_dataset_decode import chart


def test_bad_ohlc_goes_to_quarantine_without_price_repair():
    payload = chart()
    payload["chart"]["result"][0]["indicators"]["quote"][0]["high"][1] = 1.
    raw = decode_chart(payload, "hourly")
    accepted, quarantined, report = prepare_dataset(raw, "hourly", pd.Timestamp("2026-12-02T12:45Z"))
    assert report["input_rows"] == len(accepted)+len(quarantined)
    assert len(quarantined) == 1
    assert quarantined.high.iloc[0] == raw.high.iloc[1] == 1.
    assert accepted.continuity_segment_strict.nunique() == 2
    assert report["production_ready"] is False


def test_recent_hourly_bars_and_intrabar_quote_are_excluded():
    raw = decode_chart(chart(["2026-12-02T10:00Z", "2026-12-02T12:00Z", "2026-12-02T12:32:10Z"]), "hourly")
    accepted, quarantined, _ = prepare_dataset(raw, "hourly", pd.Timestamp("2026-12-02T12:45Z"))
    assert len(accepted) == 1
    assert "potentially_incomplete" in set(quarantined.quality_reason)
    assert "nonminute_quote_timestamp" in set(quarantined.quality_reason)


def test_half_hour_bars_are_retained_and_zero_volume_is_not_filled():
    payload = chart()
    payload["chart"]["result"][0]["indicators"]["quote"][0]["volume"][1] = 0
    accepted, quarantined, _ = prepare_dataset(decode_chart(payload,"hourly"), "hourly", pd.Timestamp("2026-12-02T12:45Z"))
    assert quarantined.empty
    assert len(accepted) == 3
    assert accepted.volume.iloc[1] == 0
    assert (accepted.timestamp_utc.dt.minute == 30).all()


def test_template_adjacency_does_not_change_strict_default_or_claim_calendar():
    times = ["2026-11-30T21:00Z", "2026-11-30T23:00Z"]
    accepted, _, report = prepare_dataset(decode_chart(chart(times),"hourly"), "hourly", pd.Timestamp("2026-12-02T12:45Z"))
    assert accepted.continuity_segment_strict.nunique() == 2
    assert accepted.continuity_segment_template_unverified.nunique() == 1
    assert not report["historical_calendar_verified"]


def test_duplicate_identical_row_is_traced_and_removed_once():
    times = ["2026-11-30T10:00Z", "2026-11-30T10:00Z", "2026-11-30T11:00Z"]
    accepted, quarantined, report = prepare_dataset(decode_chart(chart(times),"hourly"), "hourly", pd.Timestamp("2026-12-02T12:45Z"))
    assert len(accepted) == 2
    assert len(quarantined) == 1
    assert quarantined.quality_reason.iloc[0] == "exact_duplicate"


def test_last_daily_bar_is_conservatively_excluded():
    raw = decode_chart(chart(["2026-11-30T05:00Z", "2026-12-01T05:00Z"], "daily"), "daily")
    accepted, quarantined, report = prepare_dataset(raw, "daily", pd.Timestamp("2026-12-02T12:45Z"))
    assert len(accepted) == 1
    assert quarantined.quality_reason.iloc[0] == "potentially_incomplete_daily_tail"
    assert not report["bar_completion_certified"]


def test_naive_capture_time_rejected():
    with pytest.raises(ValueError, match="timezone"):
        prepare_dataset(decode_chart(chart(), "hourly"), "hourly", pd.Timestamp("2026-12-02"))


@pytest.mark.parametrize("columns", [["volume"], ["open", "high", "low", "close"]])
def test_boolean_quote_cells_are_quarantined_not_converted_to_prices(columns):
    payload = chart()
    for column in columns:
        payload["chart"]["result"][0]["indicators"]["quote"][0][column][0] = True
    accepted, quarantined, _ = prepare_dataset(decode_chart(payload,"hourly"), "hourly", pd.Timestamp("2026-12-02T12:45Z"))
    assert len(accepted) == 2
    assert quarantined.quality_reason.iloc[0] == "invalid_numeric"
