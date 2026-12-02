"""Deterministic observational quarantine; no market-price repairs."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .dataset_decode import COLUMNS
from .session_hypotheses import classify_hourly_intervals, daily_gap_diagnostics


def prepare_dataset(raw: pd.DataFrame, frequency: str,
                    inspected_at: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    inspected_at = pd.Timestamp(inspected_at)
    if inspected_at.tzinfo is None:
        raise ValueError("timezone-aware inspection time required")
    if frequency not in ("daily", "hourly") or raw.empty:
        raise ValueError("unsupported frequency or empty observations")
    data = raw.copy(deep=True).reset_index(drop=True)
    values = data[list(COLUMNS)]
    valid = np.isfinite(values).all(axis=1) & values[["open","high","low","close"]].gt(0).all(axis=1) & values.volume.ge(0)
    inverted = values.high.lt(values.low)
    outside = values.open.lt(values.low) | values.open.gt(values.high) | values.close.lt(values.low) | values.close.gt(values.high)
    duplicate = data.source_epoch.duplicated()
    future = data.timestamp_utc.gt(inspected_at)
    quote_snapshot = data.timestamp_utc.ne(data.timestamp_utc.dt.floor("min")) if frequency == "hourly" else pd.Series(False, index=data.index)
    if frequency == "hourly":
        incomplete = inspected_at-data.timestamp_utc < pd.Timedelta(minutes=75)
        tail_reason = "potentially_incomplete"
    else:
        incomplete = data.source_epoch.eq(data.source_epoch.max())
        tail_reason = "potentially_incomplete_daily_tail"
    data["quality_reason"] = np.select([~valid, inverted, outside, duplicate, future, quote_snapshot, incomplete],
        ["invalid_numeric", "inverted_range", "ohlc_outside_range", "exact_duplicate", "future_timestamp", "nonminute_quote_timestamp", tail_reason],
        default="accepted_research_only")
    # Identical duplicates are not missing observations; malformed unique bars
    # must break continuity after quarantine.
    data["observation_index"] = (~duplicate).cumsum()-1
    accepted = data.loc[data.quality_reason.eq("accepted_research_only")].copy()
    quarantine = data.loc[~data.quality_reason.eq("accepted_research_only")].copy()
    interval_report = {}
    if len(accepted):
        accepted = accepted.reset_index(drop=True)
        adjacent = accepted.observation_index.diff().eq(1)
        delta = accepted.timestamp_utc.diff()
        if frequency == "hourly":
            interval_report, intervals = classify_hourly_intervals(accepted.timestamp_utc)
            labels = pd.Series(["start", *intervals.classification.tolist()], index=accepted.index)
            strict = delta.eq(pd.Timedelta(hours=1)) & adjacent
            template = adjacent & (delta.eq(pd.Timedelta(hours=1)) | labels.isin([
                "maintenance_template_consistent_unverified", "weekend_template_consistent_unverified"]))
        else:
            interval_report, _ = daily_gap_diagnostics(accepted.timestamp_utc)
            strict = delta.le(pd.Timedelta(days=4)) & adjacent
            template = strict
            labels = pd.Series("daily_observed_adjacency_unverified", index=accepted.index)
            labels.iloc[0] = "start"
        accepted["continuity_segment_strict"] = (~strict).cumsum().astype(int)
        accepted["continuity_segment_template_unverified"] = (~template).cumsum().astype(int)
        accepted["preceding_interval_classification"] = labels
    else:
        accepted["continuity_segment_strict"] = pd.Series(dtype=int)
        accepted["continuity_segment_template_unverified"] = pd.Series(dtype=int)
        accepted["preceding_interval_classification"] = pd.Series(dtype=str)
    report = {"frequency": frequency, "input_rows": len(data), "accepted_rows": len(accepted),
              "quarantined_rows": len(quarantine),
              "reason_counts": {str(k): int(v) for k,v in data.quality_reason.value_counts().items()},
              "price_repairs": 0, "imputed_rows": 0, "resampled_rows": 0,
              "zero_volume_retained": int(accepted.volume.eq(0).sum()),
              "first_accepted_timestamp": accepted.timestamp_utc.min().isoformat() if len(accepted) else None,
              "last_accepted_timestamp": accepted.timestamp_utc.max().isoformat() if len(accepted) else None,
              "strict_segments": int(accepted.continuity_segment_strict.nunique()),
              "template_unverified_segments": int(accepted.continuity_segment_template_unverified.nunique()),
              "default_adjacency": "continuity_segment_strict",
              "historical_calendar_verified": False, "bar_completion_certified": False,
              "roll_methodology_verified": False, "production_ready": False,
              "interval_diagnostics": interval_report,
              "daily_time_semantics": "vendor date label, not verified information availability",
              "hourly_maturity_policy": "at least 75 minutes old and minute-aligned; conservative research filter, not provider completion certification"}
    return accepted, quarantine, report
