#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Audit this ACK revision's arm64 symbol lists and STG independently of OEM CRCs."""

import argparse
from collections import Counter
from pathlib import Path
import re


def reference(android):
    symbols = set()
    base = android / "abi_gki_aarch64"
    for path in [base, *android.glob("abi_gki_aarch64_*")]:
        if path.name.endswith("_m2481"):
            continue
        for row in path.read_text().splitlines():
            name = row.partition("#")[0].strip()
            if name and not name.startswith("["):
                symbols.add(name)
    stg = base.with_suffix(".stg").read_text()
    crcs = {
        k: int(v, 16)
        for k, v in re.findall(
            r'elf_symbol \{[^}]+?name: "([^"]+)"[^}]+?crc: (0x[0-9a-fA-F]+)', stg
        )
    }
    if not symbols or not crcs:
        raise ValueError("empty ACK reference")
    return symbols, crcs


def validate_header(symbols, header):
    names = set(re.findall(r'^\s*"([^"]+)",', header.read_text(), re.M))
    missing = symbols - names
    malformed = {s for s in names if "[" in s or "]" in s}
    if missing or malformed:
        raise ValueError(
            f"KMI header missing {sorted(missing)[:5]}, malformed {sorted(malformed)[:5]}"
        )
    abi = Path(__file__).resolve().parents[1] / "device/m2481/abi"
    stock = {line.split()[0] for line in (abi / "stock.tsv").read_text().splitlines()}
    if names != symbols | stock:
        raise ValueError("unexpected generated module policy")
    protected = header.with_name("gki_module_protected_exports.h")
    exported = set(re.findall(r'^\s*"([^"]+)",', protected.read_text(), re.M))
    if not set((abi / "protected.txt").read_text().split()) <= exported:
        raise ValueError("missing protected WWAN exports")
    print("arm64 names in generated header", len(symbols))


def audit(dist, symbols, crcs):
    exports = {}
    for row in (dist / "Module.symvers").read_text().splitlines():
        crc, name, provider, kind, *ns = row.split()
        if name in exports:
            raise ValueError("duplicate provider for " + name)
        exports[name] = int(crc, 16), provider, kind, "".join(ns)
    counts = Counter()
    with (dist / "kmi.tsv").open("w", newline="") as f:
        print(
            "name",
            "listed",
            "ack_crc",
            "crc",
            "provider",
            "export",
            "namespace",
            "status",
            sep="\t",
            file=f,
        )
        for name in sorted(symbols | crcs.keys() | exports.keys()):
            crc, provider, kind, ns = exports.get(name, (None, "-", "-", ""))
            status = (
                "missing"
                if crc is None
                else "unversioned-reference"
                if name in symbols and name not in crcs
                else "additional"
                if name not in crcs
                else "match"
                if crc == crcs[name]
                else "changed"
            )
            if name in symbols:
                if status != "match":
                    print(name, status, provider)
                counts["list", status] += 1
            if name in crcs:
                counts["stg", status] += 1
            fmt = lambda value: "-" if value is None else f"0x{value:08x}"
            print(
                name,
                int(name in symbols),
                fmt(crcs.get(name)),
                fmt(crc),
                provider,
                kind,
                ns,
                status,
                sep="\t",
                file=f,
            )
    print(
        "vmlinux", sum(v[1] == "vmlinux" for v in exports.values()), "all providers", len(exports)
    )
    print("arm64 list", len(symbols), "STG with CRC", len(crcs))
    for (group, status), count in sorted(counts.items()):
        print(group, status, count)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--android", type=Path, default=Path("common/android"))
    parser.add_argument("--header", type=Path)
    args = parser.parse_args()
    listed, crcs = reference(args.android)
    if listed != crcs.keys():
        raise SystemExit("incomplete ACK KMI reference")
    if args.header:
        validate_header(listed, args.header)
    counts = audit(args.dist, listed, crcs)
    if counts["list", "match"] != len(listed):
        raise SystemExit("reference GKI ABI mismatch")
