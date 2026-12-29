#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""M2481 recovery configuration shared by source builds and ramdisk builds."""

from pathlib import Path
import hashlib
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
DEVICE = ROOT / "twrp/device/meizu/m2481"
INIT = "system/etc/init/hw/init.rc"
USB = "init.recovery.usb.rc"
FSTAB = "system/etc/recovery.fstab"
REQUIRED = """
BLK_DEV_INITRD RD_LZ4 MODULES MODVERSIONS CONFIGFS_FS USB_CONFIGFS
USB_CONFIGFS_F_FS USB_CONFIGFS_UEVENT F2FS_FS F2FS_FS_XATTR F2FS_FS_SECURITY
F2FS_FS_COMPRESSION F2FS_FS_LZ4 F2FS_FS_ZSTD EXT4_FS EROFS_FS FS_ENCRYPTION
FS_ENCRYPTION_INLINE_CRYPT BLK_INLINE_ENCRYPTION DM_CRYPT DM_DEFAULT_KEY
DM_SNAPSHOT DM_USER DM_VERITY CRYPTO_XTS CRYPTO_CTS
""".split()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def kernel(dist):
    sys.path.insert(0, str(ROOT / "tools"))
    from boot_image import check_build

    config = set((dist / "kernel.config").read_text().splitlines())
    missing = [key for key in REQUIRED if "CONFIG_" + key + "=y" not in config]
    require(not missing, f"missing built-in options: {missing}")
    image = check_build(dist, ROOT / "device" / "m2481" / "abi")
    digest = sha(image)
    require(digest == (dist / "Image.sha256").read_text().split()[0], "wrong Image")
    print("Recovery kernel requirements:", len(REQUIRED), "Image:", digest)
    return digest


def common_init(data):
    """Leave service definitions and pstore intact. Device rc owns all USB modes."""
    lines = data.decode().splitlines()
    result, removed = [], []
    skip = False
    for line in lines:
        if line.startswith(("on ", "service ", "import ")):
            skip = line.startswith(
                ("on fs && property:sys.usb.configfs=", "on property:sys.usb.config=")
            )
            if skip:
                removed.append(line)
        if not skip and not line.strip().startswith(("mkdir /dev/usb-ffs", "mount functionfs ")):
            result.append(line.rstrip())
    out = "\n".join(result).rstrip() + "\n"
    require(
        len(removed) == 12
        and "mount pstore pstore" in out
        and "service fastbootd " in out
        and "service adbd " in out
        and "import /init.recovery.usb.rc" in out
        and "usb_gadget/" not in out,
        "unexpected recovery init USB layout",
    )
    return out.encode()


def check_files(files):
    text = (files[INIT] + b"\n" + files[USB]).decode()
    for fn in ("adb", "fastboot", "mtp"):
        require(text.count("mount functionfs " + fn + " ") == 1, "FunctionFS " + fn)
    require(
        text.count("start fastbootd\n") == 1 and text.count("stop fastbootd\n") == 1,
        "fastbootd lifecycle",
    )
    for mode in ("adb", "mtp", "mtp,adb", "sideload", "fastboot"):
        handlers = [
            s
            for s in text.split("\non ")
            if "property:sys.usb.config=" + mode in s.splitlines()[0].split()
            and "write /config/usb_gadget/g1/UDC ${sys.usb.controller}" in s
        ]
        require(
            len(handlers) == 1 and "property:sys.usb.controller=*" in handlers[0].splitlines()[0],
            "ambiguous USB mode " + mode,
        )
    fs = [s.split() for s in files[FSTAB].decode().splitlines() if s and not s.startswith("#")]
    for mnt in ("/data", "/metadata", "/system_dlkm", "/vendor_dlkm"):
        require(sum(row[1] == mnt for row in fs) == 1, "fstab " + mnt)
    data = next(row for row in fs if row[1] == "/data")
    require(
        "inlinecrypt" in data[3].split(",")
        and "compress_mode=user" in data[3]
        and "wrappedkey_v0" in data[4]
        and "checkpoint=fs" in data[4],
        "unexpected data options",
    )


def overlay(init):
    files = {
        INIT: common_init(init),
        USB: (DEVICE / "recovery/root" / USB).read_bytes(),
        FSTAB: (DEVICE / "recovery.fstab").read_bytes(),
    }
    check_files(files)
    return files


def prepare(tree, dist):
    """Apply to a fresh checkout of the pinned upstream device tree in an AOSP tree."""
    kernel(dist)
    device = tree / "device/meizu/m2481"
    init = tree / "bootable/recovery/etc/init.rc"
    require(
        (device / "recovery/root/vendor/bin/start_crypto_services.sh").is_file(),
        "missing M2481 vendor files",
    )
    patch = overlay(init.read_bytes())
    shutil.copytree(DEVICE, device, dirs_exist_ok=True)
    (device / "prebuilt/kernel").unlink(missing_ok=True)
    (device / "prebuilt").mkdir(exist_ok=True)
    shutil.copyfile(dist / "Image", device / "prebuilt/Image")
    init.write_bytes(patch[INIT])


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
