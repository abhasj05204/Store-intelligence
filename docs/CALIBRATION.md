# Versioned horizontal entrance calibration

An administrator saves a new calibration on a registered camera via the
development dashboard or POST /api/v1/organizations/{tenant}/stores/{store}/cameras/{camera}/calibrations.
Body: {"entry_line_y":0.5,"inbound_direction":"up"}. Line is normalized,
between zero and one; up means bottom to top in image coordinates. Saved
versions are append-only for API callers. GET returns up to 100 versions.

Select the correct saved version when registering an authorized clip:
use --calibration <uuid> instead of --entry-line-y with the local worker
register command. The worker snapshots the line and direction; a later
calibration cannot change a queued job. Composite foreign keys reject
references to other cameras. Legacy manual registration remains supported
with upward inbound direction and no version ID.

The dashboard preview is a schematic, not a live camera view.
Use actual authorized camera footage to calibrate and evaluate the line.
Arbitrary polygons, perspective mapping, jitter hysteresis and measured
camera-specific accuracy are not delivered by this feature.
