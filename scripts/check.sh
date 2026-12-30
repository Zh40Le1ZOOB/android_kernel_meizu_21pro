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

device=device/m2481
while IFS= read -r option; do
    case "$option" in
        CONFIG_*|"# CONFIG_"*)
            grep -Fxq "$option" "$dist/kernel.config" || { echo "Unresolved: $option" >&2; exit 1; }
            ;;
    esac
done < "$device/meizu.config"

for option in MODULES MODVERSIONS MODULE_SIG MODULE_SIG_PROTECT CFI_CLANG; do
    grep -qx "CONFIG_${option}=y" "$dist/kernel.config"
done
if grep -qx 'CONFIG_TRIM_UNUSED_KSYMS=y' "$dist/kernel.config"; then exit 1; fi
# Flyme supplies its own pair. Keep ACK's providers modular in the archive.
for option in ZRAM ZSMALLOC; do
    grep -qx "CONFIG_${option}=m" "$dist/kernel.config"
done

python3 tools/vendor_abi.py "$dist/Module.symvers" | tee reports/abi-report.tsv
python3 tools/boot_image.py "$dist" | tee reports/image-check.txt
