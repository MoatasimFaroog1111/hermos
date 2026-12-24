# Rebuild execution and verification

The existing branch's provenance-audit commits were restored before implementing
this follow-up. Main's unrelated application changes were preserved. No changes
were made to root dependency declarations, dependency lockfiles, model code or
old selection/evaluation evidence.

## Reproduce after source access is applied

```bash
cd /workspace/hermos
export UV_CACHE_DIR=/workspace/.cache/uv
export UV_PYTHON_INSTALL_DIR=/workspace/.local/python
uv venv /workspace/.venvs/platinum --python 3.11
uv pip sync --python /workspace/.venvs/platinum/bin/python --require-hashes platinum_forecasting/requirements.lock
HERMES_PYTHON=/workspace/.venvs/platinum/bin/python bash scripts/run_tests.sh -j 3 tests/platinum_forecasting tests/platinum_data_audit
/workspace/.venvs/platinum/bin/python -m scripts.platinum_data_audit.rebuild_datasets \
  --output /workspace/platinum_datasets/NEW_UNIQUE_CAPTURE_DIRECTORY
```

Use the existing venv when present instead of recreating it. Every output
directory is immutable; a repeated path is rejected. All raw/CSV data must be
outside the checkout. When actual original workbook bytes are available, add
`--original-workbook /absolute/path/platinum_yahoo_full.xlsx` to record its digest
and compare that digest with the archived original. The current rebuild does not
silently replace or merge that workbook.

`--skip-source-documents` explicitly skips public document probes; it does not
skip data capture or make unresolved semantics verified. Capture uses the
inherited proxy and CA trust, verified TLS, 20-second timeout and 8 MiB response
limit. No new credentials, cloud subscription or automatic retries are used.

## Output layout on successful captures

```text
manifest.json
REBUILD_REPORT.md
daily/raw.json
daily/research.csv
daily/quarantine.csv
daily/receipt.json
hourly/raw.json
hourly/research.csv
hourly/quarantine.csv
hourly/receipt.json
source_documentation/evidence.json
source_documentation/<source>.body  # only for retrieved documents
```

`verify_bundle()` enforces status-dependent required files, raw/CSV digests,
source-document body digests, row counts, accepted/quarantine partition and exact
numeric price/epoch lineage. Metadata and reports are not cryptographically
signed; the local filesystem remains an operator trust boundary.

## Actual 2026-12-02 attempt

Executed directory: `/workspace/platinum_datasets/rebuild_20261202`.
Result: **blocked_no_data**, exit status **2**. Both price requests failed at the
proxy/transport layer. No raw price or research CSV was produced. All six source
document probes failed. The failure receipts and manifest were read back with
the strengthened verifier after review. Subsequent parser/integrity changes were
tested offline; no later live success is claimed.

Current managed-runtime observations were current and reported an enforced
restricted policy with an empty custom allowlist. The saved draft already
contains api.github.com, www.cmegroup.com, finance.yahoo.com,
query1.finance.yahoo.com and cmegroupclientsite.atlassian.net. Saving a draft is
not runtime application. Apply/save those settings on the current machine, then
test fresh connections before trying a new unique capture directory.

The original attachment could not be authorized/resolved from its prior file
reference, and no workbook was found in the workspace. Reattach it for a
byte-for-byte reference check and for any hourly history no longer available
through Yahoo's rolling window. No original-file restoration or equality is
claimed in its absence.

## Verified engineering scope

106 tests passed across the existing research component and new audit/rebuild
tests. The 37 rebuild tests include malformed providers, boolean cells, partial
capture, data partitioning, version identity, required checksums, source-document
tampering and raw-price lineage. Review findings were reproduced by failing
tests and fixed before the final green suite. Ruff and whitespace checks passed.
Full Hermes suite, remote CI, fresh live datasets and source certification were
not validated in this follow-up. No model training or production activation ran.
