Arcane Lantern Patch Kit 0.2.0, the first release, in two editions:

- **Arcane Lantern Patch Kit**: the full app.
- **Arcane Lantern Setup**: only the start-up loader's three steps (your camera, a try in the camera's RAM, then install), with Status, Remove and Report always on screen.

Both are for Windows, macOS and Linux. Nothing is sent by the app: reports are made on your computer, and you send them yourself as a GitHub issue.

## What it does

- Finds your Sony camera over USB and reads its model and firmware. On Windows it sets up the camera's driver when one is needed.
- Puts the **start-up loader** (ArcaneLantern Boot 1.8) on a camera. You make your own card key, the app writes a card signed with it, and you try the loader in the camera's RAM first: nothing is written to the camera's storage, and a battery pull undoes it. **Install** opens for your camera only after your own try worked, you marked it working, and you gave the link of the report you sent. Remove takes it off again.
- Carries the catalogue of features, signed with Arcane Lantern's release key: 9 features over 16 bodies, each read and checked against that body's own firmware files.

## What has run on a camera

- **The start-up loader** has run on an **A7 IV (firmware 6.02)**: status, the RAM-only try, install and remove, all from the app. In this release the A7 IV is the only body where Install can open. On the other 15 bodies (A7S III, A7C II, A7CR, A7R V, A1, A1 II, A9 III, A6700, FX3, FX3A, FX2, FX30, FX6, ZV-E1, ZV-E10 II), the RAM-only try has passed the whole emulation on that body's own firmware files, but **it has not run on a camera yet**. Your try and your report are how a body moves from emulated to working.
- **Big 6 Home Screen on a movie custom key** works on the A7 IV, A7S III, A7C II, A7CR and A7R V.
- **Everything else is `test` or `emulated`** for the start-up loader's card: the Open Gate menu (13 bodies), Log and gamut rows (11), the preview cycle (6), the De-Squeeze menu (5), HEVC at 25p (3), and on the A7 IV spatial noise reduction off, the raw buffer for open gate and rear screen 3:2. Three of them already work on a camera through their body's USB kit: the De-Squeeze menu on the A7C II and the ZV-E1, and HEVC at 25p on the FX2. From the card they have not run yet. The Support screen shows each body's status and what it rests on.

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

Every contributor and every licence is in [NOTICE](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.2.0/NOTICE) and `THIRD_PARTY_LICENSES.txt`, which is installed with the app.
