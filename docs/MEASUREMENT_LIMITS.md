# Prototype measurement contract (D03)

All current endpoints use UTC reporting days, not local store days. The production API will add explicit time windows and store time zones.

- Event IDs are deduplicated by the database's primary key; event and session writes commit together. Delivery still requires ordered session observations. Late-event reconciliation is pending D11.
- A store/visitor pair may have only one open session through the ingestion path; an exit predating entry cannot close it.
- Do not infer purchases from proximity to a checkout timestamp. Existing `converted` flags are legacy, unverified data, not evidence of purchases. Individual conversion is unavailable until a validated attribution mechanism exists. D12 will introduce transaction imports and separately named transaction-to-visit metrics.
- This prototype remains local-only, unauthenticated, and does not implement real video inference. Do not use customer data.
