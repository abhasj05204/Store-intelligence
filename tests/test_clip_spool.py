"""Local content-addressed staging tests."""

import os

import pytest

from services.worker.video import stage_clip, verified_clip


def test_staging_is_content_addressed_and_deduplicated(tmp_path):
    source = tmp_path / "source.avi"
    source.write_bytes(b"fixture bytes")
    spool = tmp_path / "spool"
    digest = stage_clip(source, spool)
    assert stage_clip(source, spool) == digest
    target = verified_clip(spool, digest)
    assert target.read_bytes() == source.read_bytes()
    assert len(list(spool.iterdir())) == 1
    target.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="digest mismatch"):
        verified_clip(spool, digest)


def test_empty_and_unsafe_spool_rejected(tmp_path):
    source = tmp_path / "empty.avi"
    source.touch()
    with pytest.raises(ValueError):
        stage_clip(source, tmp_path / "spool")
    with pytest.raises(ValueError, match="digest"):
        verified_clip(tmp_path / "spool", "../escape")
    if os.name == "posix":
        spool = tmp_path / "shared"
        spool.mkdir(mode=0o755)
        spool.chmod(0o755)
        source.write_bytes(b"fixture")
        with pytest.raises(PermissionError):
            stage_clip(source, spool)
