import hashlib
import json
from urllib.error import URLError

import pytest

pytest.importorskip("pandas", reason="optional platinum rebuild dependencies")
import pandas as pd

from scripts.platinum_data_audit.rebuild_datasets import rebuild, verify_bundle, capture_requests
from tests.platinum_data_audit.test_dataset_decode import chart


NOW = pd.Timestamp("2026-12-02T12:45Z")


def fetch_fixture(url):
    frequency = "daily" if "interval=1d" in url else "hourly"
    times = ["2026-11-30T05:00Z", "2026-12-01T05:00Z"] if frequency == "daily" else None
    return json.dumps(chart(times, frequency)).encode()


def test_real_decode_and_rebuild_write_independent_hashed_datasets(tmp_path):
    output = tmp_path / "bundle"
    result = rebuild(output, fetch=fetch_fixture, clock=lambda: NOW, document_sources=False)
    assert result["status"] == "rebuilt_research_only"
    assert set(result["datasets"]) == {"daily", "hourly"}
    assert result["datasets"]["daily"]["quality"]["accepted_rows"] == 1
    assert result["datasets"]["hourly"]["quality"]["accepted_rows"] == 3
    assert not result["production_ready"]
    assert not result["rebuilt_data_eligible_for_fresh_final_test"]
    verify_bundle(output)
    for frequency in ("daily", "hourly"):
        raw = output / frequency / "raw.json"
        assert hashlib.sha256(raw.read_bytes()).hexdigest() == result["datasets"][frequency]["artifact_hashes"]["raw.json"]
    with pytest.raises(FileExistsError):
        rebuild(output, fetch=fetch_fixture, clock=lambda: NOW, document_sources=False)


def test_failed_network_produces_failure_receipts_and_no_fake_data(tmp_path):
    def blocked(_):
        raise URLError("blocked")
    output = tmp_path / "bundle"
    result = rebuild(output, fetch=blocked, clock=lambda: NOW, document_sources=False)
    assert result["status"] == "blocked_no_data"
    assert all(d["status"] == "capture_failed" for d in result["datasets"].values())
    assert not list(output.glob("*/research.csv"))


def test_partial_frequency_failure_is_not_complete_rebuild(tmp_path):
    def partial(url):
        if "interval=60m" in url:
            raise URLError("blocked")
        return fetch_fixture(url)
    result = rebuild(tmp_path / "bundle", fetch=partial, clock=lambda: NOW, document_sources=False)
    assert result["status"] == "partial_rebuild"


def test_corrupted_artifact_is_detected(tmp_path):
    output = tmp_path / "bundle"
    rebuild(output, fetch=fetch_fixture, clock=lambda: NOW, document_sources=False)
    (output / "hourly" / "research.csv").write_text("corrupted", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        verify_bundle(output)


def test_hourly_request_honors_rolling_provider_limit():
    requests = capture_requests(NOW)
    assert pd.Timestamp(requests["hourly"]["start"]) >= NOW-pd.Timedelta(days=730)
    assert requests["daily"]["interval"] == "1d"
    assert requests["hourly"]["interval"] == "60m"


def test_raw_prices_cannot_be_written_inside_checkout():
    from pathlib import Path
    checkout_output = Path(__file__).resolve().parents[2] / "raw_platinum_data"
    with pytest.raises(ValueError, match="outside"):
        rebuild(checkout_output, fetch=fetch_fixture, clock=lambda: NOW, document_sources=False)


@pytest.mark.parametrize("indicators", [None, []])
def test_invalid_daily_payload_still_records_failure_and_rebuilds_hourly(tmp_path, indicators):
    def fetch(url):
        data = json.loads(fetch_fixture(url))
        if "interval=1d" in url:
            data["chart"]["result"][0]["indicators"] = indicators
        return json.dumps(data).encode()
    output = tmp_path / "bundle"
    result = rebuild(output, fetch=fetch, clock=lambda: NOW, document_sources=False)
    assert result["status"] == "partial_rebuild"
    assert result["datasets"]["daily"]["status"] == "invalid_capture"
    assert result["datasets"]["hourly"]["status"] == "rebuilt_research_only"
    assert (output / "daily" / "receipt.json").is_file()


@pytest.mark.parametrize("alteration", ["missing_checksum", "missing_quality", "wrong_status"])
def test_manifest_cannot_disable_integrity_checks(tmp_path, alteration):
    output = tmp_path / "bundle"
    rebuild(output, fetch=fetch_fixture, clock=lambda: NOW, document_sources=False)
    path = output / "manifest.json"
    manifest = json.loads(path.read_text())
    record = manifest["datasets"]["hourly"]
    if alteration == "missing_checksum":
        del record["artifact_hashes"]["research.csv"]
    elif alteration == "missing_quality":
        del record["quality"]
    else:
        record["status"] = "capture_failed"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        verify_bundle(output)


def test_source_document_body_checksum_is_verified(tmp_path, monkeypatch):
    import scripts.platinum_data_audit.rebuild_datasets as module
    def documents(cache):
        cache.mkdir(parents=True, exist_ok=True)
        body = b"official document fixture"
        (cache / "cme_contract.body").write_bytes(body)
        return {"cme_contract": {"status": "retrieved_review_required", "content_sha256": hashlib.sha256(body).hexdigest()}}
    monkeypatch.setattr(module, "probe_sources", documents)
    output = tmp_path / "bundle"
    rebuild(output, fetch=fetch_fixture, clock=lambda: NOW, document_sources=True)
    verify_bundle(output)
    (output / "source_documentation" / "cme_contract.body").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="checksum"):
        verify_bundle(output)


def test_valid_csv_checksum_does_not_override_raw_price_lineage(tmp_path):
    output = tmp_path / "bundle"
    rebuild(output, fetch=fetch_fixture, clock=lambda: NOW, document_sources=False)
    path = output / "hourly" / "research.csv"
    data = pd.read_csv(path)
    data.loc[0, "close"] += .5
    data.to_csv(path, index=False)
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["datasets"]["hourly"]["artifact_hashes"]["research.csv"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        verify_bundle(output)


def test_dataset_identity_versions_quality_partition_not_only_raw_bytes(tmp_path):
    def fetch(url):
        if "interval=1d" in url:
            return fetch_fixture(url)
        return json.dumps(chart(["2026-12-02T11:00Z", "2026-12-02T12:00Z"], "hourly")).encode()
    early = rebuild(tmp_path/"early", fetch=fetch, clock=lambda: NOW, document_sources=False)
    late = rebuild(tmp_path/"late", fetch=fetch, clock=lambda: NOW+pd.Timedelta(hours=2), document_sources=False)
    assert early["datasets"]["hourly"]["artifact_hashes"]["raw.json"] == late["datasets"]["hourly"]["artifact_hashes"]["raw.json"]
    assert early["datasets"]["hourly"]["dataset_id"] != late["datasets"]["hourly"]["dataset_id"]
    assert len(early["implementation_sha256"]) == 64
