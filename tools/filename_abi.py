#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Derive the per-consumer compatibility table from two native Kbuild runs."""

import argparse
from pathlib import Path
import re

from vendor_abi import load_abi


def versions(path):
    return dict(re.findall(r"^#SYMVER (\w+) (0x[0-9a-f]{8})$", path.read_text(), re.M))


def generate(abi, src, obj, units):
    stock, consumers = load_abi(abi)
    entries = []
    for unit in units:
        source = obj / unit
        cmd = source.with_name(f".{source.name}.o.cmd")
        public = versions(cmd)
        native = versions(cmd.with_suffix(".flyme"))
        if not native or public.keys() != native.keys():
            raise ValueError(f"inconsistent exports in {unit}")

        for name in sorted(public.keys() & consumers.keys()):
            if public[name] == native[name]:
                continue
            if native[name] != stock[name]:
                raise ValueError(f"{unit}: unexpected native version for {name}")
            for consumer in consumers[name].split(","):
                module = consumer.replace("-", "_")
                if not re.fullmatch(r"\w+", module):
                    raise ValueError("invalid module name: " + module)
                entries.append(f'{{ "{module}", "{name}", {public[name]}, {native[name]} }},\n')
                print(module, name, public[name], native[name], sep="\t")

    if not entries or len(set(entries)) != len(entries):
        raise ValueError("invalid filename ABI table")
    (src / "kernel/module/m2481-versions.h").write_text("".join(sorted(entries)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("abi", type=Path)
    parser.add_argument("src", type=Path)
    parser.add_argument("obj", type=Path)
    parser.add_argument("units", nargs="+")
    args = parser.parse_args()
    generate(args.abi, args.src, args.obj, args.units)
