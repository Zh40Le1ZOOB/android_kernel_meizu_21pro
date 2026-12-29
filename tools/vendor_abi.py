#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare versioned exports. This does not establish runtime compatibility."""

import argparse
import csv
import hashlib
from pathlib import Path

ACK_SHA256 = "ab044299119fad65b18b35c78eae626265474c7ea5b573307d3f6c22ab1da43a"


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


# These optional Flyme exports have no installed consumers or ACK requirement.
# Keep the stock manifest intact so firmware changes fail the check below.
UNUSED = set(
    """ttm_tt_unpopulate ufshcd_mcq_config_mac ufshcd_mcq_read_cqis
    ufshcd_mcq_make_queues_operational cgroup_add_dfl_cftypes
    shrink_active_list shrink_inactive_list shrink_list""".split()
)
UNUSED.update(
    prefix + "android_vh_" + hook
    for prefix in ("__tracepoint_", "__traceiter_")
    for hook in (
        "free_one_page_bypass",
        "rmqueue_smallest_bypass",
        "enable_thermal_genl_check",
        "enable_thermal_power_throttle",
    )
)


def build_abi(abi, dist):
    stock, consumers = load_abi(abi)
    with (dist / "kmi.tsv").open(newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t")
        ack = {r["name"]: r["ack_crc"] for r in rows if r["listed"] == "1"}
    # Pin the sorted name/version pairs from the unmodified ACK STG for offline packaging.
    reference = "".join(f"{k} {ack[k]}\n" for k in sorted(ack))
    if hashlib.sha256(reference.encode()).hexdigest() != ACK_SHA256:
        raise ValueError("wrong arm64 ACK reference")
    if not UNUSED <= stock.keys() or UNUSED & (consumers.keys() | ack.keys()):
        raise ValueError("recheck optional Flyme exports")

    expected = {k: ack.get(k, v) for k, v in stock.items() if k not in UNUSED}
    expected["xhci_vendor_get_ops"] = "0x52ad791e"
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
