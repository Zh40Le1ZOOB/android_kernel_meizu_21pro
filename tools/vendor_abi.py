#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare versioned exports. This does not establish runtime compatibility."""

import argparse
import csv
import hashlib
import json
from pathlib import Path


def load_abi(abi):
    expected = {}
    consumers = {}
    for row in (abi / "stock.tsv").read_text().splitlines():
        name, crc, modules = row.split()
        if name in expected:
            raise ValueError("duplicate M2481 export: " + name)
        expected[name] = crc
        if modules != "-":
            consumers[name] = modules
    if len(expected) != 6503 or len(consumers) != 3281:
        raise ValueError("incomplete M2481 reference")
    return expected, consumers


def build_abi(abi, dist):
    policy = json.loads((abi / "ack.json").read_text())
    if (dist / "ack-commit").read_text().strip() != policy["common"]:
        raise ValueError("unexpected Android common revision")
    if (dist / "kernel.release").read_text().strip() != policy["release"]:
        raise ValueError("unexpected kernel release")
    stock, consumers = load_abi(abi)
    with (dist / "kmi.tsv").open(newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t")
        ack = {r["name"]: r["ack_crc"] for r in rows if r["listed"] == "1"}
    # Pin the sorted name/version pairs from the unmodified ACK STG for offline packaging.
    reference = "".join(f"{k} {ack[k]}\n" for k in sorted(ack))
    if hashlib.sha256(reference.encode()).hexdigest() != policy["kmi_sha256"]:
        raise ValueError("wrong arm64 ACK reference")
    # Exceptions may only describe unlisted symbols without device consumers.
    absent = set(policy["unavailable"])
    unlisted = policy["unlisted"]
    optional = stock.keys() - consumers.keys() - ack.keys()
    if not (absent | unlisted.keys()) <= optional or absent & unlisted.keys():
        raise ValueError("recheck optional Flyme exports")

    expected = {k: ack.get(k, v) for k, v in stock.items() if k not in absent}
    expected.update(unlisted)
    actual = set()
    for row in (dist / "filename-abi.tsv").read_text().splitlines():
        module, name, public, native = row.split()
        if name in {"__mod_lruvec_state", "mem_cgroup_id_put2"} and name not in ack:
            expected[name] = public
        if public != expected[name] or native != stock[name] or public == native:
            raise ValueError("unexpected filename ABI for " + name)
        actual.add((module, name))
    required = {
        (module.replace("-", "_"), name)
        for name, names in consumers.items()
        if expected[name] != stock[name]
        for module in names.split(",")
    }
    if actual != required:
        raise ValueError("filename ABI does not cover exactly the installed consumers")
    print("verified compatibility records", len(actual))
    return expected


def compare(symvers, abi):
    expected, consumers = load_abi(abi)
    actual = {}
    for line in symvers.read_text().splitlines():
        crc, symbol, provider, *_ = line.split()
        if provider == "vmlinux":
            actual[symbol] = crc
    target = build_abi(abi, symvers.parent)
    for group, names, versions in (
        ("stock-direct", consumers, expected),
        ("stock-all", expected, expected),
        ("target", target, target),
    ):
        missing = names.keys() - actual.keys()
        changed = {k for k in names.keys() & actual.keys() if actual[k] != versions[k]}
        print(
            group,
            "match",
            len(names) - len(missing) - len(changed),
            "missing",
            len(missing),
            "different",
            len(changed),
        )
    print("additional exports", len(actual.keys() - expected.keys()))
    failed = [k for k, v in target.items() if actual.get(k) != v]
    for k in sorted(failed):
        print(k, target[k], actual.get(k, "absent"), consumers.get(k, "-"), sep="\t")
    return not failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("symvers", type=Path)
    parser.add_argument(
        "--abi", type=Path, default=Path(__file__).resolve().parents[1] / "device" / "m2481" / "abi"
    )
    args = parser.parse_args()
    raise SystemExit(0 if compare(args.symvers, args.abi) else 1)
