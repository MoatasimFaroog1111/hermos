"""Decode vendor observations without imputation, date shifts or resampling."""
from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

COLUMNS = ("open", "high", "low", "close", "volume")


def decode_chart(payload: dict, frequency: str) -> pd.DataFrame:
    if frequency not in ("daily", "hourly"):
        raise ValueError("unsupported frequency")
    chart = payload.get("chart") if isinstance(payload, dict) else None
    if not isinstance(chart, dict) or chart.get("error") or not isinstance(chart.get("result"), list) or len(chart["result"]) != 1:
        raise ValueError("provider error or invalid chart result")
    result = chart["result"][0]
    if not isinstance(result, dict) or not isinstance(result.get("meta"), dict):
        raise ValueError("invalid provider metadata")
    meta = result["meta"]
    if meta.get("symbol") != "PL=F" or meta.get("instrumentType") != "FUTURE" or meta.get("currency") != "USD":
        raise ValueError("unexpected instrument or currency")
    allowed = {"1d"} if frequency == "daily" else {"60m", "1h"}
    if meta.get("dataGranularity") not in allowed:
        raise ValueError("provider frequency does not match dataset")
    try:
        timezone = ZoneInfo(meta["exchangeTimezoneName"])
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError("invalid exchange timezone") from error
    timestamps = result.get("timestamp")
    if not isinstance(timestamps, list) or not timestamps:
        raise ValueError("empty or invalid timestamp array")
    if any(isinstance(t, bool) or not isinstance(t, (int,float)) or not np.isfinite(t) or t != int(t) or t <= 0 for t in timestamps):
        raise ValueError("invalid timestamp value")
    try:
        times = pd.to_datetime(timestamps, unit="s", utc=True, errors="raise")
    except (ValueError, OverflowError) as error:
        raise ValueError("invalid timestamp range") from error
    indicators = result.get("indicators")
    if not isinstance(indicators, dict):
        raise ValueError("invalid provider indicators")
    quotes = indicators.get("quote")
    if not isinstance(quotes, list) or len(quotes) != 1 or not isinstance(quotes[0], dict):
        raise ValueError("invalid provider quote array")
    quote = quotes[0]
    for column in COLUMNS:
        if not isinstance(quote.get(column), list) or len(quote[column]) != len(times):
            raise ValueError("quote/timestamp array length mismatch")
    data = pd.DataFrame({c: pd.to_numeric(pd.Series(quote[c]).map(
        lambda value: np.nan if isinstance(value, (bool, np.bool_)) else value), errors="coerce") for c in COLUMNS})
    data["source_epoch"] = timestamps
    data["source_position"] = np.arange(len(data))
    data["timestamp_utc"] = times
    data["exchange_timezone"] = str(timezone)
    data["vendor_date_label"] = data.timestamp_utc.dt.tz_convert(timezone).dt.strftime("%Y-%m-%d")
    if data.groupby("source_epoch")[list(COLUMNS)].nunique(dropna=False).gt(1).any().any():
        raise ValueError("conflicting duplicate timestamps")
    if frequency == "daily" and data.groupby("vendor_date_label").source_epoch.nunique().gt(1).any():
        raise ValueError("ambiguous duplicate daily date labels")
    return data.sort_values("source_epoch", kind="stable").reset_index(drop=True)
