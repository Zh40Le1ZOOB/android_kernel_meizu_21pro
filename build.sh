#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
if (( $# )); then
    echo "Usage: $0" >&2
    exit 2
fi

work="$root/out/device"
src="$work/common"
obj="$work/out"
mkdir -p "$obj"
if [[ -e "$src" ]]; then
    echo "Build directory already populated: $work" >&2
    exit 1
fi
mkdir "$src"
pin=$(git rev-parse HEAD:common)
if [[ -e common/.git ]] && [[ $(git -C common rev-parse HEAD) == "$pin" ]]; then
    git -C common archive "$pin" | tar -x -C "$src"
else
    curl --retry 4 -fsSL "https://codeload.github.com/aosp-mirror/kernel_common/tar.gz/$pin" |
        tar -xz -C "$src" --strip-components=1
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

: > "$src/.scmversion"
kmake "$DEFCONFIG"
kmake "${goals[@]}"
