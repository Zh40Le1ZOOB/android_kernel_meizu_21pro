#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Validate the device Image and pack a matching Android v4 boot header."""

import argparse
import hashlib
from pathlib import Path
import ssl
import struct

from vendor_abi import build_abi

FACTORY = "666db36f9b3c821528ea601dc1a0ccbbd9c9169900af28558cc4f07010620818"
CERT = "3176ab51bb9738ebefa8e76efb9f495544036b80d1096e907ddbed7c5012b764"
PAGE = 4096


def require(ok, message):
    if not ok:
        raise ValueError(message)


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def exports(image, table, crcs, end):
    """Decode PREL32 kernel_symbol records in the two adjacent export tables."""
    require(0 < table < crcs < end <= len(image), "invalid table bounds")
    require(
        (crcs - table) == 3 * (end - crcs) and (end - crcs) % 4 == 0,
        "unexpected ARM64 symbol table format",
    )
    result = {}
    for index, pos in enumerate(range(table, crcs, 12)):
        rel = struct.unpack_from("<i", image, pos + 4)[0]
        address = pos + 4 + rel
        require(0 < address < len(image), "bad symbol name offset")
        symbol = image[address : image.index(b"\0", address, address + 256)].decode("ascii")
        require(symbol and symbol not in result, "duplicate symbol")
        result[symbol] = u32(image, crcs + 4 * index)
    return result


def verify_reclaim_callback(image, system_map):
    """Check the M2481 ARM64 KCFI contract for the name-resolved slab worker."""
    addresses = {}
    for line in system_map.read_text().splitlines():
        fields = line.split()
        if len(fields) != 3 or fields[2] not in ("_text", "shrink_slab"):
            continue
        address, kind, symbol = fields
        require(kind in ("t", "T") and symbol not in addresses, f"ambiguous text symbol: {symbol}")
        addresses[symbol] = int(address, 16)
    require(len(addresses) == 2, "missing _text or shrink_slab")
    entry = addresses["shrink_slab"] - addresses["_text"]
    require(4 <= entry <= len(image) - 4 and entry % 4 == 0, "invalid shrink_slab address")
    # This is the compiler-generated type ID at the factory callback entry.
    # Only compare the built image. Never insert or overwrite type metadata.
    require(
        u32(image, entry - 4) == 0xC3B4BEAC,
        "shrink_slab KCFI mismatch: unsafe on M2481 under memory pressure",
    )


def validate(image, system_map, abi):
    require(
        image[56:60] == b"ARM\x64" and 0 < len(image) < 96 * 1024 * 1024 - PAGE,
        "expected an uncompressed ARM64 kernel",
    )
    release = (system_map.parent / "kernel.release").read_bytes().strip()
    require(b"Linux version " + release + b" " in image, "unexpected kernel release")
    verify_reclaim_callback(image, system_map)
    wanted = ["_text", "__start___ksymtab", "__start___kcrctab", "__stop___kcrctab_gpl"]
    addresses = {}
    for row in system_map.read_text().splitlines():
        addr, _, name = row.split(maxsplit=2)
        if name in wanted:
            addresses[name] = int(addr, 16)
    actual = exports(image, *(addresses[k] - addresses["_text"] for k in wanted[1:]))
    reference = build_abi(abi, system_map.parent)
    expected = {k: int(v, 16) for k, v in reference.items()}
    failed = sorted(k for k in expected if actual.get(k) != expected[k])
    require(not failed, f"{len(failed)} module ABI conflicts: {failed[:8]}")
    der = ssl.PEM_cert_to_DER_cert((abi / "stock.pem").read_text())
    require(
        hashlib.sha256(der).hexdigest() == CERT and der in image, "OEM module certificate missing"
    )
    print("Verified", len(expected), "M2481 exports and the OEM certificate")


def check_build(dist, abi):
    release = (dist / "kernel.release").read_bytes().strip()
    require(release == (dist / "expected.release").read_bytes().strip(), "release mismatch")
    config = set((dist / "kernel.config").read_text().splitlines())
    require(
        "CONFIG_CFI_CLANG=y" in config and "CONFIG_CFI_PERMISSIVE=y" not in config,
        "expected enforcing Clang CFI",
    )
    image = (dist / "Image").read_bytes()
    validate(image, dist / "System.map", abi)
    print("Verified shrink_slab callback type and enforcing CFI configuration")
    return image


def pack(factory, image):
    require(hashlib.sha256(factory).hexdigest() == FACTORY, "wrong stock boot")
    require(
        factory[:8] == b"ANDROID!"
        and u32(factory, 40) == 4
        and u32(factory, 12) == 0
        and u32(factory, 1580) == 0,
        "unexpected boot format",
    )
    header = bytearray(factory[:PAGE])
    struct.pack_into("<I", header, 8, len(image))
    # A stock AVB signature cannot authenticate a modified kernel.
    return bytes(header) + image + bytes(-len(image) % PAGE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument(
        "--abi", type=Path, default=Path(__file__).resolve().parents[1] / "device" / "m2481" / "abi"
    )
    args = parser.parse_args()
    check_build(args.dist, args.abi)
