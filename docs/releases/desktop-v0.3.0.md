Arcane Lantern Patch Kit 0.3.0, the first public release, in two editions:

- **Arcane Lantern Patch Kit**: the full app.
- **Arcane Lantern Setup**: only the start-up loader's three steps (your camera, a try in the camera's RAM, then install), with Status, Remove and Report always on screen.

Both are for Windows, macOS and Linux. Nothing is sent by the app: reports are made on your computer, and you send them yourself as a GitHub issue.

## What it does

- Finds your Sony camera over USB and reads its model and firmware. On Windows it sets up the camera's driver when one is needed.
- Puts the **start-up loader** (ArcaneLantern Boot 1.9) on a camera. You make your own card key, the app writes a card signed with it, and you try the loader in the camera's RAM first: nothing is written to the camera's storage, and a battery pull undoes it. **Install** opens for your camera only after your own try worked, you marked it working, and you gave the link of the report you sent. Remove takes it off again.
- Carries the catalogue of features, signed with Arcane Lantern's release key: 9 features over 16 bodies, each read and checked against that body's own firmware files.

## New in 1.9

- **Install can open on every body that has the start-up loader**, not only the A7 IV. The loader needs two facts that only the camera can give: the process id of the camera's own application and the card driver's device nodes. Your RAM-only try now reads the process id on the camera, and the install writes both facts there. The installed loader reads them at each start. If they are missing or damaged it removes itself, and if they name a process that is not the camera's application it does nothing at that start.
- **If a camera does not answer at the start of a USB session**, the app now resets the USB link once before asking you to unplug and replug the camera: the mass-storage reset, then a port reset where the driver can make one (on Windows, with the libusb-win32 driver). Nothing later in a session is ever tried again.
- **A report of a RAM-only try counts for the loader on that camera.** It shows the loader put the card's items in place and the camera stayed up. It does not say what each item does on screen: a feature's status moves only through a report about that feature.
- **Coming from a 0.2.0 test build** with loader 1.8 installed: Remove, then do a new RAM-only try with 0.3.0, then Install. A try made with 0.2.0 does not carry the process id, so it does not open Install.

## What has run on a camera

- **The start-up loader 1.9** has run on an **A7 IV (firmware 6.02)**, from the app: it removed 1.8 and ran a RAM-only try and its report, then installed 1.9. At the next start, the installed loader put the card in place: 10 of its 11 items applied, and the PAL Open Gate menu was skipped on this NTSC camera.
- **On the other 15 bodies** (A7S III, A7C II, A7CR, A7R V, A1, A1 II, A9 III, A6700, FX3, FX3A, FX2, FX30, FX6, ZV-E1, ZV-E10 II), loader 1.9 has passed the whole emulation on that body's own firmware files, the RAM-only try and the installed loader both. **It has not run on any of these cameras yet.** If you try it on one, you are the first. Your try and your report are how a body moves from emulated to working.
- **On the A7 IV, all nine features work from the card** with loader 1.9: Big 6 Home Screen on a movie custom key, the De-Squeeze menu, HEVC at 25p, the Log and gamut rows (Log R, Log A4, Wide Gamut R, Wide Gamut A4), spatial noise reduction off, the raw buffer for open gate, the Open Gate menu (NTSC), rear screen 3:2 and the preview cycle.
- **Big 6 Home Screen on a movie custom key** also works on the A7S III, A7C II, A7CR and A7R V, through their USB kits.
- **On the other bodies, everything else is `test` or `emulated`** from the start-up loader's card:
  - the Open Gate menu (12 more bodies);
  - the Log and gamut rows (10 more);
  - the preview cycle (5 more);
  - the De-Squeeze menu (4 more);
  - HEVC at 25p (2 more).

  Some already have a result through their body's USB kit, which is not a result from the card:
  - the De-Squeeze menu works on the A7C II and the ZV-E1;
  - HEVC at 25p works on the FX2;
  - the preview cycle failed on the A7C II.

  The Support screen shows each body's status and what it rests on.

## Before you start

- **Uninstall the start-up loader before a firmware update, a settings reset or a service command.**
- The A7 III and the A7C have no start-up loader in this release. Their USB kits stay as they are.
- Applying RAM patches from the full app, and the Card bundle and Keys screens, are still demo screens: they say so, and they change nothing on a camera.
- This is free software under GPL-3.0-only, **with no warranty**. You use it on your own camera at your own risk.

## The installers are not code-signed

Windows SmartScreen says the publisher is unknown. macOS asks you to allow the app in System Settings, Privacy & Security. Check each download against the `SHA256SUMS` file of its system on this release:

- Windows: `Get-FileHash <file> -Algorithm SHA256`
- macOS: `shasum -a 256 <file>`
- Linux: `sha256sum <file>`

## Support the project

The Patch Kit is free and stays free. If it helps you, you can support Arcane Lantern's work on [Ko-fi](https://ko-fi.com/arcanelantern).

## Credit

- **Sony-PMCA-RE** by ma1co (MIT): the camera's USB service protocol and login.
- **zayday2255**: first showed on an FX2 that a library named in `/etc/ld.so.preload` starts with the camera and survives a battery pull, with the SD card as the switch. The start-up loader builds on that research.
- **Maximapple**: the ZV-E1's De-Squeeze menu.
- **yanispap**: the FX2's HEVC at 25p.
- **libwdi** by Pete Batard (the Windows driver install follows it), and **TweetNaCl** (the loader's signature check follows it).

Every contributor and every licence is in [NOTICE](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.0/NOTICE) and `THIRD_PARTY_LICENSES.txt`, which is installed with the app.
