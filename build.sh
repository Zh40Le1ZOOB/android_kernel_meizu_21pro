#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
if (( $# )); then
    echo "Usage: $0" >&2
    exit 2
fi

device=device/m2481
work="$root/out/device"
dist="$root/dist/device"
src="$work/common"
obj="$work/out"
mkdir -p "$obj" "$dist"
if [[ -e "$src" ]]; then
    echo "Build directory already populated: $work" >&2
    exit 1
fi
mkdir "$src"
pin=$(git rev-parse HEAD:common)
if [[ -e common/.git ]] && [[ $(git -C common rev-parse HEAD) == "$pin" ]]; then
    git -C common archive "$pin" | tar -x -C "$src"
else
    url=$(git config -f .gitmodules submodule.common.url)
    git init -q "$work/upstream"
    git -C "$work/upstream" fetch --no-tags --depth=1 "$url" "$pin"
    git -C "$work/upstream" archive "$pin" | tar -x -C "$src"
fi

# Use ACK's arm64 GKI defaults and Kbuild targets.
ROOT_DIR=$work
KERNEL_DIR=common
KCFLAGS=
GKI_BUILD_CONFIG_FRAGMENT=
source "$src/build.config.gki.aarch64"
export ARCH LLVM KCFLAGS
export LOCALVERSION="-${BRANCH%-*}-$KMI_GENERATION"
mapfile -t goals < <(printf '%s\n' "$MAKE_GOALS" | sed '/^$/d')
export KBUILD_BUILD_USER=build-user KBUILD_BUILD_HOST=build-host
kmake() { make -C "$src" O="$obj" -j"$(nproc)" "$@"; }

abi="$device/abi"
source scripts/materialize.sh
prepare_m2481 "$root/$device" "$src" "$work"

kmake "$DEFCONFIG"
cp "$obj/.config" "$work/gki.config"
"$src/scripts/kconfig/merge_config.sh" -m -O "$obj" "$work/gki.config" "$device/meizu.config"
kmake olddefconfig
"$src/scripts/diffconfig" "$work/gki.config" "$obj/.config" | tee "$dist/diffconfig"
while IFS= read -r option; do
    case "$option" in
        CONFIG_*|"# CONFIG_"*)
            grep -Fxq "$option" "$obj/.config" || { echo "Unresolved: $option" >&2; exit 1; }
            ;;
    esac
done < "$device/meizu.config"
sha256sum build.sh scripts/materialize.sh tools/{filename_abi,vendor_abi}.py "$device/meizu.config" \
    "$abi"/* "$device"/patches/*.patch > "$dist/source-inputs.sha256"

for option in MODULES MODVERSIONS MODULE_SIG MODULE_SIG_PROTECT CFI_CLANG; do
    grep -qx "CONFIG_${option}=y" "$obj"/.config
done
if grep -qx 'CONFIG_TRIM_UNUSED_KSYMS=y' "$obj"/.config; then exit 1; fi
# Flyme supplies its own pair. Keep ACK's providers modular in the archive.
for option in ZRAM ZSMALLOC; do
    grep -qx "CONFIG_${option}=m" "$obj/.config"
done
# Use unmodified Kbuild and genksyms for the native filename declaration.
# The final build tracks the changed flags and restores the public ACK view.
units=(
    block/bdev drivers/dma-buf/dma-buf drivers/gpu/drm/{drm_drv,drm_gem}
    fs/{anon_inodes,kernfs/dir,kernfs/file,libfs}
    kernel/{cgroup/cgroup,cgroup/cpuset,resource}
    mm/{filemap,memcontrol,mmap,shmem,vmscan} net/socket
)
kmake KCFLAGS="$KCFLAGS -DM2481_FLYME_FILENAME" "${units[@]/%/.o}"
for unit in "${units[@]}"; do
    prefix="$obj/${unit%/*}/.${unit##*/}.o"
    cp "$prefix.cmd" "$prefix.flyme"
done
kmake "${units[@]/%/.o}"
python3 tools/filename_abi.py "$abi" "$src" "$obj" "${units[@]}" \
    | tee "$dist/filename-abi.tsv"
kmake "${goals[@]}"
cp "$obj"/arch/arm64/boot/Image "$obj"/{System.map,Module.symvers,modules.builtin,.config} "$dist"/
mv "$dist"/.config "$dist"/kernel.config
cp "$obj"/include/config/kernel.release "$dist"/
cat "$dist"/kernel.release
test "$(cat "$dist"/kernel.release)" = "6.1.162-android14-11"
git rev-parse HEAD > "$dist/source-commit"
git rev-parse HEAD^{tree} > "$dist/source-tree"
echo "$pin" > "$dist/ack-commit"
(cd "$dist" && sha256sum Image > Image.sha256)
kmake modules_install INSTALL_MOD_PATH="$work/install" INSTALL_MOD_STRIP=1 DEPMOD=true
tar -czf "$dist"/modules.tar.gz -C "$work/install" --exclude=build --exclude=source lib/modules
