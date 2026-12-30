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

    # Each row pins a source, revision, SHA-256 and optional git-apply flags.
    local repo rev digest file
    local flags
    local -a opts
    while read -r repo rev digest flags; do
        [[ -n "$repo" ]] || continue
        file="$cache/$rev.patch"
        if [[ ! -f "$file" ]]; then
            curl --retry 4 -fsSL "https://github.com/$repo/commit/$rev.patch" -o "$file"
        fi
        echo "$digest  $file" | sha256sum -c -
        read -ra opts <<< "$flags"
        git -C "$src" apply "${opts[@]}" "$file"
    done < "$device/backports"

    shopt -s nullglob
    for file in "$device"/patches/*.patch; do
        git -C "$src" apply --whitespace=error-all "$file"
    done

    # Extend the module allowlist without changing upstream KMI references.
    cut -f1 "$abi/stock.tsv" > "$src/android/abi_gki_aarch64_m2481"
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
