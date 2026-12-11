"""Offline evaluation of observed crossings against explicit manual ground truth."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from packages.contracts.src.contracts.business import Observation
from services.edge.src.pipeline.submit import load_observations


class TruthWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera_id: UUID
    start: AwareDatetime
    end: AwareDatetime
    entries: int = Field(ge=0)
    exits: int = Field(ge=0)

    @model_validator(mode="after")
    def check_interval(self) -> TruthWindow:
        if self.end <= self.start:
            raise ValueError("ground truth interval must be positive")
        return self


def load_truth(path: Path) -> list[TruthWindow]:
    if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("ground truth must be a local CSV of at most 4 MiB")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != ["camera_id", "start", "end", "entries", "exits"]:
            raise ValueError("unexpected ground truth CSV header")
        rows: list[TruthWindow] = []
        for row in reader:
            if len(rows) >= 10_000:
                raise ValueError("too many ground truth intervals")
            rows.append(TruthWindow.model_validate(row))
    if not rows:
        raise ValueError("ground truth is empty")
    return rows


class CountScore(BaseModel):
    truth: int
    observed: int
    absolute_error: int
    wape: float | None
    zero_truth_false_positives: int


class CameraScore(BaseModel):
    camera_id: UUID
    windows: int
    entries: CountScore
    exits: CountScore


class EvaluationReport(BaseModel):
    windows: int
    entries: CountScore
    exits: CountScore
    cameras: list[CameraScore]
    outside_window_crossings: int
    within_wape_target: bool
    release_validated: bool = False


def score(pairs: list[tuple[int, int]]) -> CountScore:
    truth = sum(expected for expected, _ in pairs)
    observed = sum(actual for _, actual in pairs)
    error = sum(abs(expected - actual) for expected, actual in pairs)
    zero_fp = sum(actual for expected, actual in pairs if expected == 0)
    return CountScore(
        truth=truth,
        observed=observed,
        absolute_error=error,
        wape=error / truth if truth else None,
        zero_truth_false_positives=zero_fp,
    )


def evaluate(windows: list[TruthWindow], observations: list[Observation]) -> EvaluationReport:
    if not windows:
        raise ValueError("at least one ground truth window required")
    grouped: dict[UUID, list[TruthWindow]] = defaultdict(list)
    for window in windows:
        grouped[window.camera_id].append(window)
    by_camera: dict[UUID, list[Observation]] = defaultdict(list)
    seen: set[UUID] = set()
    for event in observations:
        if event.event_id in seen:
            raise ValueError("duplicate observation event ID")
        seen.add(event.event_id)
        if event.event_type in {"ENTRY", "EXIT"} and not event.is_staff:
            by_camera[event.camera_id].append(event)

    all_entries: list[tuple[int, int]] = []
    all_exits: list[tuple[int, int]] = []
    outside = sum(len(events) for camera, events in by_camera.items() if camera not in grouped)
    cameras = []
    for camera, intervals in sorted(grouped.items()):
        intervals.sort(key=lambda item: item.start)
        for previous, following in pairwise(intervals):
            if previous.end > following.start:
                raise ValueError("ground truth windows overlap for one camera")
        events = sorted(by_camera[camera], key=lambda event: event.observed_at)
        position = 0
        entries: list[tuple[int, int]] = []
        exits: list[tuple[int, int]] = []
        for window in intervals:
            while position < len(events) and events[position].observed_at < window.start:
                outside += 1
                position += 1
            count_entry = count_exit = 0
            while position < len(events) and events[position].observed_at < window.end:
                if events[position].event_type == "ENTRY":
                    count_entry += 1
                else:
                    count_exit += 1
                position += 1
            entries.append((window.entries, count_entry))
            exits.append((window.exits, count_exit))
        outside += len(events) - position
        cameras.append(
            CameraScore(
                camera_id=camera, windows=len(intervals), entries=score(entries), exits=score(exits)
            )
        )
        all_entries.extend(entries)
        all_exits.extend(exits)
    entry_score = score(all_entries)
    exit_score = score(all_exits)
    # This is only the numerical target on the supplied data. Neither
    # representativeness nor observation coverage is inferred by this tool.
    within = (
        all(result.wape is not None and result.wape <= 0.05 for result in (entry_score, exit_score))
        and outside == 0
    )
    return EvaluationReport(
        windows=len(windows),
        entries=entry_score,
        exits=exit_score,
        cameras=cameras,
        outside_window_crossings=outside,
        within_wape_target=within,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--observations", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(load_truth(args.truth), load_observations(args.observations))
    print(json.dumps(report.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()
