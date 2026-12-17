# alpk-engine

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).

The Patch Kit's engine: it talks to a camera in its USB service mode the way the Arcane Lantern kits do, so the app
can apply RAM patches without Python. The service protocol follows
[Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) by ma1co (MIT licence), as the kits use it, with the kits' own
answer reader and guard.

**Status 0.6.0: the protocol, the USB layer, the kits' step, several steps in one session, a developer runner, and read-only queries for the camera's model and firmware. Two things have run on a camera, an Alpha 7 IV on firmware 6.02: those queries (both modes, 11 December 2026), and whole service sessions with the step (`alpk-dev run`, on Windows through Zadig's libusb-win32 driver): the template helper on 13 December 2026, and the start-up loader's own status library on 14 December 2026, which read the installed loader's report back whole. Later on 14 December 2026 a plan of two read-only libraries ran in one session (`alpk-dev plan`: the loader's status library, then its probe), and both results came back whole. From the app, the engine has since run all of the start-up loader's jobs on that camera (14 and 16 December 2026): the RAM-only try (three libraries in one session) and the fetch of its report, the install and the remove. The WinUSB route, macOS, Linux and the driver install have not run on a camera, and no kit's RAM patch has been applied through the engine.** Every part works over the
`Transport` trait; `sim::SimCamera` stands in for a camera.

| Module | What it does |
|---|---|
| `wire` | The 12-byte packet header and the packet. |
| `answer` | Reads one answer as the kits' reader does: whole USB packets, never past the part it is owed. |
| `guard` | The allow-list. Five commands in one group, four paths, the pinned library once and only onto its path, one mount. Everything else is refused before a byte is written. |
| `service` | A service session: select, read, write the library, delete, mount and unmount, each through the guard. |
| `auth` | The login that opens service mode. No keys are built in: a `KeySource` supplies them. |
| `keys` | The login keys, read at run time from Sony-PMCA-RE's `constants.py`. |
| `step` | One helper library run the kits' way: the known-answer read, the checks, the write and load, the delete, the result. |
| `plan` | Several steps in one session, the kits' one-session way: the session's one guard is pointed at each step's library in turn, each result is read and removed before the next, and nothing is sent after a step that is not done. Also the fetch: a session that writes no library and reads the report a worker left on the camera, deleting it only when it is the final one. The start-up loader's install (put part 1, put part 2, install) and its RAM-only try (put part 1, put part 2, the starter, then a fetch) are these. |
| `sha1sony` | SHA-1 as the camera's login computes it (only the length's low five bits go into the padding). |
| `sim` | A simulated camera: checks the login with made-up keys, answers the five commands, keeps files. |
| `usb` | Real USB (feature `usb`, on by default): finds the camera, opens it, and switches it from Mass Storage to service mode as the kits do (TEST UNIT READY, INQUIRY, "Sony DSC" or "Camcorder" only, then the start request). |
| `usb::native` | Through nusb: WinUSB on Windows, IOKit on macOS, usbfs on Linux. |
| `usb::libusb0` | Windows: a camera that Zadig gave the libusb-win32 driver, through Zadig's own `libusb0.dll`, so a PC set up for the kits needs nothing new. |
| `usb::msc::identify_or_reset` | The first exchange of a session in Mass Storage (TEST UNIT READY, INQUIRY), made once more after each of two USB link resets when it fails at the USB level: mass storage's reset recovery, then a port reset (libusb-win32 only). Neither is a command to the camera's software; nothing after the first exchange is ever tried again; a camera that still does not answer stops the session with "unplug the USB cable and plug it in again". |
| `usb::winsetup` | Windows: the driver install that replaces Zadig, and its undo (see below). |
| `usb::identify` | Asks the one connected camera its model, read-only, and never reads its serial number: `usb::modelinfo` in Mass Storage (Sony's command 0x7A, GetModelInfo only, as Sony-PMCA-RE's `getCameraInfo`: the model, not the firmware, which PMCA-RE reads with the firmware updater's commands and this engine never sends), `usb::ptp` in PC Remote mode (PTP GetDeviceInfo, no session: model and firmware), and on Windows `usb::wpd` (the same device info from Windows' own camera driver). |

## Windows drivers

