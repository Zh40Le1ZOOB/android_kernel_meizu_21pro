#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Package the verified M2481 image with the builder's own AVB signing key."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys

from boot_image import pack, check_build

FINGERPRINT = (
    "meizu/meizu_21Pro_CN/meizu21Pro:16/"
    "BQ2A.251016.001-BP2A.250605.031.A3/1763701752:user/release-keys"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", "dist", "output_dir", "avbtool", "private_key"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    image = check_build(args.dist, Path(__file__).resolve().parents[1] / "device" / "m2481" / "abi")
    boot = pack(args.stock.read_bytes(), image)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    target = args.output_dir / "boot.img"
    with target.open("xb") as stream:
        stream.write(boot)
    avb = [sys.executable, str(args.avbtool)]
    signing = ["--image", str(target), "--key", str(args.private_key)]
    try:
        subprocess.run(
            avb
            + ["add_hash_footer"]
            + signing
            + [
                "--partition_size",
                "100663296",
                "--partition_name",
                "boot",
                "--hash_algorithm",
                "sha256",
                "--salt",
                hashlib.sha256(image).hexdigest(),
                "--algorithm",
                "SHA256_RSA4096",
                "--rollback_index",
                "1696464000",
                "--prop",
                "com.android.build.boot.os_version:14",
                "--prop",
                "com.android.build.boot.fingerprint:" + FINGERPRINT,
                "--prop",
                "com.android.build.boot.security_patch:2023-10-05",
            ],
            check=True,
        )
        subprocess.run(avb + ["verify_image"] + signing, check=True)
        data = target.read_bytes()
        if len(data) != 100663296 or not data.startswith(boot):
            raise ValueError("image changed during signing")
    except Exception:
        target.unlink()
        raise
    print(hashlib.sha256(data).hexdigest(), target)


if __name__ == "__main__":
    main()
