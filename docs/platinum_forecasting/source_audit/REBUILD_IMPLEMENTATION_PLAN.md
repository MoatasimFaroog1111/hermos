# Source documentation and dataset rebuild implementation plan

**Goal:** rebuild independent daily and hourly Yahoo PL=F datasets as new,
auditable source vintages, without editing an old workbook or reusing consumed
model holdouts.

**Spec:** DATA_REBUILD_PLAN.md and the user's request to complete documentation
and rebuild. Execution is inline under that existing authorization.

**Architecture:** extend the existing sidecar audit package, leaving frozen
`platinum_forecasting` model code intact. Fixed public endpoints are captured
with exact URL, retrieval time and SHA-256. Separate raw, accepted, quarantined
and interval-evidence files are written to a new external directory. Unknown
source semantics remain explicit gates, not guessed facts.

**Approach chosen:** new provider capture plus conservative observational
validation. Patching the old workbook would obscure provenance; fabricating
prices or certifying an inferred holiday calendar is disallowed. Optional old
workbook comparison only runs when that actual file is available.

## Tasks

1. Source evidence: retrieve CME contract/settlement/rulebook and Yahoo metadata
   when allowed. Store content hashes and scoped conclusions. Distinguish CME
   settlement rules from undocumented Yahoo close/continuous-roll semantics.
2. Decoder tests first: reject wrong instrument/currency, malformed quote-array
   lengths, invalid timestamps and conflicting duplicates. Preserve UTC epochs,
   timezone/date labels, nulls, half-hour anchors and exact original prices.
3. Rebuild tests first: quarantine invalid numeric/OHLC and potentially partial
   tails; no imputation, swapping, clipping or resampling. Retain separate
   daily/hourly outputs and do not bridge unverified session gaps. Record every
   exclusion reason and usable-row count.
4. Capture and manifest tests first: bounded verified-TLS public requests,
   immutable output directories, raw digests, exact requests and safe failure
   records. New inspected prices cannot become a fresh final holdout. A failed
   capture must not be reported as a completed dataset.
5. Run actual capture/rebuild, canonical tests and report readback. Preserve old
   code/evidence digests. Commit source and aggregate evidence only; keep all
   raw prices outside Git and publish no production model.

## Review focus

Timezone-aware mixed timestamps, null quote values, duplicate provider labels,
partial final bars, daily date-versus-availability distinctions, API rolling
hourly history limits, failed/oversized network responses and false readiness.

## Resume observations

The selected computer has a fresh filesystem. Prior raw attachments and venvs
are absent; the old Sediment reference could not be resolved. Prior audit code
was restored from its remote branch using its two commits, without altering
the existing main-branch application work. Network grants exist in the saved
draft but not in the current enforced runtime policy. Both limitations must be
reported if they remain unresolved after independent work.
