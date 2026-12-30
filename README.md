<h1 align="center">SnapACE</h1>
<p align="center">
  <a aria-label="License" href="https://github.com/BlackFrogKok/SnapAce/blob/main/LICENSE">
    <img src="https://img.shields.io/github/license/BlackFrogKok/SnapAce">
  </a>
  <a aria-label="Last commit" href="https://github.com/BlackFrogKok/SnapAce/commits/">
    <img src="https://img.shields.io/github/last-commit/BlackFrogKok/SnapAce">
  </a>
  <a aria-label="Tests" href="https://github.com/andreasscheck/SnapAce/actions/workflows/tests.yml">
    <img src="https://github.com/andreasscheck/SnapAce/actions/workflows/tests.yml/badge.svg">
  </a>
  <img src="https://img.shields.io/badge/stage-beta-orange">
</p>
<p align="center">
Integration of the Anycubic ACE Pro with the Snapmaker U1 printer as external filament storage.
</p>

## Contents

- [Features](#features)
- [Pinout and Wiring](#pinout-and-wiring)
- [Installation](#installation)
  - [Map extruders to ACE gates](#map-extruders-to-ace-gates)
  - [Alternative: bake SnapAce into a firmware image](#alternative-bake-snapace-into-a-firmware-image)
  - [Faster iteration: push straight to a running printer](#faster-iteration-push-straight-to-a-running-printer)
- [Status UI (`/ace`)](#status-ui-ace)
- [Tool count cleanup](#tool-count-cleanup-baked-in-build-only)
- [Repository Structure](#repository-structure)
- [Development](#development)
- [Release Notes](#release-notes)
- [Support](#support)

## Features

- Feeds and retracts filament from the ACE Pro's 4 gates on extruder
  switch, with per-gate feed assist kept in sync with whichever extruder is
  actually printing.
- Reads RFID tag data (material, brand, color) off each gate and applies it
  to the printer's filament config.
- Drives the ACE Pro's built-in dryer.
- A status/control web UI at `/ace` — gate state, RFID data, feed
  assist, manual jog, dryer controls and the extruder-to-gate mapping, live
  over Moonraker's existing WebSocket API (see [Status UI](#status-ui-ace)).
- Removes 28 dead tool-change buttons (`T4`-`T31`) that stock firmware
  shows for extruders the U1 doesn't have (baked-in build only, see
  [Tool count cleanup](#tool-count-cleanup-baked-in-build-only)).

## Pinout and Wiring
**You will need to make a cable to connect the ACE to a USB**

<img src="./.github/img/pinout.png" alt="drawing" width="70%"/>

## Installation

1.  **Custom Firmware:** Install the latest [Paxx12](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware) custom firmware to gain SSH access to your Snapmaker U1.
2.  **Enable Debug Mode:**
    *   Connect to your printer via SSH.
    *   Execute the following command to enable debug mode:
        ```bash
        touch /oem/.debug
        ```
> [!NOTE]
> This mode allows user files to persist after a reboot.
> [!WARNING]
> Enabling debug mode will reset your Wi-Fi settings. You will need to reconnect to your Wi-Fi network after the printer reboots.
3.  **Install Extra Modules:**
    *   Copy [klipper/extras/ace.py](klipper/extras/ace.py) and
        [klipper/extras/filament_feed.py](klipper/extras/filament_feed.py)
        from this repository to `/home/lava/klipper/klippy/extras/` on your printer.
> [!IMPORTANT]
> Rename the stock `filament_feed.py` to `filament_feed_stock.py` before copying the new one.
4.  **Install Kinematics Module:**
    *   Copy [klipper/kinematics/extruder.py](klipper/kinematics/extruder.py)
        from this repository to `/home/lava/klipper/klippy/kinematics/`.
> [!IMPORTANT]
> Rename the stock `extruder.py` to `extruder_stock.py` before copying the new one.
5.  **Configure Klipper:**
    *   Copy [ace.cfg](ace.cfg) to the custom config directory: `/config/extended/klipper/`.
6.  **Calibrate Feeding Length:**
    *   Connect all four PTFE tubes between the ACE Pro gates and the U1.
    *   Measure the approximate length of the PTFE line.
    *   Subtract approximately 5cm from this measurement.
    *   Open `ace.cfg` and find the `feed_length:` variable.
    *   Enter your calculated value (e.g., if the line is 80cm, set `feed_length: 750`).
    *   If the tubes differ in length, override the value for single gates with `feed_length_gate0` to `feed_length_gate3`. The `/ace` page counts from 1, so its "Gate 1" is `feed_length_gate0`.
    *   *Goal:* The filament should stop approximately 5cm away from the toolhead after being fed from the ACE Pro gate.
7.  **Restart:** Restart your printer to apply the changes.

> [!NOTE]
> The [`v1.6.0-paxx12-22`](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware/releases/tag/v1.6.0-paxx12-22) release notes warn that SSH-installed extensions like this one live outside the managed overlay and may not be removed by recovery. Keep a `full-recover.txt` file on a FAT32 USB stick as a recovery path (see the firmware project's docs), or use the baked-in build below to at least rule out file-copy mistakes.

### Map extruders to ACE gates

By default, every extruder uses the ACE gate with the same index. The mapping
can be changed in `ace.cfg`:

```ini
[ace]
extruder_gate_map: 0=2, 2=0
```

In this example, extruder 0 uses ACE gate 2 and extruder 2 uses ACE gate 0.
Extruders 1 and 3 are not listed and therefore use the built-in feeder. Use
`extruder_gate_map: none` to disable automatic ACE feeding for every extruder.

The mapping can also be changed from the [Status UI](#status-ui-ace) (or
with `ACE_SET_GATE_MAP MAP="0=2,2=0"`). That saves it to `ace_vars.cfg`, and
from then on it takes precedence over `extruder_gate_map` in `ace.cfg` until
it is reset with **Reset to ace.cfg** (`ACE_RESET_GATE_MAP`). Either way the
new mapping only takes effect after a Klipper restart (`FIRMWARE_RESTART`),
and it can't be changed while a print is running or paused.

### Alternative: bake SnapAce into a firmware image

Instead of copying files over SSH, [scripts/build_custom_firmware.sh](scripts/build_custom_firmware.sh)
builds a full custom firmware `.bin` with these changes included, using the
[SnapmakerU1-Extended-Firmware](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware)
project's own overlay/mod build system (Docker required):

```bash
scripts/build_custom_firmware.sh v2.1.2-paxx12-25
```

The argument is a firmware repo tag or commit and defaults to
`v2.1.2-paxx12-25`.

This clones the firmware repo (as a sibling directory by default), extracts
the matching stock firmware, 3-way merges this repo's
[klipper/](klipper/) files onto the *current* stock files (so upstream
fixes made after `original/` was captured aren't silently dropped), and
produces `firmware/U1_extended-andreasscheck.bin` in the firmware repo. Flash
it the same way as any other release build (`Settings` > `About` > `Firmware
Version` > `Local Update`).

If stock `filament_feed.py`/`extruder.py` have moved since `original/` was
last captured, the merge may hit a conflict — the script stops and points at
the file to resolve by hand; see
`overlays/mods/andreasscheck/10-snapace/README.md` in the firmware repo for
how to regenerate the overlay's patches afterwards.

### Faster iteration: push straight to a running printer

For quick edit/test cycles, skip both the firmware build and the manual SSH
copy above — [scripts/deploy_to_printer.sh](scripts/deploy_to_printer.sh)
copies everything under [klipper/](klipper/) and [ace-ui/](ace-ui/) straight
to a printer that already has SSH enabled (see the firmware project's
[SSH Access docs](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware/blob/develop/docs/ssh_access.md)),
then restarts the affected services:

```bash
scripts/deploy_to_printer.sh 192.168.1.100
```

Requires `sshpass` (`brew install hudochenkov/sshpass/sshpass`). Note it
does a full `/etc/init.d/S60klipper restart`, not `FIRMWARE_RESTART` — the
latter reuses the already-running Python process and won't pick up changed
`.py` files, since the interpreter never re-imports them from disk.

## Status UI (`/ace`)

A status and control page for the ACE Pro, served at
`http://<printer-ip>/ace/` (also linked from the firmware-config settings
menu as **ACE Status**). It's a thin client over Moonraker's existing
WebSocket API, not a new backend:
[klipper/extras/ace.py](klipper/extras/ace.py)'s `get_status()` exposes the
real serial connection state, per-gate `slots` (raw RFID/filament read) and
`gate_extruder` mapping alongside `gate_status`, plus the saved mapping
(`pending_extruder_gate`, `gate_map_source`, `gate_map_restart_required`),
and [ace-ui/](ace-ui/) is a static page that renders and acts on them.

<img src="./.github/img/ace-status.png" />

- **Connection status** — the ACE's actual USB/serial link (distinct from
  the Moonraker WebSocket link shown next to it, which stays up even if the
  ACE itself is unplugged or powered off), with a banner when disconnected.
- **Dryer controls** — start/stop the ACE's dryer with a configurable
  temperature and duration.
- **Gate mapping** — pick an ACE gate or the built-in feeder for each
  extruder. Duplicate gates are flagged and can't be saved, the badge shows
  whether the mapping comes from `ace.cfg` or was saved in the UI, and
  **Reset to ace.cfg** drops the saved one. After saving, a **Restart
  Klipper now** button applies it. All of it is locked while a print is
  running or paused. See [Map extruders to ACE gates](#map-extruders-to-ace-gates).

  <img src="./.github/img/ace-gate-map.png" />

- **Per gate**: whether a spool is loaded, which extruder (if any) it
  feeds, the filament read off its RFID tag (material, brand, color), feed
  assist status (on/off/switching), and buttons to feed/retract a
  length of your choice (2cm by default, remembered per gate in the browser)
  or enable feed assist for that gate.

Install:

- **Baked-in build:** included automatically by
  [scripts/build_custom_firmware.sh](scripts/build_custom_firmware.sh) (see
  above) — nothing extra to do.
- **Manual SSH install:** in addition to step 3 above (needed for the
  `get_status()` fields the page reads), copy `ace-ui/html/*` to
  `/usr/local/ace-ui/html/` and `ace-ui/nginx/ace.conf` to
  `/etc/nginx/fluidd.d/ace.conf` on the printer, then restart nginx
  (`/etc/init.d/S50nginx restart`) to pick up the new config. Optionally
  also copy `ace-ui/firmware-config/12_links_ace_status.yaml` to
  `/usr/local/share/firmware-config/functions/` to add the menu link.

## Tool count cleanup (baked-in build only)

Stock `fluidd.cfg` defines `[gcode_macro T4]` through `[gcode_macro T31]` —
28 stub tool-change macros that just call `SWITCH_OF_EXTENDED_EXTRUDER`.
`T0`-`T3` aren't macros there at all; Klipper registers those natively from
the 4 real `[extruder]`/`[extruderN]` sections. The U1 only has 4 physical
extruders, so Fluidd's Tools panel ends up showing 28 dead buttons
alongside the 4 real ones.

[scripts/build_custom_firmware.sh](scripts/build_custom_firmware.sh) removes
those 28 stubs automatically, via
[scripts/remove_unused_tool_macros.py](scripts/remove_unused_tool_macros.py)
(no manual SSH steps — this one's baked-in only, since it patches a stock
firmware file rather than shipping new ones).

> [!NOTE]
> This only takes effect on boot through Snapmaker's own
> `origin_printer_data` → `/oem/printer_data` config sync
> (`etc/init.d/S48setup-lava-env`), and that sync is skipped entirely if
> `/oem/printer_data/.fluidd` or `/oem/.factory` already exists on the
> printer (i.e. an already-set-up printer). Delete that marker before
> flashing to force the sync, or copy the patched `fluidd.cfg` to
> `/oem/printer_data/config/fluidd.cfg` by hand over SSH and restart Klipper.

> [!WARNING]
> If you have AFC hardware wired through lanes above index 3, skip this —
> it removes the tool slots you'd need.

## Repository Structure

```text
.
├── klipper/                 Klipper payload, mirrors the on-printer layout
│   ├── extras/
│   │   ├── ace.py               ACE Pro serial driver (new Klipper extra)
│   │   └── filament_feed.py     Stock load/unload state machine, ACE-patched
│   └── kinematics/
│       └── extruder.py          Stock extruder switching, ACE-patched
├── original/                 Pre-patch stock baselines (for 3-way merges)
│   ├── extras/filament_feed.py
│   └── kinematics/extruder.py
├── ace-ui/                   The /ace status UI
│   ├── html/                    index.html / script.js / style.css
│   ├── nginx/ace.conf           Serves /ace/ from html/
│   └── firmware-config/         Settings-menu link definition
├── scripts/
│   ├── build_custom_firmware.sh Bakes klipper/ + ace-ui/ into a firmware .bin
│   ├── deploy_to_printer.sh     Pushes klipper/ + ace-ui/ over SSH for fast iteration
│   └── remove_unused_tool_macros.py
├── tests/                    Unit tests (see Development below)
└── ace.cfg                   Klipper config template for this integration
```

## Development

Run the test suite (no real Klipper install needed — `ace.py` is tested
directly, `filament_feed.py`/`extruder.py` are import-smoke-tested against
minimal stubs for the Klipper/Snapmaker internals they depend on, since
Snapmaker's own state machines in those files aren't practical to drive
outside a real printer):

```bash
python3 -m unittest discover -s tests -v
```

CI runs this on every push and pull request (see
[.github/workflows/tests.yml](.github/workflows/tests.yml)).

For iterating against a real printer instead of guessing, see
[Faster iteration](#faster-iteration-push-straight-to-a-running-printer) above.

## Release Notes

Each release tracks a [Paxx12 Extended Firmware](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware)
tag (`vX.Y.Z-paxx12-N`) as its stock base — see
[Alternative: bake SnapAce into a firmware image](#alternative-bake-snapace-into-a-firmware-image)
for what that means for merging.

### Unreleased ([`feature/v2.1.2-paxx12-25`](https://github.com/andreasscheck/SnapAce/tree/feature/v2.1.2-paxx12-25))

- Bumped the firmware base to `v2.1.2-paxx12-25` (stock Snapmaker firmware
  2.1.2.159): re-merged the ACE customizations onto the new stock
  `filament_feed.py`, which now uses separate load and unload temperatures.
  `extruder.py` is unchanged and `ace.py` needed no changes.
- `build_custom_firmware.sh` now uses the build container's DNS server
  inside the firmware chroot instead of a hard-coded `1.1.1.1`, and
  checks out the pinned commit of cached third-party sources (OpenRFID,
  v4l2-mpp, ...) instead of reusing whatever an earlier build left behind.
- Fixed Klipper shutting down ("Unhandled exception during run") when the
  ACE lost its USB connection or timed out during a preload. An interrupted
  preload that hadn't started feeding is retried once the ACE is back. The
  feed, retract and dryer commands now report such a failure as an error
  instead of shutting Klipper down.
- Added `feed_length_gate0` to `feed_length_gate3` in `ace.cfg` to override
  `feed_length` for single ACE gates.
- The feed/retract length on the `/ace` page can now be changed per gate.

### v2.0.0 development build ([`feature/v2.0.0-paxx12-develop`](https://github.com/andreasscheck/SnapAce/tree/feature/v2.0.0-paxx12-develop))

- Bumped the firmware base to paxx12's rolling v2.0.0 `develop` build
  (`1c075c4`, stock Snapmaker firmware 2.0.0.205). Stock
  `filament_feed.py`/`extruder.py` are unchanged from 1.6.0, so `original/`
  and the ACE customizations needed no merge; the new paxx12
  `39-feature-filament-feeders` patch to `filament_feed.py` applies cleanly
  alongside SnapAce's.
- `build_custom_firmware.sh` now force-fetches tags (paxx12 moves its
  `rolling` tag on every build) and builds the rootfs in a Docker volume,
  since Docker Desktop's macOS file sharing no longer preserves file
  ownership.
- Added the [gate mapping](#map-extruders-to-ace-gates) editor to the
  `/ace` UI (`ACE_SET_GATE_MAP` / `ACE_RESET_GATE_MAP`, saved in
  `ace_vars.cfg`).
- Feed assist is no longer started at print start for an extruder that is
  still parked; the print's first tool change enables the right gate.

### [v1.6.0-paxx12-22](https://github.com/andreasscheck/SnapAce/tree/feature/v1.6.0-paxx12-22) (current `main`)

- Bumped the firmware base to `v1.6.0-paxx12-22`: re-merged the ACE
  customizations onto the new stock `filament_feed.py`/`extruder.py` via
  3-way merge; `ace.py` needed no changes.
- Fixed feed assist staying enabled after a standalone (non-print) filament
  load — the mid-print top-off sync added in v1.5.2 now only fires while a
  print is actually running, otherwise it disables as before.
- Fixed `FLOW_RESET_K` crashing Klipper on every boot (missing
  `nozzle_volume_type` on the swapped-in `extruder.py`).
- Fixed the filament type/color configured for ACE-fed extruders being
  reset to NONE/white after an unload, a runout or a restart.
- Fixed feed assist silently staying off after an ACE-fed load, and ACE-fed
  loads failing when one 100mm feed fell short of the toolhead sensor (it
  now keeps feeding up to 400mm extra).
- Feed assist now only runs while printing: it no longer turns back on in
  standby after a print, on Klipper start or on a manual tool change, and a
  tool change that keeps the same gate no longer cycles it off and on.

### [v1.5.2-paxx12-21](https://github.com/andreasscheck/SnapAce/tree/feature/v1.5.2-paxx12-21)

- Restructured the repo into `klipper/`, `original/`, `ace-ui/` (mirroring
  the on-printer layout), added a unit test suite with CI, and rewrote this
  README.
- Added the [`/ace` status/control web UI](#status-ui-ace): connection
  status, dryer controls, and per-gate feed/retract jog + feed-assist
  toggle buttons.
- Fixed feed assist getting silently disabled for the rest of a print by
  the `PRINT_AUTO_FEEDING` top-off check, and fixed a `TypeError` crash
  from the `idle_timeout:printing` hook; feed assist now also activates
  correctly for prints that start without an extruder switch.
- Added [scripts/deploy_to_printer.sh](scripts/deploy_to_printer.sh) for
  pushing changes to a running printer over SSH, and hardened
  `build_custom_firmware.sh` against a stale-build-cache bug that could
  silently produce an incomplete firmware image.
- Added factory-mode support and debounce logic for filament detection, to
  reduce false-positive runout/insert events.
- Automated cleanup of the 28 dead `T4`-`T31` tool-change stub macros (see
  [Tool count cleanup](#tool-count-cleanup-baked-in-build-only)).

### v1.4.1-paxx12-20

- Added ACE support for feeding tool heads via the ACE Pro alongside the
  printer's internal filament feeder.
- Added filament-availability checks during preload and unload.
- Disabled feed assist after a successful filament load (later refined to
  account for mid-print top-offs, see v1.5.2 and Unreleased above).

### v1.3.0-paxx12-16

- First release tracking the Paxx12 Extended Firmware's own version/tag
  scheme.

### Pre-versioning

- Initial ACE Pro integration, including RFID tag reading (material,
  brand, color).