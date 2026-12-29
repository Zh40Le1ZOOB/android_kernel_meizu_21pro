#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Rebuild the pinned M2481 TWRP v4 ramdisk without extracting any entry to disk."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys

import lz4.block
from port import INIT, USB, FSTAB, check_files, kernel, overlay, require, sha

BASE = "d811266ca040d56b188eb1ed39acc14a4354264b04b8f5c6d0ab985343e96200"
SIZE = 104857600
MAGIC = bytes.fromhex("02214c18")
BLOCK = 8 * 1024 * 1024


def decompress(buf):
    require(buf.startswith(MAGIC), "legacy LZ4 required")
    pos, raw = 4, bytearray()
    while pos < len(buf):
        (size,) = struct.unpack_from("<I", buf, pos)
        pos += 4
        require(0 < size <= BLOCK + 65536 and pos + size <= len(buf), "bad LZ4 length")
        raw += lz4.block.decompress(buf[pos : pos + size], uncompressed_size=BLOCK)
        require(len(raw) <= 320 * 1024 * 1024, "oversized ramdisk")
        pos += size
    return raw


def compress(raw):
    encoded = bytearray(MAGIC)
    for pos in range(0, len(raw), BLOCK):
        block = lz4.block.compress(
            raw[pos : pos + BLOCK], store_size=False, mode="high_compression", compression=9
        )
        encoded += struct.pack("<I", len(block)) + block
    return encoded


def entries(raw):
    i = 0
    while i < len(raw):
        header = raw[i : i + 110]
        require(header[:6] == b"070701", "unexpected CPIO magic")
        size, namesz = int(header[54:62], 16), int(header[94:102], 16)
        start = (i + 110 + namesz + 3) & ~3
        end = (start + size + 3) & ~3
        require(namesz > 1 and end <= len(raw) and not raw[i + 109 + namesz], "bad entry")
        name = raw[i + 110 : i + 109 + namesz].decode("utf-8")
        yield name, i, start, size, end
        i = end
        if name == "TRAILER!!!":
            require(not any(raw[i:]), "unexpected trailing archive")
            return
    raise ValueError("missing trailer")


def replace(raw, files):
    seen, out = set(), bytearray()
    for name, i, start, size, end in entries(raw):
        if name not in files:
            out += raw[i:end]
            continue
        mode = int(raw[i + 14 : i + 22], 16)
        require(name not in seen and mode & 0o170000 == 0o100000, "duplicate or special file")
        seen.add(name)
        data = files[name]
        out += raw[i : i + 54] + f"{len(data):08x}".encode() + raw[i + 62 : start]
        out += data + bytes(-len(data) % 4)
    require(seen == files.keys(), "missing ramdisk inputs")
    return out + bytes(-len(out) % 512)


def unpack(image):
    require(
        len(image) == SIZE and image[:8] == b"ANDROID!" and image[-64:-60] == b"AVBf",
        "bad partition or AVB footer",
    )
    ksize, rsize, _, hsize = struct.unpack_from("<4I", image, 8)
    require(
        ksize == 0
        and hsize == 1584
        and struct.unpack_from("<I", image, 40)[0] == 4
        and not any(image[1580:1584]),
        "expected kernel-less v4 recovery",
    )
    return decompress(image[4096 : 4096 + rsize])


def build(base, dist, avbtool, dest):
    digest = kernel(dist)
    image = base.read_bytes()
    require(sha(image) == BASE, "wrong upstream release")
    raw = unpack(image)
    original = {
        name: bytes(raw[start : start + size])
        for name, _, start, size, _ in entries(raw)
        if name in (INIT, USB, FSTAB)
    }
    files = overlay(original[INIT])
    require(set(original) == set(files), "incomplete source")
    for key in ("fileencryption=", "keydirectory=", "metadata_encryption="):

        def option(buf):
            return [x for x in buf.decode().replace(",", " ").split() if x.startswith(key)]

        require(
            option(files[FSTAB]) == option(original[FSTAB]) and len(option(files[FSTAB])) == 1,
            "encryption option changed: " + key,
        )
    patched = replace(raw, files)
    del raw
    buf = compress(patched)
    header = bytearray(image[:4096])
    struct.pack_into("<I", header, 12, len(buf))
    packed = header + buf + bytes(-len(buf) % 4096)
    require(len(packed) + 65536 <= SIZE, "recovery too large")
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "recovery.img"
    target.write_bytes(packed)
    # Upstream uses an unsigned AVB hash footer. Keep its descriptor properties.
    cmd = [sys.executable, str(avbtool)]
    subprocess.run(
        cmd
        + [
            "add_hash_footer",
            "--partition_name",
            "recovery",
            "--partition_size",
            str(SIZE),
            "--image",
            str(target),
            "--algorithm",
            "NONE",
            "--hash_algorithm",
            "sha256",
            "--salt",
            sha(packed),
            "--prop",
            "com.android.build.recovery.fingerprint:meizu/twrp_m2481/m2481:99.87.36/BP2A.250605.031.A2/eng.runner:eng/test-keys",
            "--prop",
            "com.android.build.boot.os_version:99.87.36",
            "--prop",
            "com.android.build.boot.security_patch:2099-12-31",
        ],
        check=True,
    )
    subprocess.run(cmd + ["verify_image", "--image", str(target)], check=True)
    result = target.read_bytes()
    require(unpack(result) == patched, "ramdisk round-trip failed")
    check_files(files)
    report = dict(
        base=BASE,
        kernel=digest,
        recovery=sha(result),
        kernel_bytes=0,
        entries=sum(1 for _ in entries(patched)),
        overlay={k: sha(v) for k, v in files.items()},
    )
    (dest / "pair.json").write_text(json.dumps(report, indent=2) + "\n")
    (dest / "SHA256SUMS").write_text(report["recovery"] + "  recovery.img\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "dist", "avbtool", "dest"):
        parser.add_argument(arg, type=Path)
    build(**vars(parser.parse_args()))
