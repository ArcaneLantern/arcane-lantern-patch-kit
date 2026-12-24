# Guide: the start-up loader, step by step

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

The start-up loader is the part of the Patch Kit that reaches a camera today. It puts changes from a card you made into the camera's memory: first once, as a try that taking the battery out undoes, and then, if you choose, at every start. This page walks through it and answers the questions people ask first.

This program comes with ABSOLUTELY NO WARRANTY. Patching a camera is at your own risk.

## What you need

- **A camera on the list, on the exact firmware.** Alpha 7 IV 6.02, A7C II 2.01, A7CR 2.01, A7R V 4.00, A7S III 5.01, A1 4.00, A1 II 4.00, A9 III 4.00, A6700 2.00, ZV-E1 2.02, ZV-E10 II 1.02, FX2 1.01, FX3 7.02, FX3A 2.02, FX30 6.01, FX6 6.02. The firmware is on the camera at MENU › Setup › Setup Option › Version. On another version every step is refused and nothing is written.
- **A Windows computer.** The camera's steps have run on Windows 10 and 11 only. On macOS the app cannot take the camera's USB interface yet (macOS's own disk driver holds it); that is being worked on. Linux builds, and has not been tried on a camera.
- A memory card the camera accepts, a USB cable, and a charged battery.

## Get the app

Installers for Windows, macOS and Linux are on the [releases page](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/releases) from 0.3.1 on. They are not code-signed yet, so Windows and macOS warn about an unknown publisher; each release lists its files' SHA-256 ([RELEASING.md](RELEASING.md)).

There are two editions of the same program:

- **Arcane Lantern Setup** holds the loader's three steps and nothing else. Start with this one.
- **Arcane Lantern Patch Kit** holds every screen. Its *Set up the loader* screen is the same three steps. Most of its other screens are still previews on demo data, and each says so.

To build it yourself, see the README's [Build and run](../README.md#build-and-run). `npm run tauri dev` is the app. `npm run dev` is only its interface in a browser: it has no USB, and every run in it is a demo.

## The three steps

### 1. Your camera

Pick your camera and its firmware, or let the app find it. On Windows the camera needs a USB driver the app can use: the app offers to set it up (Windows asks for permission too) and can put Windows' own drivers back.

### 2. Try it in RAM

1. **Make my card key.** The app makes a key of your own, once, and keeps it on this computer. It signs your cards with it, and the camera will apply only cards signed with it.
2. **Choose what goes on the card.** What works on your camera is ticked. The rest has run in the emulation or is being tested; a try is the safe place to see it.
3. **Write the try card.** Pick the card's top folder (in a card reader). The app writes one file there, `ALANTERN.BIN`.
4. **On the camera:** put the card in; take the battery out for 10 seconds and put it back; switch on in stills (photo) mode; connect it by USB in Mass Storage mode.
5. **Try in RAM.** The loader goes to the camera's RAM disk, starts once and applies the try card once. Nothing goes to the camera's own storage.
6. **Wait a minute, then Read the try's report.** The camera checks for 60 seconds that it stays up, and only then is its report whole. The app counts down.

When it says **The try worked**, it also says what to do with each thing it put in place. A try shows that the loader put the card in place and the camera stayed up; what each change does on your camera is yours to see. **Taking the battery out for 10 seconds undoes all of it.** There is one try per battery session.

Then tell us: **It works: report it** opens a filled-in form on GitHub in your own browser, where you sign in and send it. The app sends nothing itself. If something went wrong, **Something's wrong** opens the same window for a problem, and what went wrong is yours to write.

### 3. Install (your choice)

Install opens for a camera when its own try worked, you marked it working and you pasted the link of the report you sent. First write **the card for every start**, then press **Install**.

The install writes the loader's few files to the camera's own storage, with one line that makes the camera load it at start. From then on, at each start with your card in it, the camera applies the card.

How far this has run: the installed loader runs on one Alpha 7 IV since 17 December 2026 and, by their testers' reports, on an FX30, an FX3 and a ZV-E1. On the other bodies it has passed the whole emulation on that body's own files, and no start of an installed loader has been confirmed from a camera. If you install on one of those you are among the first, and your report is what moves it on.

## What an installed loader does, and how it goes away

- It applies **only a card signed with your key**. A card with no `ALANTERN.BIN`, or with one it cannot verify, means nothing is applied at that start and the camera runs as Sony made it. The loader stays.
- **Remove** in the app takes it out again.
- **It removes itself with no computer** when the camera cold-starts twice in a row with no card in it: battery out, card out, battery in, switch on; twice.
- **It removes itself if the camera fails to stay up** for a minute after the loader acted, twice in a row, and it applies nothing at that start.
- **Any doubt about its own counters ends in removal.** A wrong count costs you a reinstall, never a camera.
- **Use Remove before a firmware update, a settings reset or sending the camera for service.**

The rules it is built to are in [loader/RULES.md](../loader/RULES.md); how it works is in [loader/README.md](../loader/README.md).

## Questions

**Is it permanent?** A try in RAM is not: taking the battery out undoes it. An installed loader stays until you remove it or it removes itself, as above.

**My camera is not on the list.** Then the app has nothing for it. The Alpha 7 III and the A7C are on an older platform the loader does not run on yet; they keep their own kits until it does.

**Does it run on macOS or Linux?** Not on macOS yet: the app stops when it tries to take the camera's USB interface. Linux has not been tried on a camera.

**The app only does demo runs.** Either you are in the browser preview (`npm run dev`), where every run is a demo, or you are on one of the full app's preview screens (Start, RAM patches), which say "Simulated" at the top. The loader's three steps are the part that reaches the camera.

**It says a module was left out.** A card carries some things twice, once for NTSC and once for PAL (the Open Gate menu is one), and the camera takes the one for its own setting. The other is left out on purpose. Older versions worded this as "applied 9 of 10".

**Install says `/etc/ld.so.preload` exists already.** Something else already starts with your camera: an earlier copy of this loader, or another project's program. The install writes nothing while that file is there, because it never replaces a line it did not write. If it is this loader, press **Remove** first. If it is another project's, take that out with its own tool, then install. A ZV-E1's owner had to do that first (issue 30).

**Open Gate: the picture stays 16:9, or the clip does not open.** Choose the size in stills (photo) mode, then switch to movie. If you chose it while already in movie mode, switch to stills and back before recording. Check the clip on a computer first; playing it in the camera is the next question.

**Can I play open-gate clips in the camera?** It depends on the body and the size. The Open Gate menu now carries the kits' playback steps, and they are in place only while the size is chosen:

- **5.7K clips (FX2, A7 IV, A7C II):** keep the item on 5.7K and the dial on stills, then press play. Record 5.7K in 10-bit. An 8-bit (4:2:0) 5.7K clip on the card can freeze playback until the battery is taken out. Never use Recover Image DB on a card with 5.7K clips.
- **4K 3:2 clips (FX30, A7C II, A7CR, A6700, ZV-E1, A7S III):** keep the item on 4K 3:2. The A7 IV and FX2 play them without help.
- **FX3 and FX3A: do not play them in the camera.** After "Unable to display", a second try froze testers' cameras until the battery was out.

One FX2, one FX30 and one ZV-E1 have played such clips with these steps, applied over USB. From the menu it has not run on a camera yet, and on the other bodies it is emulated only. If a clip says "Unable to display", do not try it again: check it on a computer, and tell us.

**Open Gate: I changed File Format and the item reads Off, or a clip is missing.** Do not change File Format or the frame rate while a size is chosen: set the item to Off first, change, then choose the size again. A format change makes the camera load its own sensor tables again, while the recording side keeps the 3:2 size until the item is looked at again. A recording made in between may leave no file: a tester's A7R V lost clips this way, as far as we can tell (issue 16). If the camera will not switch off afterwards, take the battery out.

**After using 5.7K, S&Q in HD at 240 fps restarts my camera.** Seen on a tester's FX30 after its USB kit's 5.7K. That kit's step, and our Open Gate item up to 0.3.1 on the A7 IV, A7C II and FX2, set a value the camera saves when you switch it off, so taking the battery out does not clear it. The newer Open Gate item no longer sets it, and it clears one that was left: choose any size, set the item back to Off, then switch the camera off with the power switch and wait a few seconds. The item does this on the FX30, A6700 and ZV-E10 II too, after their USB kits' 5.7K. Putting the value back and switching off with the power switch cured the tester's FX30 over USB; from the menu it is emulated only so far.

**FX6: there is no Open Gate item under Rec Format.** The item is offered when the camera starts with Rec Format's Frequency on 23.98, the one rate the state is made for: set 23.98 and start the camera again. In 0.3.0 and 0.3.1 it was never offered, because the module looked at the wrong setting (issue 18).

**FX3: the camera restarts when I enter Movie with Open Gate chosen.** Known, on a tester's FX3 on PAL (issue 22); the cause is not found yet. Leave the Open Gate item Off on an FX3 for now. Separately, keep SteadyShot on Off or Standard with Open Gate on the FX3, FX3A, FX30 and A7S III: the state is not made for Active (the FX30's kit says so). That is not the cause of the restart: the tester's camera was on Standard. The restart puts the camera back to stock; two in a row inside a minute make an installed loader remove itself, which is what it is for.