The camera needs a USB driver on Windows twice: in Mass Storage mode (the switch request) and in service mode. The
engine takes whichever is there:

- **libusb-win32 from Zadig:** used as it is, through Zadig's `libusb0.dll`. Nothing is installed.
- **WinUSB:** Windows' own driver, bound to the camera's ids by `usb::winsetup::install`.
- **Windows' own storage driver, or none:** the device is reported as needing the install, and nothing is sent to it.

`usb::winsetup::install` (administrator rights) follows libwdi, the library inside Zadig: it writes a WinUSB INF for
exactly the connected camera's ids, makes a catalog holding the INF's hash, makes a new key and a self-signed
code-signing certificate on this PC, signs the catalog, **deletes the private key at once**, adds the certificate to
the machine's Root and TrustedPublisher stores, and installs the package with `pnputil`. No other PC shares the key,
and it can sign nothing else. `usb::winsetup::restore` removes the package and the certificate, and Windows puts its
own drivers back on the next connect. Making and signing the catalog needs no rights and is checked by
`cargo run --example probe -- --sign-test` (a throwaway key in the user's own store, deleted at once; nothing is
trusted or installed). `cargo run --example probe` alone lists the Sony devices and how each would be reached.

Both the app and `alpk-dev` make the change the same way: they start a copy of themselves with administrator rights
(Windows asks), passing a `winsetup::DriverStep` (install for one Mass Storage id, replace, or restore). The copy accepts only a
Sony Mass Storage id and a report file named `alpk-driver-*.txt`, which it creates new (never over a file), makes the
change with `winsetup::run_step`, and leaves its report there; the part of any device instance id that can hold the
serial number is removed from it. A declined permission prompt changes nothing.

**Replace** (developer use: `alpk-dev driver replace`, and developer mode in the app) is for a camera that already
has Zadig's libusb-win32 driver. A plain `pnputil /install` need not take a device from another driver matched by its
hardware id, so after adding the package the engine forces it onto the connected Mass Storage id with
`UpdateDriverForPlugAndPlayDevicesW` and `INSTALLFLAG_FORCE`, as libwdi does (`winsetup::force_onto_device`). Zadig's
package stays in the driver store; restore removes ours, and Windows then gives the camera back to the best driver
left, which is Zadig's while it is there. Kits that use Zadig's driver can't reach the camera in between.

`cargo run --example driver -- install-test` runs the whole install (Windows asks for administrator rights) for a test id
that no device has, so no camera's driver changes; `-- restore` undoes it and `-- status` shows what is there. On
2026-12-09 that cycle ran on a Windows 11 PC: Windows accepted the signed package, the certificate sat in Root and
TrustedPublisher with no private key, and the undo left nothing behind.

## Tests

```
cargo test
```

`tests/reference.rs` checks the engine against `tests/vectors/kit_2_4.json`, which was made by running the A7 IV kit
2.4's own Python code (its `ct1_common.py`, `ct6_level1_run.py`, `one_session.py` and vendored Sony-PMCA-RE) with
`tests/vectors/make_vectors.py`. It covers the header bytes, every allowed and refused packet of the kit's guard, the
answer reader's every read size and error, the guard's refusals in whole sessions with the exact bytes written, the
same for a session whose guard is pointed at several libraries in turn, and the login's packets with made-up keys.
`tests/sim_session.rs` and `tests/step.rs` run whole sessions and steps on the simulated camera; `tests/plan.rs` runs
plans of three libraries and fetches there, with every way they must stop.

To make the vectors again from a kit checkout:

```
python -I -B tests/vectors/make_vectors.py <path to a7iv-open-gate-test> tests/vectors/kit_2_4.json
```

## Run your own helper library: alpk-dev

`alpk-dev` runs a helper library of your own on a camera the way the kits run theirs, through the same guard: the
library is pinned by the SHA-256 you give, written once onto its own path, and always deleted again. Nothing else can
be sent.

