#!/usr/bin/env python3
"""Offline check that an RE450 v2 image will get a writable JFFS2 overlay.

Lays the image out as the "firmware" MTD (4 KiB erase blocks, as on ath79/tiny),
then repeats the kernel's mtdsplit_tplink + mtdsplit_squashfs math to find where
rootfs_data will start, and reads the first word there:
  0xdeadc0de -> fstools formats JFFS2 on first boot (good)
  0x1985.... -> already JFFS2 (good)
  anything else (e.g. 0xffffffff) -> FS_NONE: tmpfs overlay, settings lost.

usage: check-overlay-marker.py <safeloader-bin> <image> [<image>...]
"""
import os, struct, subprocess, sys, tempfile, re

ERASE = 0x1000              # CONFIG_MTD_SPI_NOR_USE_4K_SECTORS=y on ath79/tiny
FW_SIZE = 0x1000000         # generous; only used to pad the emulated MTD
MIN_ROOTFS = 0x80000        # TPLINK_MIN_ROOTFS_OFFS
SQSH = b"hsqs"


def roundup(x, a):
    return (x + a - 1) & ~(a - 1)


def firmware_from_factory(tool, path):
    info = subprocess.run([tool, "-i", path], capture_output=True, text=True).stdout
    # flash addresses come from the image's embedded "[Partition table]"
    flash_table = info.split("[Partition table]", 1)[-1]
    bases = {m.group(3): int(m.group(1), 16)
             for m in re.finditer(r"^([0-9a-f]{8}) ([0-9a-f]{8}) (\S+)$", flash_table, re.M)}
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([tool, "-x", path, "-d", d], check=True, capture_output=True)
        fw = bytearray(b"\xff" * FW_SIZE)
        for name in ("os-image", "file-system"):
            if name not in bases:
                sys.exit(f"{path}: no {name} in partition table:\n{info}")
        fw_base = bases["os-image"]   # the firmware MTD starts at the kernel
        for name in ("os-image", "file-system"):
            blob = open(os.path.join(d, name), "rb").read()
            off = bases[name] - fw_base
            fw[off:off + len(blob)] = blob
    return bytes(fw)


def check(fw, label):
    ver = struct.unpack_from("<I", fw, 0)[0]
    kofs, klen, rofs = struct.unpack_from(">III", fw, 128 if ver == 1 else 0x74)
    if ver not in (1, 2, 3):
        kofs = klen = rofs = 0
    if fw[rofs:rofs + 4] != SQSH:
        rofs = next((o for o in range(MIN_ROOTFS, len(fw), ERASE) if fw[o:o + 4] == SQSH), None)
        if rofs is None:
            print(f"{label}: FAIL no squashfs found"); return False
    used = struct.unpack_from("<Q", fw, rofs + 40)[0]
    data = roundup(rofs + used, ERASE)
    word = struct.unpack_from(">I", fw, data)[0]
    free = 0
    ok = word == 0xdeadc0de or (word >> 16) == 0x1985
    print(f"{label}: kernel 0x{klen + kofs:x}, rootfs @0x{rofs:x} squashfs 0x{used:x}, "
          f"rootfs_data @0x{data:x} first word 0x{word:08x} -> "
          f"{'OK, JFFS2 overlay' if ok else 'FAIL, tmpfs overlay (settings lost)'}")
    return ok


def main():
    tool, imgs = sys.argv[1], sys.argv[2:]
    good = True
    for p in imgs:
        if "factory" in os.path.basename(p):
            fw = firmware_from_factory(tool, p)
        else:
            fw = open(p, "rb").read().ljust(FW_SIZE, b"\xff")
        good &= check(fw, os.path.basename(p))
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
