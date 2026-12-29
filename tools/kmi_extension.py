#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Reproduce an additive vendor symbol list from an ACK android/ archive."""

from pathlib import Path
import argparse
import csv
import hashlib
import re
import tarfile

from vendor_abi import load_abi


ACK = "40b1a8089d75b9c7641d94b3418fe831671fedee"
STG_SHA = "3e52aafa0d2e9ede20e825ff85d2e262b4bb83624db4d11734df7cba9c3a6e6a"
TABLE = "android14-6.1-2026-03.tsv"


def candidates(archive, rows, abi):
    with tarfile.open(archive) as tf:
        stg = tf.extractfile("abi_gki_aarch64.stg").read()
        if hashlib.sha256(stg).hexdigest() != STG_SHA:
            raise ValueError("wrong STG revision, expected " + ACK)
        symbols = set()
        for member in tf:
            if (
                member.isfile()
                and re.fullmatch("abi_gki_aarch64_[a-z0-9_]+", member.name)
                and member.name != "abi_gki_aarch64_type_visibility"
            ):
                lines = tf.extractfile(member).read().decode().splitlines()
                symbols.update(x.strip() for x in lines if re.fullmatch(r"[A-Za-z_]\w*", x.strip()))
        exclude = set(tf.extractfile("abi_gki_protected_exports_aarch64").read().decode().split())
    stock, _ = load_abi(abi)
    exclude.update(stock)
    exclude.update((abi / "protected.txt").read_text().split())
    crcs = {
        k: int(v, 16)
        for k, v in re.findall(
            r'elf_symbol \{[^}]+?name: "([^"]+)"[^}]+?crc: (0x[0-9a-fA-F]+)', stg.decode()
        )
    }
    with rows.open(newline="") as f:
        actual = {
            r["name"]: int(r["crc"], 16)
            for r in csv.DictReader(f, delimiter="\t")
            if r["provider"] == "vmlinux"
        }
    return "".join(
        f"{k}\t0x{actual[k]:08x}\n"
        for k in sorted(symbols - exclude)
        if k in actual and actual[k] == crcs.get(k)
    )


def verify(dist, header, abi):
    rows = [row.split() for row in (abi / TABLE).read_text().splitlines()]
    approved = dict(rows)
    if not approved or len(rows) != len(approved):
        raise ValueError("invalid extension")
    with (dist / "kmi.tsv").open(newline="") as stream:
        entries = list(csv.DictReader(stream, delimiter="\t"))
    built = {x["name"]: x["crc"] for x in entries if x["provider"] == "vmlinux"}
    listed = {x["name"] for x in entries if x["listed"] == "1"}
    stock, _ = load_abi(abi)
    protected_header = header.with_name("gki_module_protected_exports.h")
    protected = set(re.findall(r'^\s*"([^"]+)",', protected_header.read_text(), re.M))
    emitted = set(re.findall(r'^\s*"([^"]+)",', header.read_text(), re.M))
    if not set((abi / "protected.txt").read_text().split()) <= protected:
        raise ValueError("missing protected WWAN exports")
    if approved.keys() & (stock.keys() | protected | listed):
        raise ValueError("extension collides with the existing module policy")
    if emitted != approved.keys() | stock.keys() | listed:
        raise ValueError("unexpected generated module policy")
    changed = [k for k in approved if built.get(k) != approved[k]]
    if changed:
        raise ValueError("ABI mismatch: " + repr(changed[:10]))
    print("additional KMI entries", len(approved))
    print("built-in exports listed in generated vendor header", len(emitted & built.keys()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--archive", type=Path)
    action.add_argument("--header", type=Path)
    parser.add_argument(
        "--abi", type=Path, default=Path(__file__).resolve().parents[1] / "device" / "m2481" / "abi"
    )
    args = parser.parse_args()
    if args.archive:
        print(candidates(args.archive, args.dist / "kmi.tsv", args.abi), end="")
    else:
        verify(args.dist, args.header, args.abi)
