#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check a recovery candidate against the original image and the device overlay."""

import argparse
import json
from pathlib import Path

from port import FSTAB, INIT, USB, check_files, kernel, overlay, require, sha
from repack import BASE, entries, unpack


def inventory(image):
    raw = unpack(image)
    result, config = {}, {}
    for name, i, start, size, _ in entries(raw):
        require(name not in result, "duplicate entry: " + name)
        data = bytes(raw[start : start + size])
        # The filesize field is the only mutable part of each newc header.
        result[name] = (raw[i : i + 54] + raw[i + 62 : start], sha(data))
        if name in (INIT, USB, FSTAB):
            config[name] = data
    return result, config


def verify(base, candidate):
    original = base.read_bytes()
    require(sha(original) == BASE, "unexpected upstream recovery")
    rebuilt = candidate.read_bytes()
    require(
        original[:12] == rebuilt[:12] and original[16:4096] == rebuilt[16:4096],
        "v4 header changed outside ramdisk_size",
    )
    before, old = inventory(original)
    after, new = inventory(rebuilt)
    require(list(before) == list(after), "entry list or order changed")
    require(new == overlay(old[INIT]), "unexpected configuration")
    check_files(new)
    for key in ("fileencryption=", "keydirectory=", "metadata_encryption="):

        def option(buf):
            return [x for x in buf.decode().replace(",", " ").split() if x.startswith(key)]

        require(
            option(new[FSTAB]) == option(old[FSTAB]) and len(option(new[FSTAB])) == 1,
            "encryption option changed: " + key,
        )
    require(len(before) == 3918, "unexpected file count")
    for name in before:
        require(before[name][0] == after[name][0], "metadata changed: " + name)
        if name not in new:
            require(before[name] == after[name], "unexpected change: " + name)
    print(len(before), "entries and metadata verified. Overlay:", sorted(new))
    print("SHA-256:", sha(rebuilt))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    if args.dist:
        pair = json.loads(args.candidate.with_name("pair.json").read_text())
        require(pair["kernel"] == kernel(args.dist), "mismatched kernel")
        require(pair["recovery"] == sha(args.candidate.read_bytes()), "mismatched recovery")
    verify(args.base, args.candidate)
