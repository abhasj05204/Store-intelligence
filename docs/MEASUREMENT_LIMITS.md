# Prototype measurement contract (D03)

All current endpoints use UTC reporting days, not local store days. The production API will add explicit time windows and store time zones.

- Event IDs are deduplicated by the database's primary key; event and session writes commit together. Delivery still requires ordered session observations. Late-event reconciliation is pending D11.
- A store/visitor pair may have only one open session through the ingestion path; an exit predating entry cannot close it.
- Do not infer purchases from proximity to a checkout timestamp. Existing `converted` flags are legacy, unverified data, not evidence of purchases. Individual conversion is unavailable until a validated attribution mechanism exists. D12 will introduce transaction imports and separately named transaction-to-visit metrics.
- This prototype remains local-only, unauthenticated, and does not implement real video inference. Do not use customer data.

- Conversion and purchase funnel counts are now null; purchase-stage drop-off and conversion alarms are omitted. No POS data is silently treated as zero conversion.
- Queue depth is an estimate based on joins observed within the last 30 minutes on the same UTC day, terminated by observed exit or abandonment. Abandonment is a same-day state-transition ratio, not a confirmed service outcome.
- Heatmap visits count zone-enter observations, not dwell heartbeats. Dwell averages use completed zone-exit observations. A heatmap with no completed dwell observations retains the legacy zero display until D13 adds coverage-aware metric types.
- The funnel counts sequential entry, zone and queue observations within the same session; timestamps are second-resolution and ties do not prove exact order. Coverage-aware alerts and full service lifecycle support are deferred.

- The fixture-driven tracker now requires an observed entrance crossing, never merges IDs by appearance, and does not fabricate exits at clip end. Its single-camera state machine is not a detector or tracking algorithm. Calibration, tracker expiry, occlusion handling and coverage recovery remain D08–D11 work.
