#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
dest=${1:?expected an empty Android build directory}
mkdir -p "$dest"
cd "$dest"
test ! -e .repo
manifest=814b553116ceedde197f70389cff9661d81d8337
recovery=06dee2564f56ed0ab319686dfd3302d8ed06276d
device=c7cea8004036ca55bc3fce125080aa0ad7c28bac

repo init --depth=1 --no-clone-bundle -u https://github.com/TWRP-Test/platform_manifest_twrp_aosp.git \
    -b twrp-16.0
git -C .repo/manifests checkout -q --detach "$manifest"
mkdir -p .repo/local_manifests
cat > .repo/local_manifests/m2481.xml <<EOF
<manifest>
    <remove-project name="external_magisk-prebuilt" />
    <extend-project name="android_bootable_recovery" path="bootable/recovery" revision="$recovery" upstream="twrp-16.0" />
</manifest>
EOF
repo sync --no-manifest-update --no-clone-bundle --no-tags -c -j4 --retry-fetches=2
test "$(git -C .repo/manifests rev-parse HEAD)" = "$manifest"
test "$(git -C bootable/recovery rev-parse HEAD)" = "$recovery"
repo manifest -r -o "$root/result/manifest.xml"

# Fetch only the M2481 text inputs. Never check out the prebuilt kernel,
# vendor executables, shared libraries or firmware from the device tree.
tree=device/meizu/m2481
git clone --no-checkout --filter=blob:none --single-branch --branch twrp-16 \
    https://github.com/adontoo/device_meizu_m2481-TWRP.git "$tree"
git -C "$tree" checkout -q "$device" -- system.prop recovery/root/init.recovery.qcom.rc \
    recovery/root/system/etc recovery/root/vendor/etc recovery/root/vendor/odm/etc \
    recovery/root/vendor/bin/start_crypto_services.sh
python3 "$root/twrp/port.py" "$PWD"
printf '%s\n' "$device" > "$root/result/device-commit"
printf '%s\n' "$recovery" > "$root/result/twrp-commit"
