"""Verify required capture artifacts and exact observed-price lineage."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from .dataset_decode import COLUMNS, decode_chart
from .source_evidence import SOURCE_URLS

FILES = {"raw.json", "research.csv", "quarantine.csv"}
SUCCESS = {"rebuilt_research_only", "rebuilt_no_accepted_rows"}


def _digest(root: Path, path: Path) -> str:
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("artifact outside bundle")
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as error:
        raise ValueError("missing artifact checksum target") from error


def _lineage(accepted: pd.DataFrame, quarantine: pd.DataFrame, raw: pd.DataFrame) -> None:
    columns = raw.columns.tolist()
    records = accepted[columns].to_dict("records")+quarantine[columns].to_dict("records")
    combined = pd.DataFrame.from_records(records, columns=columns).sort_values("source_position")
    expected = raw.sort_values("source_position")
    if not np.array_equal(combined.source_position.to_numpy(), expected.source_position.to_numpy()):
        raise ValueError("source-row lineage mismatch")
    for column in (*COLUMNS, "source_epoch"):
        if not np.array_equal(combined[column].to_numpy(dtype=float), expected[column].to_numpy(dtype=float), equal_nan=True):
            raise ValueError("raw price/epoch lineage mismatch")
    actual_times = pd.to_datetime(combined.timestamp_utc, utc=True, format="mixed")
    if not np.array_equal(actual_times.to_numpy(), expected.timestamp_utc.to_numpy()):
        raise ValueError("timestamp lineage mismatch")
    for column in ("vendor_date_label", "exchange_timezone"):
        if combined[column].astype(str).tolist() != expected[column].astype(str).tolist():
            raise ValueError("vendor label lineage mismatch")
    if not accepted.quality_reason.eq("accepted_research_only").all() or quarantine.quality_reason.eq("accepted_research_only").any():
        raise ValueError("contradictory quality partition")


def verify_bundle(output: Path) -> None:
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("production_ready") is not False:
        raise ValueError("contradictory production status")
    successes = 0
    for frequency in ("daily", "hourly"):
        record = manifest["datasets"][frequency]
        hashes = record.get("artifact_hashes")
        status = record.get("status")
        if not isinstance(hashes, dict) or not set(hashes).issubset(FILES):
            raise ValueError("invalid artifact checksum set")
        if status in SUCCESS and (set(hashes) != FILES or not isinstance(record.get("quality"), dict)):
            raise ValueError("required artifact checksum or quality metadata missing")
        if status not in SUCCESS and (status not in {"capture_failed", "invalid_capture"} or "quality" in record or any((output/frequency/name).exists() for name in ("research.csv", "quarantine.csv"))):
            raise ValueError("contradictory dataset status or files")
        if (output/frequency/"raw.json").exists() and "raw.json" not in hashes:
            raise ValueError("raw checksum missing")
        for name, expected in hashes.items():
            if _digest(output, output/frequency/name) != expected:
                raise ValueError("artifact checksum mismatch")
        if status not in SUCCESS:
            continue
        quality = record["quality"]
        for name in ("input_rows", "accepted_rows", "quarantined_rows"):
            if type(quality.get(name)) is not int or quality[name] < 0:
                raise ValueError("invalid quality counts")
        if (status == "rebuilt_research_only") != (quality["accepted_rows"] > 0):
            raise ValueError("contradictory accepted-row status")
        successes += status == "rebuilt_research_only"
        accepted = pd.read_csv(output/frequency/"research.csv", float_precision="round_trip")
        quarantine = pd.read_csv(output/frequency/"quarantine.csv", float_precision="round_trip")
        if len(accepted) != quality["accepted_rows"] or len(quarantine) != quality["quarantined_rows"] or len(accepted)+len(quarantine) != quality["input_rows"]:
            raise ValueError("row-count reconciliation failed")
        raw = decode_chart(json.loads((output/frequency/"raw.json").read_bytes()), frequency)
        _lineage(accepted, quarantine, raw)
        counts = dict(Counter([*accepted.quality_reason, *quarantine.quality_reason]))
        if counts != quality["reason_counts"]:
            raise ValueError("quality-reason reconciliation failed")
    expected_status = "rebuilt_research_only" if successes == 2 else "partial_rebuild" if successes else "blocked_no_data"
    if manifest["status"] != expected_status:
        raise ValueError("contradictory bundle status")
    evidence = manifest.get("source_documentation", {})
    if evidence != {"status": "not_requested"}:
        evidence_path = output/"source_documentation"/"evidence.json"
        if not evidence_path.is_file() or json.loads(evidence_path.read_text(encoding="utf-8")) != evidence:
            raise ValueError("source evidence metadata mismatch")
        for name, record in evidence.items():
            if name not in SOURCE_URLS:
                raise ValueError("unexpected source evidence")
            if "content_sha256" in record and _digest(output, output/"source_documentation"/f"{name}.body") != record["content_sha256"]:
                raise ValueError("source document checksum mismatch")
