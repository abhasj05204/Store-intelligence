"""Reserved real-video entry point.

The original prototype did not perform inference. Keep this entry point
explicitly unavailable until D10 integrates a licensed model and tracker.
"""
from __future__ import annotations

import argparse
from datetime import datetime


def process_video(video_path: str, store_id: str, camera_id: str,
                  output_path: str, clip_start: datetime | None = None):
    raise NotImplementedError(
        "Real video inference is not implemented. See milestone D10. "
        "No detection events have been generated."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--store", required=True)
    parser.add_argument("--camera", default="CAM_ENTRY_01")
    parser.add_argument("--output", default="events.jsonl")
    args = parser.parse_args()
    parser.exit(2, "Real video inference is not implemented (D10). No events generated.\n")


if __name__ == "__main__":
    main()