```
cargo build --release --bin alpk-dev           # target/release/alpk-dev
alpk-dev probe                                 # the connected cameras, and how each would be reached
alpk-dev identify                              # ask the camera its model (and in PC Remote mode its firmware); read-only
alpk-dev check libJit.so --sha256 <hex>        # offline: the whole step on the simulated camera, every packet listed
alpk-dev run libJit.so --sha256 <hex> --pmca-constants <kit>/windows/tools/third_party/sony-pmca-re/pmca/usb/constants.py \
    --expect-deviceinfo DeviceInfo.xml         # on the camera: you type RUN first; the result and a report are saved
alpk-dev plan plan.json --pmca-constants <...>  # several libraries in ONE session; --sim runs it on the simulated camera
alpk-dev fetch libJit.so --sha256 <hex> --pmca-constants <...> --final-line-starting "<text>"
                                               # read a report a worker left; writes no library
alpk-dev driver status|install|restore         # Windows: the camera's USB driver (see Windows drivers)
```

A plan file lists the steps in order, each with its library, its SHA-256 and what makes its result count as done (the
whole syntax is in `alpk-dev`'s help). Nothing is sent after a step that is not done, unless that step is marked
`may_refuse`. Each step's result is saved as `<name>_readcheck_result.txt` beside `report.txt`.

- **The step, in the kits' order.**
  1. A known-answer read of DeviceInfo.xml. With `--expect-deviceinfo`, any other answer stops the run. The file is
     byte for byte the same on every body and firmware read so far (the A7 IV on 1.05 and 6.02, A7C II, A7CR, A7R V,
     A7S III, FX3, FX6, A1, ZV-E1), so it shows the service mode answers as the kits expect; it does not tell bodies or
     firmware apart. The start-up loader's libraries check `/version.txt` themselves before they write to flash or
     apply anything. In code the answer is a `step::Known`: any, exact bytes, or a SHA-256 (as the catalogue records it).
  2. Checks: no leftover library, no earlier result, and not busy. Each is deleted only if you name its SHA-256.
  3. The write: the camera loads the library and runs its constructor once.
  4. The library is deleted again.
  5. The result is read, saved, and cleared from the camera unless `--keep-result`.
- **The login keys** are read at run time from Sony-PMCA-RE's `constants.py`, which every kit carries. None are in
  this crate.
- **Your library:** the camera loads `/tmp/jiritsu/libJit.so` with `dlopen` right after writing it, so its
  constructor runs once inside the camera's service process. It writes its report to
  `/tmp_wbshd/readcheck_result.txt` and ends it with `== done, bytes written before this line: N`, where N is the byte
  offset of N itself.
  - [`examples/helper/devhelper.c`](examples/helper/devhelper.c) is a template that reads `/proc/version` and changes
    nothing.
  - [`examples/helper/build.sh`](examples/helper/build.sh) builds it with Zig, freestanding, with the kits' flags.
  - The kits' own helper source, `readcheck.c`, shows guarded memory writes with read-back and undo. It is in most kit repositories
    (for example the A7C II kit's `windows/tools/camera_tests/CT6_memory_read_check/helper/readcheck.c`).
- **Status:** `check` runs the template end to end on the simulated camera, and the template builds to a 3.6 KB
  AArch64 library with a constructor. `run` has run twice on a camera (an Alpha 7 IV on 6.02, Windows, Zadig's driver). On 13 December 2026, the
  template: the switch to service mode, the login, the known-answer read, the checks, the write and load, the delete,
  the result and the stop request went as on the simulated camera, and the template's report (the camera's
  `/proc/version`) came back whole. On 14 December 2026, the start-up loader's status library (9,368 bytes, read-only,
  the card key in its key field): its 7,010-byte report came back whole, with the installed loader's own report in it.
  Later that day `plan` ran with two steps: the same status library, then the loader's read-only probe (9,376 bytes).
  In one session (one switch to service mode, one login) both libraries were written, loaded, deleted and confirmed
  gone, and both results came back complete (9,857 and 13,823 bytes). Both were cleared from the camera, and both
  steps were judged done. The service partition was already mounted, so the session sent no mount and no unmount, as
  in the run before it.
  `driver install` has **not** run on a camera yet.

## Next

- The same run through WinUSB (after `driver install`), and on macOS and Linux.
- A fetch on a camera: the start-up loader's RAM-only try through the engine (put part 1, put part 2, the starter, then
  the fetch of the gate's report).
- The app's run window driven by the engine, with the simulated camera as the demo.
