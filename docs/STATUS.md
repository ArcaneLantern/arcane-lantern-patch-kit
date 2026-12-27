# Where the app stands

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

What is real in the app, what has run on a camera, and what is still a preview (app 0.3.2). The README has the short form; each part's own README says exactly what has run and what has not. [GUIDE.md](GUIDE.md) walks through the start-up loader's steps.

## Finding and asking the camera, and its Windows driver

In the desktop app, Find my camera and Detect camera really look: they read the computer's USB device list (and, on Windows, its driver list) and send nothing to the camera. "Read its model and firmware" then asks the camera about itself with read-only queries: the model in Mass Storage, the model and firmware in PC Remote mode. Both have run on an Alpha 7 IV (11 December 2026). Read the firmware in PC Remote, then switch to Mass Storage to apply. On Windows, “Set up the camera driver” installs the camera's USB driver after asking (Windows asks for permission too), and “Put Windows' drivers back” undoes it. In developer mode, “Use the app's driver instead of Zadig's” takes a camera from Zadig's driver. None of these has run from the app yet.

## Reports, the run journal and the catalogue

A report names the data it is about, and a run on a camera is written to a journal on this computer as it goes ([Reporting](../README.md#reporting)). The Support screen's Catalogue tab is the catalogue the app ships (signed with the release key from the first release on; until then the app shows it as unsigned).

## The start-up loader

The Set up the loader screen (and the Setup edition) makes your card key, writes the card from the catalogue, and runs the RAM-only try, reading its report back and, under the install rule, the install and remove; the SD loader screen keeps the maintainers' tools. All of it has run on an Alpha 7 IV from the app: the status read, the probe, the RAM-only try, reading its report back and the install on 14 December 2026, and the Setup screen's steps together on 16 December 2026 (remove, the card key, a try card with the A7 IV's nine features, the try and its report, the card for every start, and the install through the rule, whose loader applied that card at the next start).

That was loader 1.8. Loader 1.9, which the app carries since 0.3.0, takes the two facts only a camera gives, the camera application's process id and the card driver's nodes, from the camera at the install, so Install opens on every body after that camera's own RAM-only try: fifteen more bodies (A7C II, FX2, ZV-E1, A7S III, A6700, FX30, FX3, FX3A, A7R V, A7CR, A1, A1 II, A9 III, ZV-E10 II, FX6) have the RAM-only try and the install, and each build passed the whole emulation on its body's own files, the installed route included.

1.9 runs installed on five cameras. On 17 December 2026 the app moved an Alpha 7 IV from 1.8 to 1.9 (remove, a RAM-only try and its report, the install, and a start whose loader applied the card). The other four are testers', by their own reports:

- an FX30 on 6.01 (issue 21, 22 December): it started from the loader after a battery pull, and its Open Gate item, put in place from the card, recorded a 3840x2560 clip;
- an FX3 on 7.02 (issue 22, the same day): it started by itself at several power-on starts. On that FX3 the Open Gate item, up to 0.3.1, restarts the camera on entering Movie with a size chosen, so there it should stay Off. The next version's goes in another way. With it that FX3 recorded 4K 3:2 at 25p twice on 26 December, from the menu in a try in RAM, without a restart;
- a ZV-E1 on 2.02 (issue 30, 23 December): it started by itself after a battery pull, with the Open Gate item, the De-Squeeze menu and the Log and gamut rows from its card;
- a second FX30 on 6.01 (issue 40, 27 December), installed from a Mac with USB code of Maximapple's that is not in the app yet: from a newer card, written without a new install, its Open Gate item put 4K 3:2 back in place after the power switch, and it recorded.

A start with no card, Remove and long clips have not been reported from any of the four. An A7C II's tester says the loader is installed there too (issue 26); that start's own report has not been read.

Its RAM-only try has run on testers' cameras, by their reports of 18 to 27 December 2026 (issues 6, 9, 10, 11, 14, 16, 17, 18, 19, 20, 26, 28, 30, 32, 34, 36, 37 and 40 to 46): the FX3, the ZV-E1, five FX30s on 6.01, two of them from a Mac (one with USB code of Maximapple's that is not in the app yet, one with the tester's own program), three more Alpha 7 IVs, two of them on PAL, an A7R V on 4.00, on PAL, four A7C IIs on 2.01, an FX6 on 6.02, an A7S III on 5.01, and two A6700s on 2.00, one on PAL and one on NTSC. The one of 24 December, on an FX30, had the Noise Reduction menu, the Open Gate item with playback and the battery percentage on its card, and the tester says all three work; all three have changed since. The tries of 26 December had the first test build of 0.3.2 and found three faults of ours: the Open Gate item did not notice a change of mode (issue 22), a new Log curve was lost after a sleep and came late or not at all on an A7C II, and the Noise Reduction item took no choice on that camera (issue 32). All three are corrected, in the emulator; the first correction ran on the FX3 whose owner found the fault, and on two FX30s (issues 40 and 44). The first reports on the second test build are from an Alpha 7 IV on PAL, where eleven features (twelve modules) went in from one card (issue 45), and from the A7C II of issue 28, with the Open Gate item (issue 46). On one A6700 the three sizes in the Open Gate item and the shutter angle worked, on the other 5.7K in XAVC S-I 4K, the one size its tester tried (issue 43). The FX30 of issue 44 recorded 5.7K for 10 minutes 49 seconds in one take, and 4K 3:2 at 24p and 30p. On the A7S III twelve features went in from one card (issue 42). The feature against the card warning did not work: the recorder checks the card itself (issue 41). Its second version takes that check out too, in the emulator so far (`loader/DESIGN.md` section 51).

On macOS the app cannot take a camera's Mass Storage interface yet: macOS's own disk driver holds it, and the app stops there and says so. The camera's steps have run on Windows only. Linux builds and has not been tried on a camera.

## Why did the camera restart?

It stands after the three steps on the Set up the loader screen, so in the Setup edition too, and on the full app's SD loader screen. It reads the log that the camera's image processor keeps over a restart, and says in plain words whether the camera restarted by itself, and why. It is real, for the 16 bodies with a start-up loader: one read-only library goes to the camera in the same kind of session as the loader's jobs. It has passed an emulator with each body's own code. No camera has run it from the app; the USB kits' read of the same log has run on ten of the sixteen.

## Everything else

Everything else runs on demo data: no patch is applied to a camera over USB, the Card bundle and Keys screens sign nothing, no Pico is flashed. Each action is a stub behind `apps/desktop/src/lib/api.ts`, to be replaced one by one. Every screen says what on it is simulated or not there yet, and what it waits for.
