On ath79/tiny the SPI-NOR uses 4 KiB erase blocks, so mtdsplit's squashfs-split starts `rootfs_data` on the first 4 KiB boundary after squashfs. Images built by `tplink-safeloader -j` always place the JFFS2 EOF marker (`deadc0de`) on a **64 KiB** boundary. Unless squashfs happens to end in the last 4 KiB of a 64 KiB block, `rootfs_data` starts on erased flash, fstools sees `FS_NONE`, and the device runs on a tmpfs overlay forever:

```
mount_root: no usable overlay filesystem found, using tmpfs overlay
```

The settings are lost on every reboot. Once the late jffs2 switch runs, it also copies the freshly generated defaults over whatever was saved.

RE355 v1 / RE450 v1 / v2 already build their sysupgrade image as kernel + rootfs + `pad-rootfs`, but their factory image still has the problem. So do **both** images of TL-WA850RE v2, TL-WPA8630P v2 and TL-WR902AC v1.

This adds `Device/tplink-safeloader-4k` and uses it for all tiny safeloader boards:

- `sysupgrade.bin` := `append-kernel | append-rootfs | pad-rootfs | check-size | append-metadata`. Safeloader's sysupgrade output for these boards only covers os-image..file-system, and tiny's `platform.sh` writes it raw, so only the marker position changes.
- `factory.bin` := `append-rootfs | pad-rootfs | tplink-safeloader factory`. There the file-system starts 64 KiB aligned, so a 4 KiB-aligned marker right after squashfs lands exactly at `rootfs_data`.

### Testing

I built images with the current snapshot ImageBuilder (r39467, all buildable affected profiles). Each image was laid out as the firmware MTD the way `mtdsplit_tplink` + squashfs-split do, and I read the first word of `rootfs_data`:

| image | before | after |
|---|---|---|
| tl-wr902ac-v1 factory | `0xffffffff` (tmpfs overlay) | `0xdeadc0de` |
| tl-wr902ac-v1 sysupgrade | `0xffffffff` (tmpfs overlay) | `0xdeadc0de` |
| re355-v1 / re450-v1 / re450-v2 sysupgrade | `0xdeadc0de` | `0xdeadc0de` |

- For tl-wr902ac-v1 the kernel and squashfs bytes are identical before and after, and the factory partition table is unchanged. The sysupgrade image is 8 KiB smaller (no 64 KiB padding).
- TL-WA850RE v2 and TL-WPA8630P v2 are `DEFAULT := n` and not in the ImageBuilder, so they were not built. They share the recipe.
- On a real RE450 v2 running 25.12.6 with this change:
  - The first boot after a forced flash logged `jffs2_scan_eraseblock(): End of filesystem marker found at 0x0` and formatted JFFS2.
  - Every boot after that logs `mount_root: switching to jffs2 overlay`.
  - Settings survived reboots, a cold power cycle and a keep-settings sysupgrade.

Not covered here: with the 6.18 kernel, RE355/RE450 factory images aren't produced with default packages, because the rootfs no longer fits the stock 6016 KiB file-system partition.

Related: https://forum.openwrt.org/t/tp-link-re355-v1-and-re450-v1-v2-moved-to-tiny-builds/241895
