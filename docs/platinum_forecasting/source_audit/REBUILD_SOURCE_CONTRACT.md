# Source contract: established facts and remaining evidence

This follow-up documents what is known without turning absent documentation into
an assumed fact. The archived source audit is dated 2026-10-20. On the resumed
2026-12-02 machine, all six document probes failed at the transport/proxy layer;
there is no fresh confirmation of their current contents.

| Question | Available evidence | Conclusion / handling |
|---|---|---|
| What is PL=F? | Archived Yahoo chart metadata: symbol PL=F, FUTURE, USD, NYM | Futures, not spot XPT/USD. Fresh captures must independently match instrument/currency metadata. |
| Native pricing unit? | Archived CME product 446: 50-troy-ounce contract, quoted USD per troy ounce | Native prices retained. No USD/kg field is substituted or used as a separate observation. |
| Regular trading hours? | Archived CME Globex specification: 17:00–16:00 Chicago, 16:00–17:00 maintenance | DST-aware regular template is retained as a research hypothesis for historical adjacency, not a verified holiday calendar. |
| Contract termination? | Archived CME specification: third-last business day of contract month | CME expiry is not evidence of Yahoo's continuous-contract rollover date. |
| Is Yahoo close a trade, settlement, or adjusted value? | Some old OHLC anomalies reproduced by Yahoo itself; no reviewed vendor definition resolves them | Unverified. Do not clamp close, swap high/low, or identify settlement as the proven cause. |
| How does PL=F map or adjust historical contracts? | Generic ticker and one archived quote title do not describe the full history | Unverified. Do not label the dataset a certified front-month or back-adjusted series. |
| Are all historical holidays/short sessions covered? | Current CME holiday catalogue was retrieved in October; no complete historical schedule was approved | Unverified. Preserve half-hour labels; expose conservative and explicitly unverified template continuity separately. |
| When is a bar complete and available? | Vendor epochs and metadata do not certify publication/completion | Keep actual epochs and local date labels. Quarantine recent hourly observations, subminute quotes and the latest daily observation; all completeness certification remains false. |
| Is data redistribution licensed? | API access and public quote pages do not establish redistribution rights | Unverified. Raw financial data is kept outside Git and not redistributed as repository content. |

Official/source URLs and prior content hashes are in `summary.json` and
`SOURCE_AND_SESSION_AUDIT.md`. The rebuilt transport probes the same sources,
including the official settlement-procedure link. In October that link
redirected to `cmegroupclientsite.atlassian.net`; the December runtime could not
reach even the initial CME destination. It would be inaccurate to claim the
settlement procedure was read or verified.

## Implemented rebuild contract

- Independent daily request from 1997-10-29; hourly request over the most recent
  729 days, using native 60-minute observations. The rolling provider limit means
  a fresh hourly request cannot restore older bars from a missing workbook.
- Preserve raw bytes, exact request, inspection time, SHA-256 and vendor metadata.
  Invalid instrument/currency/frequency, malformed arrays or conflicting duplicate
  epochs fail that capture. Booleans cannot become numeric prices or volume.
- Preserve original UTC epochs and exchange-local date labels. No resampling,
  forward/backward fill, winsorization, high/low swapping or price adjustment.
- Partition every decoded row into accepted research observations or quarantine,
  with an explicit reason. Zero volume and valid half-hour anchors are retained.
- Hourly research filtering requires minute-aligned timestamps and at least
  75 minutes of age. Daily filtering excludes the last observed daily record
  conservatively, including when it may already be closed. Neither rule is a
  provider-certified completion flag.
- Quarantined unique bars break continuity. Exact duplicate removals do not
  create invented missing observations. Default strict hourly continuity breaks
  at every non-one-hour interval; a separate unverified-template column can join
  only maintenance/weekend-consistent gaps without hidden quarantined bars.
- Strict daily adjacency uses a declared <=4-calendar-day heuristic, matching
  the conservative research foundation; this is also not a certified calendar.
- Dataset IDs include raw, accepted and quarantine content digests; the manifest
  also records implementation digest and policy version. Accepted-price lineage
  is checked against the immutable raw response on readback.
- Root status is `rebuilt_research_only`, `partial_rebuild` or `blocked_no_data`.
  Production readiness, fresh-final-test eligibility and model approval remain
  false. No old experiment or consumed holdout is invoked by this pipeline.

Completing this evidence register does **not** certify the unresolved source
semantics. A successful future source capture can create research staging
datasets while those limitations remain explicit; production/training promotion
requires separate decisions under the original quality gates.
