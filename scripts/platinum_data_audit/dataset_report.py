"""Human-readable capture outcome; distinguish datasets from failed requests."""
from __future__ import annotations


def render_rebuild(manifest: dict) -> str:
    lines = ["# Platinum dataset rebuild", "", f"Status: **{manifest['status']}**.",
             f"Inspection completed: {manifest['completed_at_utc']}.", "",
             "| Dataset | Capture outcome | Input | Accepted | Quarantined |",
             "|---|---|---:|---:|---:|"]
    for name, dataset in manifest["datasets"].items():
        quality = dataset.get("quality", {})
        lines.append(f"| {name} | {dataset['status']} | {quality.get('input_rows','—')} | {quality.get('accepted_rows','—')} | {quality.get('quarantined_rows','—')} |")
    lines += ["", "Accepted means finite, positive, internally consistent OHLCV under the declared conservative maturity rules. It does not certify market-data publication timing, historical calendar rules, rollover or licensing.",
              "", "No price was repaired, clipped, imputed or synthesized. Daily/hourly captures are independent source vintages. Raw responses and CSVs stay outside Git. Required raw/CSV artifacts are verified against their manifest checksums and raw-price lineage; source-document bodies use their recorded content digests. Receipts, this report and manifest metadata are not signed or independently checksummed.",
              "", "## Time and continuity", "",
              "Provider UTC epochs and exchange-local date labels are preserved. A daily date label is not an information cutoff. Hourly bars at :30 are retained when otherwise valid. Current/recent hourly rows and subminute quote snapshots are quarantined; the last daily observation is conservatively excluded.",
              "The default continuity column is continuity_segment_strict. A separate continuity_segment_template_unverified may bridge only regular-maintenance/weekend-consistent gaps with no quarantined unique bar between endpoints. It is an explicit research hypothesis, not an approved exchange holiday calendar. No old training pipeline is changed or invoked.",
              "", "## Current blockers", ""]
    lines.extend(f"- {item}" for item in manifest["remaining_blockers"])
    lines += ["", "## Fresh validation", "",
              f"This capture is disclosed data, not a fresh final test. Reserve new completed and available observations strictly after `{manifest['prospective_policy']['new_holdout_after_exclusive']}` under a separately preregistered experiment. Previous final holdouts remain consumed. No model was trained or activated.",
              "", "## Original workbook", "",
              f"Reference availability: {manifest['original_workbook']['status']}. The archived original hash is retained as a reference; matching or repairing that workbook is not claimed when its bytes are absent.",
              "", "## Source documentation", "",
              "Current probes, when requested, are recorded in source_documentation/evidence.json. Retrieved documents require scoped review. Archived source facts are in docs/platinum_forecasting/source_audit; CME settlement/expiry specifications do not establish Yahoo's daily close or continuous-contract adjustment/roll methodology."]
    return "\n".join(lines)+"\n"
