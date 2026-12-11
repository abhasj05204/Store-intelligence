#!/usr/bin/env bash
# Explicit local-only synthetic smoke test. Real inference is not yet available.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../../.."
exec "${PYTHON:-python}" -m services.edge.src.pipeline.smoke "$@"
