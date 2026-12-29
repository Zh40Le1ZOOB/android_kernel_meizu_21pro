#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail

# Both the CI build and the developer checkout use this exact patch order.
prepare_m2481() (
    local device=$1 src=$2 cache=$3 abi="$1/abi"
    # The CI source is an archive nested inside the overlay repository.
    export GIT_CEILING_DIRECTORIES="$(dirname "$src")"
    # This ACK joins per-vendor input files with cat. One lacks a trailing LF,
    # merging its last symbol with the next [abi_symbol_list] section marker.
    for list in "$src"/android/abi_gki_aarch64_*; do
        if [ -s "$list" ] && [ -n "$(tail -c1 "$list")" ]; then
            printf '\n' >> "$list"
        fi
    done

    # Upstream fixes for the pinned 6.1.25 tree. Verify before applying.
    backport() {
        local repo=$1 rev=$2 digest=$3 file="$cache/$2.patch"
        if [[ ! -f "$file" ]]; then
            curl --retry 4 -fsSL "https://github.com/$repo/commit/$rev.patch" -o "$file"
        fi
        echo "$digest  $file" | sha256sum -c -
        shift 3
        git -C "$src" apply "$@" "$file"
    }

    # Atomic filename references, Android debug symbols and FUSE-BPF release.
    backport gregkh/linux f7e65c03d5bff682b9266b37345b861a808024cb \
        952f59730dcced1251395c130c7221b0f5f8a412ed223b0b4ae2bbe9e276ca93
    backport aosp-mirror/kernel_common dfabd2e38be31725210d182c5648b8c24157cef8 \
        eb1ae55aadb98dc9e15143e6838e6c32b6e2b4f94b3b353fed18cc5def214883
    backport aosp-mirror/kernel_common 9ea87136d184cb4747e6fef7f9cac152687c566f \
        dc15e7c16579dfc7db6f53e867c93bc5604f719965753ccb4fd06b15cd59f667

    # Use ACK Binder scheduling. The binder patch locates exports in this older hook list.
    backport aosp-mirror/kernel_common 740a51391b9bb300bd768d407c3e9695581b86d1 \
        88efed19e9c0a0f2e23ad7157f930328e1fdf18e3cf969096f0410064f392de6 \
        --exclude='drivers/android/vendor_hooks.c'

    for patch in "$device"/patches/*.patch; do
        patch -d "$src" -p1 --fuzz=0 < "$patch"
    done

    # Extend the module allowlist without changing upstream KMI references.
    cut -f1 "$abi/stock.tsv" "$abi/android14-6.1-2026-03.tsv" > "$src/android/abi_gki_aarch64_meizu"
    { echo; cat "$abi/protected.txt"; } >> "$src/android/abi_gki_protected_exports_aarch64"
    cp "$abi/stock.pem" "$src/certs/m2481.pem"
    cert=$(openssl x509 -in "$abi/stock.pem" -outform DER | sha256sum | cut -d' ' -f1)
    test "$cert" = 3176ab51bb9738ebefa8e76efb9f495544036b80d1096e907ddbed7c5012b764
)

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    if (( $# != 1 )) || [[ -e "$1" ]]; then
        echo "Usage: $0 NEW_DIRECTORY" >&2
        exit 2
    fi
    root=$(cd "$(dirname "$0")/.." && pwd)
    pin=$(git -C "$root" rev-parse HEAD:common)
    url=$(git -C "$root" config -f .gitmodules submodule.common.url)
    git init -q -b m2481 "$1"
    dest=$(cd "$1" && pwd)
    git -C "$dest" remote add upstream "$url"
    git -C "$dest" fetch --no-tags --depth=1 upstream "$pin"
    git -C "$dest" checkout -q -B m2481 FETCH_HEAD
    prepare_m2481 "$root/device/m2481" "$dest" "$dest/.git"
fi
