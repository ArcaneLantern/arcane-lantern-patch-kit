# SD card speed check off (`cardspeed-off`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

**At your own risk: the camera no longer refuses a card that is too slow for the format. On such a card pictures can be lost, or the recording stops by itself.**

On 15 cameras: A7 IV, A7C II, A7CR, A7R V, A7S III, A1, A1 II, A9 III, A6700, ZV-E1, ZV-E10 II, FX2, FX3, FX3A and FX30. **This form is emulated only: no camera
has run it yet.** The form in the first test builds of 0.3.2 took away the warning only, and the recording stopped at once (below).

**How to use it:** For a card just below the speed the camera asks for, such as a V60 card for XAVC S-I 4K. Choose the format and record as usual. If the card can't keep up, pictures are missing, or the recording stops and the clip can be lost. So first record a test as long as your longest take, and watch it on a computer. For a take that matters use a card of the speed the camera asks for. Use a card of 64 GB or more (SDXC). Only the speed check is off: a full or a locked card is still refused. To get the check back, write the card without this feature and take the battery out for 10 seconds.

## What to know

- **What a V60 card can take, on paper.** Its class promises 480 Mb/s. XAVC S-I 4K needs 240 at 24p, 250 at 25p and 300 at 30p, but 500 at 50p and 600 at 60p.
  XAVC S-I HD needs 222 at most. For XAVC S-I 4K a V30 card (240) has nothing to spare even at 24p.
- **Some choices need more than their name says.** In S&Q the clip is written faster than it plays: 100M in a 24p clip at 120 fps is up to 500 Mb/s. And the Open Gate
  menu's 4.2K on the ZV-E1 takes up to about 430 in XAVC S-I 4K, at 30p.
- **Leave Proxy Recording off for XAVC S-I.** Without it Sony asks for a V90 card, with it for a CFexpress card of class VPG200, also on cameras that take SD cards
  only. The proxy is a second file, written at the same time.
