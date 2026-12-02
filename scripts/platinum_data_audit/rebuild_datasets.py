"""Versioned public-source captures and independent daily/hourly research datasets."""
from __future__ import annotations

import argparse
import hashlib
import json
import ssl
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pandas as pd

from .dataset_decode import decode_chart
from .dataset_quality import prepare_dataset
from .dataset_report import render_rebuild
from .dataset_integrity import verify_bundle
from .session_hypotheses import prospective_policy
from .source_evidence import probe_sources

MAX_CAPTURE_BYTES = 8*1024*1024
ORIGINAL_SHA256 = "85e95ef9f4ed48ad8fc55a890bfc4e08c7b386d2e2adc37bb5646fd2e07d63e1"


def capture_requests(now: pd.Timestamp) -> dict:
    now = pd.Timestamp(now)
    if now.tzinfo is None:
        raise ValueError("timezone-aware capture time required")
    requests = {}
    for frequency, interval, start in (("daily", "1d", pd.Timestamp("1997-10-29", tz="UTC")),
                                        ("hourly", "60m", now-pd.Timedelta(days=729))):
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/PL%3DF?"
               f"period1={int(start.timestamp())}&period2={int(now.timestamp())}&interval={interval}")
        requests[frequency] = {"url": url, "interval": interval, "start": start.isoformat(),
                               "end_exclusive": now.isoformat()}
    return requests


def fetch_body(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "platinum-data-audit/0.2"})
    with urlopen(request, timeout=20, context=ssl.create_default_context()) as response:
        body = response.read(MAX_CAPTURE_BYTES+1)
    if len(body) > MAX_CAPTURE_BYTES:
        raise ValueError("capture exceeds byte budget")
    return body


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf-8")


