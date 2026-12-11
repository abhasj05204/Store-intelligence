# Recorded clip diagnostics

GET /api/v1/organizations/{tenant}/stores/{store}/recorded-coverage?start=...&end=...
returns per-camera nominal processed spans, successful clips with overlapping
known durations, and successful clips with unknown durations starting within
the interval. The union of intervals avoids counting overlapping footage
twice. New worker jobs persist decoded frame count divided by declared
constant frame rate. Older jobs retain NULL duration.

These values are not live camera uptime, store opening-hour coverage,
or proof of counting accuracy. They do not prove that the declared clip
start or frame rate is correct. Missing footage and unknown durations
cannot be treated as zero shoppers. Coverage remains unverified, and
occupancy must not be inferred without an initial population and reliable
entry/exit accounting. The endpoint uses existing store permissions.
