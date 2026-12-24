Arcane Lantern Patch Kit 0.3.2, in the same two editions as 0.3.1: **Arcane Lantern Setup** (only the start-up loader's steps; start with this one) and the full **Arcane Lantern Patch Kit**.

This version is about the camera's own menus: more in the Open Gate menu, and a new Noise Reduction menu. **The new parts have not run on a camera from the card yet.** They have passed the emulations on each body's own firmware files, and some of them ran on cameras through the USB kits; the list says which. The start-up loader is the same 1.9.

## New

- **5.7K clips play in the camera, on the FX2, A7 IV and A7C II.** Keep the Open Gate item on 5.7K and the dial on stills, then press play. The two steps are yanispap's, from the FX2's USB kit, where a 5.7K clip played to its end on one FX2. The A7 IV and A7C II have them at their own places.
- **4K 3:2 clips play in the camera, on the FX30, A7C II, A7CR, A6700, ZV-E1 and A7S III**, while the item is on 4K 3:2. Over USB this ran on an FX30 and a ZV-E1. The A7 IV and FX2 need no help for these clips.
- **Fewer hot and dead pixels in open gate**, on the A7 IV, A7C II, A7R V, A7S III, A6700, FX2, FX30, ZV-E1 and ZV-E10 II: the USB kits' `ddxbase` step by Maximapple is part of the menu's open gate. Over USB it ran on FX30s and a ZV-E1, and a tester's A7S III ("seems to work"). The FX2's is a new routine at the places Maximapple found, and is emulated only.
- **A Noise Reduction menu, on 13 bodies.** One item turns all movie noise reduction off and on; four more switch its parts (temporal, luminance, color, high ISO). Nothing is saved in the camera: a battery pull brings everything back to On. It can also clear what an earlier USB noise reduction step left behind: choose On, then switch the camera off with the power switch. Asked for by SerialDestructor; Maximapple made the first such menu, for the ZV-E1. This one has not run on any camera, over USB either.
- **HEVC at 25p on 12 more bodies**, **the SD card speed-class gate** (16 bodies), **the Focus Magnifier during Bright Monitoring** (11 bodies) and **a battery percentage for third-party batteries** (15 bodies): all by Maximapple, the A7R V's HEVC by lynchseattle.

## Fixed

- **5.7K no longer leaves a setting behind.** Up to 0.3.1, choosing 5.7K or 6.9K on the A7 IV, A7C II and FX2 set a value that the camera saves when it is switched off, so taking the battery out did not clear it. With it left on, S&Q in HD at 240 fps can restart the camera (seen on an FX30, whose USB kit sets the same value; jeromykovatana found the cause). The item now works without it. **To clear one that was left:** choose any size, set the item back to Off, then switch the camera off with the power switch.
- **The item can no longer be changed during a recording in XAVC S 4K** (issue 27, found by Maximapple).
- **FX6: the Open Gate item is offered** when the camera starts with Rec Format's Frequency on 23.98 (issue 18; the word was identified by Maximapple).
- **The app no longer gives up when a busy camera refuses a USB command.** It clears the refusal and asks again. By alexeiu (pull request 31), who ran it on a ZV-E1; Maximapple had found it too.
- **"Stop after this step" really stops.** Until now a try or an install went on to its end. Stopped between two steps, the try has not started and nothing is installed (Maximapple).
- **Smaller fixes by Maximapple:** if writing a card fails, the ALANTERN.BIN that was there stays whole; the Setup screen forgets the last camera's run when you choose another one; and the app says so when a try's report could not be deleted from the camera.

## Confirmed by testers since 0.3.1

- **ZV-E1 (2.02): the start-up loader runs installed**, and three features work from its card: Open Gate (3840 x 2560 clips, with 0.3.1's item), the De-Squeeze menu, and the Log and gamut rows, whose picture has not been measured there (alexeiu, issue 30).
- **A7C II (2.01): 4K 3:2 and 5.7K 3:2 recorded** in a try in RAM (jbontati, issue 28). On another A7C II 5.7K did not record in the one try made (issue 26).
- **FX6 (6.02): the loader's try in RAM ran to its end**, twice (alexdknv, issue 18). Its Open Gate item has not been seen on a camera yet.

## Known in this version

- **Record 5.7K in 10-bit.** An 8-bit (4:2:0) 5.7K clip on the card can freeze playback until the battery is taken out. Never use Recover Image DB on a card with 5.7K clips.
- **FX3 and FX3A: do not play 3:2 clips in the camera**, and leave the Open Gate item Off on an FX3: entering Movie with a size chosen restarted a tester's camera (issue 22).
- **If a clip says "Unable to display", do not try it again.** Check it on a computer, and tell us.
- **Set the item to Off before changing File Format or the frame rate.** A recording made in between may leave no file.
- The warnings of [0.3.1](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/releases/tag/desktop-v0.3.1) on SteadyShot, on uninstalling the loader before a firmware update, and on the installers not being code-signed still hold.

The [guide](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.2/docs/GUIDE.md) has the steps and the common questions. Every contributor and every licence is in [NOTICE](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.2/NOTICE).

This is free software under GPL-3.0-only, **with no warranty**. You use it on your own camera at your own risk. If it helps you, you can support Arcane Lantern's work on [Ko-fi](https://ko-fi.com/arcanelantern).
