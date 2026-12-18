# OpenWrt 25.12.6 for TP-Link RE450 v2, with fixes

Community build of OpenWrt 25.12.6 (`ath79/tiny`, `tplink_re450-v2`) that fixes
two problems that show up on this device:

1. **Settings are lost after every reboot** when the device was flashed with the
   factory image.
2. **Installing packages fills the flash half way.** `apk add` unpacks
   dependencies until the overlay is full and leaves them partly installed.

It keeps full LuCI and uses the **official** 25.12.6 kernel, so `kmod-*`
packages install from the official feeds.

Everything here was tested on a real RE450 v2 (hardware 2.x): reboots,
a cold power cycle, keep-settings sysupgrade, package installs, LuCI, and
5 GHz client + AP on the same radio.

> Not an official OpenWrt build. Flash at your own risk, and back up your
> `art` (Wi-Fi calibration) and `info` (MAC address) partitions first.

## Downloads

See the [latest release](../../releases/latest).

| file | use |
|---|---|
| `openwrt-25.12.6-ath79-tiny-tplink_re450-v2-squashfs-sysupgrade.bin` | main image, full LuCI. Flash from OpenWrt 25.12. |
| `openwrt-25.12.6-stage1-noluci-…-squashfs-factory.bin` | first step from TP-Link stock firmware (no LuCI) |
| `openwrt-25.12.6-stage1-noluci-…-squashfs-sysupgrade.bin` | first step from OpenWrt 24.10 or older |
| `SHA256SUMS` | checksums |
| `apk-mbedtls-3.0.5-r4.apk`, `apk-tools-3.0.5-source.tar.zst` | the patched package manager and its source |

### Which image

- **Already on OpenWrt 25.12.x:** main `sysupgrade.bin`. Keeping settings works.
- **On OpenWrt 24.10 or older:** the flash layout changed in 25.12 (4 KiB erase
  blocks, larger firmware partition), so old settings can't be kept, and the
  main image (6061 KiB) is too big for the old 6016 KiB partition:
  1. `sysupgrade -n -F stage1-…-sysupgrade.bin` (in LuCI: untick *Keep
     settings*, tick *Force*).
  2. Then the main sysupgrade image.
- **On TP-Link stock firmware:** `stage1-…-factory.bin` from the stock web UI,
  then the main sysupgrade image from OpenWrt. With LuCI, the image doesn't fit
  the stock loader's 3776 KiB root filesystem limit.

After the first boot, `logread | grep mount_root` should say
`switching to jffs2 overlay`.

## Fix 1: settings lost after reboot

ath79/tiny uses 4 KiB SPI-NOR erase blocks. The kernel (mtdsplit
squashfs-split) starts the `rootfs_data` partition on the first 4 KiB
boundary after squashfs. TP-Link "safeloader" images get their JFFS2
"format me" marker (`deadc0de`) from `tplink-safeloader -j`, which always
puts it on a **64 KiB** boundary. So `rootfs_data` usually starts on blank
flash, fstools finds no marker and falls back to RAM:

```
mount_root: no usable overlay filesystem found, using tmpfs overlay
```

Changes live only until the next reboot. Once the late JFFS2 switch runs, it
copies the regenerated defaults over whatever had been saved.

**Fix:** run `pad-rootfs` (which places the marker on a 4 KiB boundary) before
`tplink-safeloader` for the factory image. The RE450 sysupgrade image upstream
was already built that way.
[`patches/openwrt-25.12/`](patches/openwrt-25.12/)

`tools/check-overlay-marker.py` checks any of these images offline. It lays
the image out the way the kernel splits it and reads the first word of
`rootfs_data`. Upstream-style factory image: `0xffffffff` (settings lost).
These images: `0xdeadc0de`.

```
python3 tools/check-overlay-marker.py <path-to>/tplink-safeloader image.bin
```

**OpenWrt main is affected more widely.** Since `ath79: tiny: set default
BLOCKSIZE to 4 KB`, the same bug hits both images of TL-WR902AC v1, and by the
same recipe TL-WA850RE v2 and TL-WPA8630P v2: there, even a normal sysupgrade
loses settings. A fix for main is in
[`patches/upstream/`](patches/upstream/) (see below).

## Fix 2: package installs filling the flash

OpenWrt 25.12 replaced opkg with apk. opkg refused installs that didn't fit;
apk 3 doesn't check. On a 1.6 MB overlay, `apk add python3-light` (≈11.6 MB
installed) unpacked dependencies until `No space left on device`, and still
recorded `python3-light` in `/etc/apk/world`.

**Fix:** a patch to apk (`apk-mbedtls` 3.0.5-r4) that compares the extra
installed size, plus apk's own database, with the free space on `/`
**before** changing anything:

```
ERROR: Not enough free space: need 12.3 MiB (installed size plus database
reserve), only 1400 KiB available. Nothing was changed.
Set APK_NO_SPACE_CHECK=1 to try anyway.
```