- **The camera goes by the card's class. It does not measure.** A CFexpress card without a VPG class, such as an NVMe drive in an adapter, counts as V30, however fast it
  is, and an SD card on the older UHS-I bus counts as V30 at most (read in the FX30's card driver). The feature lets such cards through too. Nobody has tried one with it.
- **Cards of 32 GB or less** (FAT32) are refused for the formats that need V60 or V90, whatever their class. That rule is part of the speed check, so it goes too. What the
  recorder does on such a card when a file reaches 4 GB is not known: use SDXC.
- **Everything else stays:** no card, a full or a locked card, a format that is not to be had with the other settings, and Sony's rule that a new recording waits while
  the last one is still being written.
- **Nothing is saved in the camera.** The change is in its memory. It stays through the power switch, and is gone when the battery has been out.

## How it works

The recorder (`libmpr.so`) asks one function of its own whether the card is fast enough for the settings: `RateCheck::GetMediaTransferRateInh`. A card below the class
the settings need gets a mark. These are the limits, the same on all 15 cameras, found by running each camera's own function:

| The card must have | That is | Else the mark is |
|---|---|---|
| 80 Mb/s | Class 10, U1 | `0x800` |
| more than 120 | U3, V30 | `0x1000` |
| more than 400, and exFAT | V60 | `0x2000` |
| more than 600, and exFAT | V90 | `0x4000` |
| more than 1350 | CFexpress VPG200 | `0x8000` |
| more than 2700 | CFexpress VPG400 | `0x8000` |

Two instructions in that function store the mark. Arcane Lantern's step `cardspeed` in the FX30's USB kit puts a NOP in the place of both, so no mark is ever made, and
Maximapple brought it to the ZV-E1, where it recorded. A card for the start-up loader can change the camera application (`appFw.so`) only, not the recorder. But both are
in one process, and the Open Gate item changes the recorder's tables from there already. So the feature brings a small routine (`src/cardspeed.c`) into the application.
It works once, at the first event after the card's changes are in place:

1. **It takes the two instructions out of the recorder**, if every instruction of the function is Sony's. Each is read back. If one can't be written, both are put back
   and nothing else is done.
2. **It clears the marks that are there already.** The recorder keeps its last answer for each card slot. With an old mark in it the first recording after a switch-on
   would still be refused. The routine uses Sony's own two functions for changing what is kept, with the recorder's lock.
3. **It has the application ask again.** The application keeps an answer too, from when the camera started, and refuses the REC button by it. Sony's own question is
   asked once more, and Sony's rules then open what the old answer had closed.

At some moments Sony's question is not answered, for example while the movie goes to HDMI only. While an old answer stays, the routine asks again at the 2nd, 4th, 8th
and 16th event, and so on.

**The way in** is one instruction of Sony's: the call with which the application's function for an event begins. It is written last. The routine lies in the relocation
table (`.rela.dyn`), which the program is finished with once it has started. The shutter angle and the preview cycle do the same, in other parts of the table. So the
feature takes none of the start-up loader's own space for code, which is full on the FX2 and the A7C II when every feature is on the card. Its state is 8 bytes in the
zero rest of the last page of the program's data.

| Camera | The routine | Its state | Sony's instruction | The two in the recorder |
|---|---|---|---|---|
| A7 IV 6.02 | `0x1707000`, 948 bytes | `0x8f5ffd0` | `0x1f05858` | `0x105ba4`, `0x105c44` |
| A7C II 2.01 | `0x164f000`, 948 bytes | `0x98a1f20` | `0x1e78df8` | `0x105810`, `0x1058b0` |
| A7CR 2.01 | `0x164f000`, 948 bytes | `0x98a1f20` | `0x1e78ed8` | `0x105810`, `0x1058b0` |
| A7R V 4.00 | `0x16cb000`, 948 bytes | `0x8e83f20` | `0x1ec6748` | `0x105e94`, `0x105f34` |
| A7S III 5.01 | `0x16c9000`, 948 bytes | `0x8ecdf20` | `0x1ec4668` | `0x105fc8`, `0x106068` |
| A1 4.00 | `0x1354000`, 948 bytes | `0x8bf2f20` | `0x1b63b94` | `0x10318c`, `0x10322c` |
| A1 II 4.00 | `0x1551000`, 948 bytes | `0x932ef20` | `0x1d2121c` | `0x107520`, `0x1075c0` |
| A9 III 4.00 | `0x17ad000`, 948 bytes | `0x9573f20` | `0x1f60958` | `0x104b1c`, `0x104bbc` |
| A6700 2.00 | `0x175d000`, 948 bytes | `0x148e8f20` | `0x26d15b8` | `0xe404c`, `0xe40e0` |
| ZV-E1 2.02 | `0x17d0000`, 948 bytes | `0x9691f20` | `0x1f7b6e8` | `0xf20d8`, `0xf2178` |
| ZV-E10 II 1.02 | `0x1602000`, 948 bytes | `0xb7b9f20` | `0x1d94bb8` | `0xee114`, `0xee1b4` |
| FX2 1.01 | `0x1982000`, 948 bytes | `0xa04af20` | `0x21af44c` | `0x105804`, `0x1058a4` |
| FX3 7.02 | `0x1585000`, 952 bytes | `0x9dc5f20` | `0x21916e4` | `0x103dc8`, `0x103e68` |
| FX3A 2.02 | `0x1585000`, 952 bytes | `0x9dc5f20` | `0x21916e4` | `0x103dc8`, `0x103e68` |
| FX30 6.01 | `0x1585000`, 952 bytes | `0x9dc9f20` | `0x21912d8` | `0x103dc8`, `0x103e68` |

`src/places.toml` holds every place in `appFw.so`, also of the functions the routine calls. `src/build_cardspeed.py` builds the routine and writes the recipe's inputs.
Before that it checks the places against the camera's own files:

- The two answers the routine looks at, and what their numbers mean, are held to Sony's own names for them, which the program has tables of.
- The question must be the one function that looks at both answers, gets a new one from the recorder and does nothing else. The rules must be called from one place only,
  and nothing may lead past that call.
- The two instructions in the recorder are found in the check itself: all five marks must go through them, and nothing else may get there.
- Every instruction of the finished routine is read back. It may call these functions of Sony's and make three system calls (open, write, close), and nothing more.

The names of the three functions in the recorder are looked up in the camera itself. If one is missing, nothing happens.

## What the first form did

Version 1, by Maximapple, changed how `appFw.so` reads the recorder's answer (`inhibit_map`), so the menu opened the format and the warning was gone. But when a recording
starts, `mpr::RecStart` looks for a slot whose status word is 0 (`mpr::GetStartSlotId`). With a mark in the word there is none, and it ends before a file is made.

- **It ran on one camera:** antodellarte's A6700 on PAL, in a try in RAM on 26 December 2026 (issue 41). XAVC S-I could be chosen. The recording stopped as soon as it had
  started and left no file, with Open Gate and without. It was in place on an A7S III too (issue 42); what it did there is not in the report.
- **The same A6700 had recorded over USB**, with Maximapple's `cardspeed400`: XAVC S-I 4K for ten minutes on a V60 card (a6700-open-gate-test, pull request 27). That step
  changes the recorder's check in another way. It lowers the class for the formats up to 400 Mb/s to V30, and the faster ones stay refused.
- **What the routine does now has recorded over USB on a ZV-E1**, Maximapple's: a NOP in the same two places, written from inside the application in the same way
  (`/proc/self/mem`). Two clips of 300 and 288 pictures in XAVC S-I 4K on a V60 card had all their pictures (zve1-open-gate-test, pull request 32). No run of the
  FX30's step has been reported.
- **Version 1 did one thing too many.** It also switched off Sony's rule that a new recording waits while the card is still being written to. Version 2 leaves that rule
  alone.

## The FX6 is left out

Its recorder is built differently. On the 15 cameras two functions ask the check: the update of what is kept about the cards, and `mpr::GetMovieRecStatus`, which answers
the application. On the FX6 it is four, among them `mpr::ExecReady`, at the start of a recording, and `mpr::ChangeMovieRecMedia`. What else may refuse a recording there
has not been worked out, so it has no file. (Version 1 had one. It was emulated only, and no FX6 has been reported with it.)

## Emulation

`src/emu_cardspeed.py MODEL/FW --firmware DIR` runs the camera's own `appFw.so` and `libmpr.so`, linked to each other as in the camera, with the feature's records on
`appFw.so`. Sony's own code registers a card, updates what is kept about it, checks its speed, asks from the application, and starts a recording, up to the point where a
slot has been found. The card is played: its class, its file system and how much fits on it. Three programs get the same cards and settings: the camera as it is,
version 1, and this version. On all 15 cameras:

- **A card that is just too slow**, for every movie and S&Q setting the camera has, with Proxy Recording and without (2,840 to 45,180 settings, 2,020 to 2,950 kinds of
  movie). The camera as it is refuses it, version 1 finds no slot at the start of the recording, and this version finds one: when the card was in at the switch-on, and
  when it comes later. What is left in the memory of both files is then what a fast card leaves there, word for word.
- **A fast card, no card, a full or locked one**, one with no room for another file, a card that is taken out, two cards, recording on both or on one after the other: as
  in the camera as it is.
- **Everything that can go wrong:** one bit changed in any instruction of the check, a name that is missing, a write that fails or does nothing. Then all is as it was.
- **Between any two of the card's records** an event changes nothing.
- **Where a USB kit has taken the check out already**, only the old marks go.

That is 4,674 to 5,929 checks a camera, none failed.

The builder and the emulation were tested too. The builder got 230 wrong places a camera (266 on the FX3, FX3A and FX30), one at a time: each place shifted, or
changed for another one. It took 3 to 5 of them, and those are as good: other free places for the routine or its state. Then each instruction of the routine was left
out once. On the A7 IV 173 of 181 were noticed, on the FX3 175 of 182. The others can't show: they clear registers that the system calls do not look at, and one
gives the exposure mode, which only the FX3, FX3A and FX30 ask for.

**Not shown:** what comes after the slot is found, and how a real card behaves that is too slow. Only a camera shows that.

## Status

- **Not run on a camera in this form.** The first thing to look at is a recording in XAVC S-I 4K on a V60 card: does it go on, and is the clip whole?
- On all 15 cameras the feature passes the start-up loader's whole emulation and its interpreter's own test (`loader/tests/test_records.py`), on a card with the body's
  other features. The records of 27 December 2026 in `catalogue/cameras/<MODEL>/<FW>/runs/` say which, and what was run.
- Records of 23 and 26 December 2026 are of the first form.

## Attribution

The feature and its first form, with the places on every body, are by **Maximapple** (`GPL-3.0-only`; this repository's pull request 8). So are `cardspeed400`, and the step
for the ZV-E1 that showed on a camera what the two instructions do. **antodellarte** found that the first form did not record, and had recorded with `cardspeed400` before.
The step for the FX30, the routine, its builder and the emulation are Arcane Lantern's. `Erlla/sony-a7m4-custom-firmware` (`GPL-3.0`,
`methods/14-bypass-media-speed-check`) changes `libmpr.so` too, by its own patch; nothing here is taken from it.
