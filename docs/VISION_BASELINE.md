# Local YOLOX inference baseline (D10)

Candidate: OpenCV Zoo YOLOX-s 2022 November, raw 640x640 ONNX.
Source: https://github.com/opencv/opencv_zoo/tree/0b263e423d012606b83d1f81238d11c177da2b9c/models/object_detection_yolox
The model directory states Apache 2.0 licensing; review the checkpoint,
training-data provenance and distribution obligations before commercial use.
Git LFS SHA-256: c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063
Size: 35858002 bytes. Only this verified model is accepted.

Install optional vision dependencies with `uv sync --locked --group vision`.
Obtain the checkpoint from the pinned upstream source and keep it outside
Git. Process only authorized, constant-frame-rate, local clips up to five
minutes. The entry line uses a normalized y coordinate, with inbound
movement from below the line to above it. No default retail zones or staff
classification are inferred. Output is a JSONL batch of central Observation
records; store/camera ownership is checked by the central API at ingest.
Keep the output for retries; do not generate a second run for the same clip
without an explicit reconciliation process.

The detector uses actual OpenCV DNN inference. Consecutive-frame IoU
association is an explicitly limited baseline, not ByteTrack. It loses
tracks through occlusion; crowded scenes, camera calibration, coverage,
replay across runs and staff exclusion are not validated. The synthetic
blank-video smoke checks model loading and decode/inference, not person
detection accuracy or field performance. No raw footage leaves this CLI.

Example (choose actual camera UUID and authorized video):

```bash
uv run --locked --group vision python -m services.edge.src.pipeline.detect \
  --input /local/clip.avi --model /local/object_detection_yolox_2022nov.onnx \
  --camera 11111111-1111-4111-8111-111111111111 --output /local/events.jsonl \
  --clip-start 2026-12-10T09:00:00+05:30 --entry-line-y 0.5 --authorized
```

## Submit completed observations

Set CENTRAL_API_TOKEN securely in the local environment to an authorized API
access token. Use the same JSONL output on retries. The uploader validates
all records before posting, chunks into 500-event batches, refuses redirects
and does not send the raw video.

```bash
uv run --locked python -m services.edge.src.pipeline.submit \
  --file /local/events.jsonl --origin http://127.0.0.1:8001 \
  --tenant <tenant-uuid> --store <store-uuid>
```

If a request fails after previous batches succeeded, resend the same file;
central idempotency skips exact duplicates and rejects conflicting IDs.

## ByteTrack development candidate

The normal recorded-clip pipeline now uses the optional trackers 2.6.0
ByteTrackTracker implementation (Apache-2.0 project), with lower-confidence
YOLOX detections for its second association stage. See
https://trackers.roboflow.com/2.6.0/trackers/bytetrack/ and
https://pypi.org/project/trackers/2.6.0/. The older consecutive-frame
association remains a separate baseline. Only observed detections are passed
to the event state machine; missing frames expire event state so a crossing
is not manufactured across an unobserved gap. Tracking IDs are local to a clip.
This conservative policy can undercount actual crossings; retail validation,
model/licence review, occlusion tests and calibration are still required.