LuCI's package manager runs `apk`, so it is covered too. Sizes are
uncompressed and JFFS2 compresses, so the check is cautious: packages just
over the line (e.g. `luci-app-sqm`) can be forced with
`APK_NO_SPACE_CHECK=1 apk add <pkg>`. Its version (r4) is newer than the
official r3, so `apk upgrade` keeps it.

Measured JFFS2 compression on the device, to show how cautious the check is:

| data | on disk |
|---|---|
| programs | −24% |
| LuCI JavaScript | −55% |
| config files | −57% |
| random / already compressed | ±0 |

## Other changes

- **squashfs** uses xz with 512 KiB blocks instead of 64 KiB: about 300 KB
  smaller, which is more room for settings and packages (1.6 MB free with LuCI).
- **PPP/PPPoE removed** (`ppp`, `ppp-mod-pppoe` and their kmods). An extender
  doesn't need it. The 3 KB `luci-proto-ppp` page stays because LuCI
  requires it.
- **Kernel, kmods and everything else** are the official 25.12.6 builds (built
  with the official ImageBuilder).

## 5 GHz extender (client + AP on one radio)

Works with the driver in this build (ath10k-ct allows 16 managed + 16 AP
interfaces, one channel). Things to know:

- **The AP only runs while the client is connected.** OpenWrt starts it on the
  uplink's channel after the client associates, and stops it when the client
  drops.
- **Set the Country Code** on both radios (Network → Wireless → Edit →
  Advanced Settings). The RE450 has no default, and the world domain blocks
  5 GHz APs.
- **Avoid DFS channels (52-144) on the main router** if you can. The AP needs
  60 s (or 10 min) of radar checking there, and a radar hit stops it.
- **India (IN):** tested on the device. Client + AP work on 36-48 and 149-165.
  India's regulatory entry defines no DFS region, so the 5 GHz driver logs
  `DFS region 0x0 not supported, will trigger radar for every pulse`. Keep the
  main router on 36-48 or 149-165 there. A 2.4 GHz AP is a fallback that works
  whatever the uplink channel is.

The Ethernet port is on LAN: devices plugged in get DHCP and reach the internet
through the Wi-Fi uplink.

## Known quirks

- **5 GHz chip start-up:** after a cold power-up the QCA9880 sometimes misses
  the driver's first start (`failed to wait for target init: -145`, `warm reset
  attempt 1 of 3`). It recovers on the next attempt, about 30 s later. If all
  three ever fail, 5 GHz stays down until a reboot.
- **Harmless boot messages:** `kernel/rootfs … force read-only`, `overlayfs:
  upper fs does not support tmpfile`, `failed to sync jffs2 overlay` (first
  boot only), and, until the uplink is up, dnsmasq "no servers" and odhcpd
  "no default route".

## Upstream

[`patches/upstream/`](patches/upstream/) holds both fixes rebased on current
upstream, each with a full commit message and PR/MR description (not yet
submitted):

- **OpenWrt main:** `ath79: tiny: fix JFFS2 overlay marker in TP-Link
  safeloader images`, for all tiny safeloader boards (RE355 v1, RE450 v1/v2,
  TL-WA850RE v2, TL-WPA8630P v2, TL-WR902AC v1), both factory and sysupgrade.
  Verified with the snapshot ImageBuilder (TL-WR902AC v1: `0xffffffff` →
  `0xdeadc0de` for both images, kernel and squashfs bytes unchanged).
- **apk-tools master:** `commit: refuse changes that do not fit on the root
  filesystem`, with a `--no-space-check` commit option and a regression test.
  The test fails without the change; the existing suite passes.

## Rebuilding

Official ImageBuilder for 25.12.6 ath79/tiny, then:

1. Apply `patches/openwrt-25.12/0001-imagebuilder-tiny-tp-link-factory-pad-rootfs.patch`.
2. Set `CONFIG_TARGET_SQUASHFS_BLOCK_SIZE=512` in its `.config`.
3. Put `apk-mbedtls-3.0.5-r4.apk` in `packages/`. It's built from apk-tools
   3.0.5 with OpenWrt's patches plus
   `apk-3.0.5-0200-commit-refuse-when-not-enough-free-space.patch`, with
   `PKG_RELEASE` 4.
4. Build:

```
make image PROFILE=tplink_re450-v2 PACKAGES="luci apk-mbedtls -ppp -ppp-mod-pppoe"
make image PROFILE=tplink_re450-v2 PACKAGES="apk-mbedtls -ppp -ppp-mod-pppoe" EXTRA_IMAGE_NAME=stage1-noluci
```

## Source

OpenWrt source: tag `v25.12.6` of https://git.openwrt.org/openwrt/openwrt.git
(the images are built from its official ImageBuilder) plus the patches in this
repository. The patched package manager's source (apk-tools 3.0.5) is attached
to the release. OpenWrt and apk-tools are GPL-2.0; the patches here are under
the same license.