**Open gate from the menu shows hot or dead pixels.** The camera's own pixel correction is set up for the 16:9 picture, and in open gate it misses. The kits' step for it (`ddxbase`) is now part of the menu's open gate on the A7 IV, A7C II, A7R V, A7S III, A6700, FX2, FX30, ZV-E1 and ZV-E10 II. It has worked over USB on FX30s and a ZV-E1, and seems to on one A7S III; from the menu it has not run on a camera yet. The FX3, FX3A, FX6 and A7CR do not have it: their open-gate footage can still show such pixels.

**Can I turn the movie noise reduction off, and on again?** Yes, with the Noise Reduction menu on the card (13 bodies: every one with an Open Gate menu). Its items are at the end of Movie Settings, on the FX6 at the end of Noise Suppression. The first switches everything; the others switch one part each. Nothing is saved: the power switch keeps your choice, a battery pull brings everything back to On. It has not run on a camera yet.

**Noise reduction stays off after a USB kit's step, even with the battery out.** The kits' temporal, spatial and color steps set values the camera saves when you switch it off. Put them back with the kit's own put-back step, or choose On in the Noise Reduction menu. Then switch the camera off with the power switch, so that it saves the value it came with.

**The app refused my FX6 as an ILME-FX6V.** Version 0.3.0 did. The FX6's firmware serves three product names (ILME-FX6, ILME-FX6V, ILME-FX6T) and a camera gives the one it was sold as; from 0.3.1 the app takes each of them for the FX6.

**Does the app update itself?** No. New versions are on the releases page.

**Does my report count?** A report of a try in RAM counts for the loader on your camera. A feature on your camera gets its own result from a report of the feature itself, from an installed loader's card or from the camera's USB kit. The README's [Reporting](../README.md#reporting) says how reports are read.

**Something is wrong with the camera after a try.** Take the battery out for 10 seconds. A try lives in the camera's memory only. (One exception, in versions up to 0.3.1 and only if you chose 5.7K or 6.9K: see the question about S&Q at 240 fps above.)