def _implementation_digest() -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def rebuild(output: Path, *, fetch: Callable[[str], bytes] = fetch_body,
            clock: Callable[[], pd.Timestamp] = lambda: pd.Timestamp(datetime.now(timezone.utc)),
            document_sources: bool = True, original_workbook: Path | None = None) -> dict:
    output = output.resolve()
    checkout = Path(__file__).resolve().parents[2]
    if output.is_relative_to(checkout):
        raise ValueError("raw datasets must remain outside the checkout")
    if output.exists():
        raise FileExistsError("output exists; preserve prior capture")
    started = pd.Timestamp(clock())
    requests = capture_requests(started)
    original = {"status": "unavailable", "archived_sha256": ORIGINAL_SHA256}
    if original_workbook is not None:
        if not original_workbook.is_file():
            raise FileNotFoundError("original workbook path unavailable")
        original.update(status="available", actual_sha256=_digest(original_workbook))
        original["matches_archived_original"] = original["actual_sha256"] == ORIGINAL_SHA256
    output.mkdir(parents=True, exist_ok=False)
    manifest = {"schema_version": "1", "started_at_utc": started.isoformat(),
                "implementation_sha256": _implementation_digest(), "policy_version": "observed-ohlcv-v1",
                "instrument": "Yahoo PL=F futures", "native_currency": "USD",
                "unit_reference": "USD/troy ounce per archived CME product 446 evidence",
                "original_workbook": original, "datasets": {}, "production_ready": False,
                "rebuilt_data_eligible_for_fresh_final_test": False}
    latest_inspected = started
    for frequency, request in requests.items():
        directory = output / frequency
        directory.mkdir()
        receipt = {"request": request, "status": "capture_failed", "artifact_hashes": {}}
        try:
            body = fetch(request["url"])
            if not isinstance(body, bytes) or len(body) > MAX_CAPTURE_BYTES:
                raise ValueError("invalid capture body or byte budget exceeded")
            raw_path = directory / "raw.json"
            raw_path.write_bytes(body)
            receipt["artifact_hashes"]["raw.json"] = _digest(raw_path)
            inspected_at = pd.Timestamp(clock())
            receipt["inspected_at_utc"] = inspected_at.isoformat()
            payload = json.loads(body)
            frame = decode_chart(payload, frequency)
            latest_inspected = max(latest_inspected, frame.timestamp_utc.max())
            meta = payload["chart"]["result"][0]["meta"]
            receipt["vendor_metadata"] = {k: meta[k] for k in ("symbol", "instrumentType", "currency", "dataGranularity", "exchangeTimezoneName", "shortName", "firstTradeDate", "regularMarketTime") if k in meta}
            market_time = meta.get("regularMarketTime")
            if isinstance(market_time, (int,float)):
                latest_inspected = max(latest_inspected, pd.Timestamp(market_time, unit="s", tz="UTC"))
            accepted, quarantine, quality = prepare_dataset(frame, frequency, inspected_at)
            accepted.to_csv(directory / "research.csv", index=False)
            quarantine.to_csv(directory / "quarantine.csv", index=False)
            for filename in ("research.csv", "quarantine.csv"):
                receipt["artifact_hashes"][filename] = _digest(directory / filename)
            content_id = hashlib.sha256(json.dumps(receipt["artifact_hashes"], sort_keys=True).encode()).hexdigest()[:20]
            receipt.update(status="rebuilt_research_only" if len(accepted) else "rebuilt_no_accepted_rows",
                           quality=quality, dataset_id=f"{frequency}-{content_id}")
        except HTTPError as error:
            receipt.update(status="capture_failed", failure_kind="http_error", http_status=error.code)
        except (URLError, OSError):
            receipt.update(status="capture_failed", failure_kind="proxy_or_transport_error")
        except (ValueError, KeyError, TypeError, OverflowError):
            receipt.update(status="invalid_capture", failure_kind="invalid_provider_data")
        manifest["datasets"][frequency] = receipt
        _json(directory / "receipt.json", receipt)
    if document_sources:
        evidence_dir = output / "source_documentation"
        evidence = probe_sources(evidence_dir)
        _json(evidence_dir / "evidence.json", evidence)
        manifest["source_documentation"] = evidence
        chart = evidence.get("yahoo_chart", {}).get("chart_metadata", {})
        if chart.get("last_chart_timestamp_utc"):
            latest_inspected = max(latest_inspected, pd.Timestamp(chart["last_chart_timestamp_utc"]))
    else:
        manifest["source_documentation"] = {"status": "not_requested"}
    completed = pd.Timestamp(clock())
    if completed.tzinfo is None:
        raise ValueError("timezone-aware completion time required")
    manifest["completed_at_utc"] = completed.isoformat()
    manifest["prospective_policy"] = prospective_policy(latest_inspected, completed)
    successful = sum(r["status"] == "rebuilt_research_only" for r in manifest["datasets"].values())
    manifest["status"] = "rebuilt_research_only" if successful == 2 else "partial_rebuild" if successful else "blocked_no_data"
    manifest["remaining_blockers"] = ["Yahoo close/settlement and historical continuous-contract roll policy unverified",
        "complete historical exchange holiday calendar and provider bar-completion semantics unverified",
        "no new model evaluation or production approval"]
    if successful != 2:
        manifest["remaining_blockers"].insert(0, "one or both source captures failed or produced no accepted rows; no complete rebuilt dataset exists")
    if original["status"] == "unavailable":
        manifest["remaining_blockers"].append("original workbook bytes unavailable; exact restoration/comparison not verified")
    manifest["hourly_scope_limitation"] = "fresh rolling 729-day request; does not restore older hourly bars absent from the original archive"
    _json(output / "manifest.json", manifest)
    (output / "REBUILD_REPORT.md").write_text(render_rebuild(manifest), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Immutable daily/hourly PL=F source rebuild; no training")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--original-workbook", type=Path)
    parser.add_argument("--skip-source-documents", action="store_true")
    args = parser.parse_args(argv)
    try:
        manifest = rebuild(args.output, document_sources=not args.skip_source_documents, original_workbook=args.original_workbook)
        verify_bundle(args.output)
        print(json.dumps({"status": manifest["status"], "output": str(args.output), "production_ready": False}))
        return 0 if manifest["status"] == "rebuilt_research_only" else 2
    except (ValueError, FileExistsError, FileNotFoundError) as error:
        print(json.dumps({"status": "blocked", "error": str(error), "production_ready": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
