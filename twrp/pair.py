#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bind independently built artifacts after both checks pass."""

import json
from pathlib import Path
import subprocess

from port import kernel, require, sha


def pair(dist, recovery):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    for stamp in (dist / "source-commit", recovery / "recovery-commit"):
        require(stamp.read_text().strip() == head, "wrong source commit")
    digest = sha((recovery / "recovery.img").read_bytes())
    require(digest == (recovery / "SHA256SUMS").read_text().split()[0], "wrong recovery")
    return dict(source=head, kernel=kernel(dist), recovery=digest, kernel_bytes=0)


if __name__ == "__main__":
    result = pair(Path("dist/device"), Path("result"))
    Path("pair.json").write_text(json.dumps(result, indent=2) + "\n")
