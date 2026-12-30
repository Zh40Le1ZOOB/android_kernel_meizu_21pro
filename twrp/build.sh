#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -eo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "${1:?expected a synced Android build directory}"
export ALLOW_MISSING_DEPENDENCIES=true
source build/envsetup.sh
lunch twrp_m2481
m -j4 recoveryimage
cp out/target/product/m2481/recovery.img "$root/result/"
git -C "$root" rev-parse HEAD > "$root/result/recovery-commit"
(cd "$root/result" && sha256sum recovery.img > SHA256SUMS)
