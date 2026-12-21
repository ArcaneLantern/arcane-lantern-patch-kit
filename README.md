# Arcane Lantern Patch Kit

One app for every camera the Arcane Lantern kits support, on Windows, macOS and Linux.

**Simple first, depth on demand.** A first-time user stays on one screen: plug in, pick what you want, tick the checklist, Apply. Everything else is one click away.

- **Start**: the guided path. It asks which camera you have, shows the checklist in that camera's own menu words, and says whether each preset is proven on it or still being tested. After applying it tells you how to check it worked, and "Same as last time" makes the next power-on one click. "Something not working?" covers the common problems.
- **RAM patches**: temporary changes, gone at the next power-off (open gate, video system, recording formats, noise reduction, display and menu steps).
- **Card bundle**: build an `ALANTERN.BIN` for the start-up loader, sign it with your own key, or open someone else's bundle with their public key, check it the way the camera would, and remake it as your own.
- **Extensions**: add changes the kit doesn't ship (a look from a `.cube`, a display colour, a menu value), from anyone, and build them into your card. Anyone can make one or port one; see [docs/extensions](docs/extensions/README.md).
- **Keys**: create and back up your own signing keys, keep a list of trusted public keys.
- **Set up the loader**: the start-up loader in three steps: your camera, a try in the camera's RAM that a battery pull undoes, then the install. Install opens for a camera once its own try worked, you marked it working and you sent its report. The same screen is the whole of **Arcane Lantern Setup**, a small edition of this app ([below](#the-setup-edition)).
- **SD loader**: the loader's tools for maintainers: status, the probe, and in developer mode a try, install and remove with a typed card key.
- **Pico**: flash a Raspberry Pi Pico 2 as a stand-alone hardware patcher, with wiring and battery-power guides.
- **Support matrix, Updates, Sessions**: which feature works on which camera and firmware, catalogue updates from this repository, and a full log of every run.
- **Reports**: after a run, say whether it worked; or report a problem or an idea from Sessions, Support or the command palette ([Reporting](#reporting)).

Patches, camera data and menus come from the data catalogue in this repository ([catalogue/](catalogue/README.md)): the app ships it as one file, and a catalogue update will bring new patches without a new app.

> **Status: interface, plus finding and asking the camera, its Windows driver, reports, the run journal, the catalogue and the start-up loader's jobs (0.3.0).** In the desktop app, Find my camera and Detect camera really look: they read the computer's USB device list (and, on Windows, its driver list) and send nothing to the camera. "Read its model and firmware" then asks the camera about itself with read-only queries: the model in Mass Storage, the model and firmware in PC Remote mode. Both have run on an Alpha 7 IV (11 December 2026). Read the firmware in PC Remote, then switch to Mass Storage to apply. On Windows, “Set up the camera driver” installs the camera's USB driver after asking (Windows asks for permission too), and “Put Windows' drivers back” undoes it. In developer mode, “Use the app's driver instead of Zadig's” takes a camera from Zadig's driver. None of these has run from the app yet. A report names the data it is about, and a run on a camera is written to a journal on this computer as it goes ([Reporting](#reporting)). The Support screen's Catalogue tab is the catalogue the app ships (signed with the release key from the first release on; until then the app shows it as unsigned). The Set up the loader screen (and the Setup edition) makes your card key, writes the card from the catalogue, and runs the RAM-only try, reading its report back and, under the install rule, the install and remove; the SD loader screen keeps the maintainers' tools. All of it has run on an Alpha 7 IV from the app: the status read, the probe, the RAM-only try, reading its report back and the install on 14 December 2026, and the Setup screen's steps together on 16 December 2026 (remove, the card key, a try card with the A7 IV's nine features, the try and its report, the card for every start, and the install through the rule, whose loader applied that card at the next start). That was loader 1.8. Loader 1.9, which the 0.3.0 release ships, takes the two facts only a camera gives, the camera application's process id and the card driver's nodes, from the camera at the install, so Install opens on every body after that camera's own RAM-only try: fifteen more bodies (A7C II, FX2, ZV-E1, A7S III, A6700, FX30, FX3, FX3A, A7R V, A7CR, A1, A1 II, A9 III, ZV-E10 II, FX6) have the RAM-only try and the install, and each build passed the whole emulation on its body's own files, the installed route included. 1.9 runs installed on one camera: on 17 December 2026 the app moved an Alpha 7 IV from 1.8 to 1.9 (remove, a RAM-only try and its report, the install, and a start whose loader applied the card). Its RAM-only try has also run on testers' cameras, by their own reports of 18 to 21 December 2026 (issues 6, 9, 10, 11 and 14): an FX3 on 7.02, two FX30s on 6.01 and two more Alpha 7 IVs, one of them on PAL. No install has been reported on any body but the Alpha 7 IV. Everything else runs on demo data: no patch is applied to a camera over USB, the Card bundle and Keys screens sign nothing, no Pico is flashed. Each action is a stub behind `apps/desktop/src/lib/api.ts`, to be replaced one by one. Every screen says what on it is simulated or not there yet, and what it waits for.

## Build and run

Prerequisites on every system: [Node.js](https://nodejs.org) 22 or newer, [Rust](https://rustup.rs) (stable), and the [Tauri 2 prerequisites](https://v2.tauri.app/start/prerequisites/) for your system:

| System | Also needs |
|---|---|
| Windows 10/11 | Visual Studio Build Tools (Desktop development with C++), WebView2 (preinstalled on Windows 11) |
| macOS 13.3+ | Xcode Command Line Tools (`xcode-select --install`) |
| Linux | `webkit2gtk-4.1`, `libayatana-appindicator3` (or `libappindicator3`), `librsvg2`, build tools; e.g. on Debian/Ubuntu: `sudo apt install libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev` |

```sh
cd apps/desktop
npm install
npm run tauri dev       # the app, with live reload
npm run dev             # the interface alone in a browser at http://localhost:1420 (demo, no native features)
npm run check           # the site map from the catalogue, type check, build-id and version check, extension tool self-test, lint, unit tests
npm run catalogue       # only the generated data: src/generated/sites.json and slots.json from the catalogue (Python 3.11+; not committed)
npm test                # the unit tests alone
npm run licences        # after changing a dependency: THIRD_PARTY_LICENSES.txt again (needs cargo; CI checks it)
npm run tauri build     # installers in apps/desktop/src-tauri/target/release/bundle
npm run setup:app       # the Setup edition, with live reload (npm run dev:setup: its interface alone in a browser)
npm run setup:bundle    # the Setup edition's installers
```

The window title always shows the version (`Arcane Lantern Patch Kit 0.3.0`, `Arcane Lantern Setup 0.3.0`). The version lives in five places (`src/build.ts`, `package.json`, `index.html`, `src-tauri/Cargo.toml`, `src-tauri/tauri.conf.json`); `npm run check` fails if they differ, or if the Setup edition's title does not end with it.

### The Setup edition

One codebase, two builds. **Arcane Lantern Setup** holds the start-up loader's three steps and nothing else: no demo screen, no sidebar. `vite --mode setup` reads `apps/desktop/.env.setup` (`VITE_EDITION=setup`, `src/lib/edition.ts`), and `src-tauri/tauri.setup.conf.json` changes the full app's Tauri settings for it: its name, its own identifier (so the two install side by side) and its window. Both editions keep the card key in the full app's data folder, so either one signs cards for the same installed loader.

## Layout

```
apps/desktop/                 Tauri 2 app (React, TypeScript, Vite, Tailwind CSS)
  src/pages/                  one file per screen
  src/components/ui/          base components (buttons, dialogs, tabs …)
  src/components/shell/       sidebar, top bar, command palette, banners
  src/components/feature/     run dialog, toggles, drop zones, check lists
  src/pico/                   Pico wiring diagram
  src/lib/bodies.ts           the list of cameras, made from the catalogue's camera.toml files
  src/stubs/                  demo data (being replaced by the catalogue, screen by screen)
  src/lib/api.ts              the boundary between interface and core
  src-tauri/                  Rust core
crates/engine/                the engine: the camera's USB service protocol and the kits' guard (see crates/engine/README.md)
crates/bundle/                the card file ALANTERN.BIN made, signed, read and checked, held to the loader's own tool (see crates/bundle/README.md)
catalogue/                    the kit's own features per camera and firmware (see catalogue/README.md)
loader/                       the start-up loader: source, build, bundle tool, tests and rules (see loader/README.md)
docs/extensions/              the extension format, making and porting extensions
extensions/                   extensions and worked examples
schemas/                      JSON schemas for extension files
tools/alext/                  the extension tool (make, check, pack, sign, build)
.github/workflows/            check.yml: every push and pull request; desktop-build.yml: installers for Windows, macOS and Linux;
                              report-check.yml: a first look at a test or problem report that came in as an issue
```

## Extensions

```sh
node tools/alext/alext.mjs new my-look --id yourname.warm-look --kind look --target ILCE-7M4@6.02 --author "Your Name"
node tools/alext/alext.mjs check my-look
node tools/alext/alext.mjs build my-look --target ILCE-7M4@6.02 --slots data=<bytes>,code=<bytes>
```

Node.js 22 or newer, nothing to install. [docs/extensions](docs/extensions/README.md) explains the format, how to make an extension, how to port one, and how to ask an AI assistant to help.

## Develop with it

The Patch Kit is also a development kit: you're free to use it to make patches that don't exist yet, for your own camera, to share, or for the catalogue. Pick the tool for what you're making:

- **Extensions** (`tools/alext`): a look, a display colour, a menu value or a byte change, with no programming; or a feature the camera doesn't have, as a code extension.
- **Catalogue features** (`catalogue/`): a recipe that finds each place in every camera's own firmware, so the feature reaches every body it fits.
- **The engine** (`crates/engine`): the camera's USB service protocol with the kits' guard and a simulated camera, for your own tools; and `alpk-dev`, which runs a helper library of your own on a camera through that guard (a template is included).

[docs/DEVELOPING.md](docs/DEVELOPING.md) explains which to use, the rules every patch follows (read every place from the exact firmware, guard before writing, memory first, test on the computer before the camera), how to test, and how to share your work. [docs/FIRMWARE.md](docs/FIRMWARE.md) says how to get a body's firmware files and find a feature's places in another body; [docs/RELEASING.md](docs/RELEASING.md) how a release is made (the installers are not code-signed yet: each release lists their SHA-256). Issues and pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) says what a pull request needs so that it can be taken.

## Reporting

A test result is how a change goes from *Test* to *Works* on a camera, so reporting is made easy. Nothing is sent by the app.

1. **Write it in the app.** After a run on a camera, the run window asks how it went. You can also report from a session on the Sessions screen, from the Support matrix, from the command palette, or from a screen that broke. Pick test result, problem or idea, and say what you saw.
2. **Read it.** The window shows the exact text: the app's version, the camera and firmware, what you chose, the steps, what the camera did with each item, and the end of the log. Serial numbers, MAC addresses, the user folder in paths and long hex runs are taken out first, and the window says what was taken out.
3. **Send it yourself.** **Open on GitHub** opens a filled-in issue form ([`.github/ISSUE_TEMPLATE`](.github/ISSUE_TEMPLATE)) in your own browser, where you sign in and submit. The app holds no GitHub login. When the log is too long for a link, the app copies the whole report to your clipboard to paste in. **Copy** and **Save as file** are there for Discord, a forum or email.

A test result carries one small block of facts (format `alreport/2`) that names the data, not only the app:

- the camera and firmware, and whether the camera itself gave them or you picked them;
- the route (USB kit, card or RAM), NTSC or PAL, where the mode dial stood, and the start-up loader that put it in place;
- for each item: its design (which version of the change), the camera file the app held, and what the camera did with it (applied, refused and why, failed, not run). That is the camera's own word, not yours.

So a report says which version of a change ran and under which conditions, and a card of nine modules gives nine answers, not one. What the app does not know it leaves empty; it never guesses.

**A run that never ended is not lost.** While a run on a camera is going, the app writes its events to a journal in its own data folder on your computer. If the camera froze, the cable came out or the app closed, the app finds that journal at its next start and offers to make a report of it. The journal stays on your computer.

The owner reads each report, and `python catalogue/tools/catalogue.py import-report` turns a reviewed one into draft run records in the catalogue, one per item, each with that item's own design. A report of the start-up loader's RAM-only try counts for the loader on that camera only: it shows the loader put the card in place and the camera stayed up, so it is kept as the loader's result for that body and makes no feature's record. Only reviewed run records reach the support matrix: no count of reports, and no report from a demo run, ever changes a status by itself. A test result that arrives as an issue gets a first automatic look ([`report-check.yml`](.github/workflows/report-check.yml)): labels for the camera, firmware, route and result, and one comment saying what was read, or what is missing while you still have the camera at hand. A problem report gets a look too: whether it came from a demo run, from a loader the app no longer offers, or from a RAM-only try whose modules the camera put in place (then it asks what else went wrong). It decides nothing.

## Android

Later, as its own app (Flutter or Tauri 2, to be decided). On Android the catalogue is bundled with the app.

## Support the project

The Patch Kit is free and stays free. If it helps you, you can support Arcane Lantern's work on
[Ko-fi](https://ko-fi.com/arcanelantern).

## Licence and credit

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern

Licensed under the GNU General Public License, version 3 only (GPL-3.0-only), with additional terms under section 7. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

It builds on the work of others, each keeping its own copyright and licence:

- **[Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) by ma1co** (MIT): the engine speaks the camera's USB service protocol and computes its login as Sony-PMCA-RE does, and the installers pack that project's `pmca/usb/constants.py` and licence unchanged ([why](apps/desktop/src-tauri/third_party/sony-pmca-re/README.md)).
- **[libwdi](https://github.com/pbatard/libwdi) by Pete Batard** (LGPL-3.0): the Windows driver install follows it.
- **TweetNaCl** (public domain): the start-up loader's signature check follows its curve arithmetic.
- **[shadcn/ui](https://ui.shadcn.com)** (MIT): some interface components follow its patterns.
- The contributors named in [NOTICE](NOTICE), and every Rust crate and npm package listed with its licence text in [THIRD_PARTY_LICENSES.txt](apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt), which the installers carry.

You're free to run it, study it, change it and share it, changed or not, including new patches, ports and tools built on it ([docs/DEVELOPING.md](docs/DEVELOPING.md)).

If you use this work, or anything taken from it (code, designs, patch data, formats, findings):

- keep the copyright line and the link above, and the LICENSE and NOTICE files;
- credit **Arcane Lantern** with a link to https://github.com/ArcaneLantern, in your source and where your program shows its legal notices;
- mark your changes, and don't present this work, or a work based on it, as your own original work or claim copyright in it;
- keep the licence: a work based on this one stays GPL-3.0-only with the NOTICE terms, so it can't be relicensed (MIT, Apache or closed source);
- don't use the name Arcane Lantern, or our contributors' names, to promote your work or in its name: "based on Arcane Lantern's work" with the link is the credit to give.

This program comes with ABSOLUTELY NO WARRANTY. Patching a camera is at your own risk.
