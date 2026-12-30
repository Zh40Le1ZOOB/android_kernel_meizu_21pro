#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the kernel-less Android v4 recovery and the M2481 overlay."""

from pathlib import Path
import struct
import sys

import lz4.block
from port import DEVICE, FSTAB, INIT, USB, check_files, require, sha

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


def verify(candidate):
    image = candidate.read_bytes()
    raw = unpack(image)
    files = {}
    for name, _, start, size, _ in entries(raw):
        require(name not in files, "duplicate entry: " + name)
        files[name] = bytes(raw[start : start + size])
    require(files.get("system/bin/recovery", b"").startswith(b"\x7fELF"), "missing recovery")
    require(files.get(USB) == (DEVICE / "recovery/root" / USB).read_bytes(), "wrong USB config")
    require(files.get(FSTAB) == (DEVICE / "recovery.fstab").read_bytes(), "wrong fstab")
    require(b"mount pstore pstore" in files[INIT], "missing pstore")
    check_files(files)
    print("Verified", len(files), "entries, SHA-256", sha(image))


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
