#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
cd "$(dirname "$0")/.."
dist=dist/device
mkdir -p reports
exec > >(tee reports/check.log) 2>&1
trap 'if [[ -f "$dist/kmi.tsv" ]]; then cp "$dist/kmi.tsv" reports/; fi' EXIT
test "$(git rev-parse HEAD)" = "$(cat "$dist/source-commit")"
test "$(git rev-parse HEAD^{tree})" = "$(cat "$dist/source-tree")"
test "$(git rev-parse HEAD:common)" = "$(cat "$dist/ack-commit")"
sha256sum --quiet -c "$dist/source-inputs.sha256"
(cd "$dist" && sha256sum -c Image.sha256 && cmp expected.release kernel.release)
python3 tools/gki.py "$dist" --android "$dist/reference" \
    --header "$dist/reference/gki_module_unprotected.h" | tee reports/kmi-summary.txt
