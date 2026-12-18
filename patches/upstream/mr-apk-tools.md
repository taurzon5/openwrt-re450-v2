**commit: refuse changes that do not fit on the root filesystem**

apk extracts packages directly into place. When the filesystem holding the root runs out of space part way through a commit, some packages are left partially extracted, and the requested packages are still added to world.

This is easy to hit on small flash devices. OpenWrt 25.12 switched from opkg to apk, and its writable overlay is often 1-2 MiB of JFFS2. opkg refused such installs up front ("Only have N kb available…"); apk currently doesn't. Reproduced on a TP-Link RE450 with OpenWrt 25.12.6:

```
# apk add python3-light
...
ERROR: libpython3-3.13-3.13.18-r1: failed to extract usr/lib/libpython3.13.so.1.0: No space left on device
...
ERROR: python3-light-3.13.18-r1: failed to extract usr/lib/python3.13/ntpath.pyc: No space left on device
2 errors; 12.0 MiB in 140 packages
# grep python3 /etc/apk/world
python3-light
```

### Change

- Before running the pre-commit hooks, compare the changeset's additional installed size, plus the current size of the installed database (it is rewritten afterwards), against `f_bavail` of the filesystem holding the root.
- If it doesn't fit, fail with `ENOSPC` before touching anything:

  ```
  ERROR: Not enough free space: need 12 MiB, only 1400 KiB available. Nothing was changed. Use --no-space-check to try anyway.
  ```

- New commit option `--[no-]space-check`, next to `--[no-]commit-hooks` and documented in apk(8).
- `--simulate` isn't checked.

### Limitations

These are open to discussion:

- Installed sizes are uncompressed. On compressing filesystems (JFFS2, ubifs, btrfs with compression) the check is conservative, which is why there's an opt-out.
- Only the filesystem holding the root is checked. Setups with a separate `/usr` etc. are only partially covered.

### Tests

- New `test/user/space-check.sh`:
  - installs into a 1 MiB tmpfs inside an unprivileged user + mount namespace (skipped where `unshare` isn't allowed)
  - checks that an oversized install is refused with no files extracted and world unchanged
  - checks that small installs work, `--simulate` isn't blocked, and `--no-space-check` restores the old behaviour
- Without the change, the new test fails ("missing free space error").
- Full suite with the change: 170 OK. `command-parsing.sh`, `mkpkg.sh` and `adbgen.sh` fail identically on unmodified master in my environment (built with `-Ddocs=disabled -Dhelp=disabled -Dlua=disabled`, no cmocka).
- The same check, as an OpenWrt-local patch on apk 3.0.5, was run on the RE450:
  - `python3-light` was refused cleanly
  - `nano` and `kmod-tun` installed normally
  - `--no-space-check`'s equivalent restored the old behaviour
