# Noise Reduction menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

A Noise Reduction item in the camera's own movie menu: turn all of the movie noise reduction off and on, or each of its four parts.

**How to use it:** Movie Settings now ends with Noise Reduction (FX6: Shooting › Noise Suppression). Off turns all movie noise reduction off; On brings it back. NR: Temporal, Luminance, Color and High ISO switch one part each, and Noise Reduction then reads Custom. It changes movies and the live view, not photos; High ISO only matters at high ISO. If the picture does not change at once, switch to stills and back to movie. You cannot change it while recording. The power switch keeps your choice; a battery pull brings everything back to On. If an earlier USB step left a part off, choose On to clear it. A7 IV: do not put Spatial noise reduction off on the same card.

| Item | Choices | What it switches |
|---|---|---|
| Noise Reduction | On, Off, Custom | all four parts at once. It reads Custom while some parts are on and some off; choosing Custom brings the last such mixture back |
| NR: Temporal | On, Off | the filter that compares a picture with the ones before it |
| NR: Luminance | On, Off | brightness noise in the first pass |
| NR: Color | On, Off | color noise in the first pass |
| NR: High ISO | On, Off | the second pass, which works at high ISO only (on the A7 IV above ISO 12800) |

**Nothing of this has run on a camera yet.** Every body below is `emulated`.

## What a choice changes

Each part is one instruction of the coprocessor's program, changed in its memory. With the change Sony's own code takes the path it
already has for "off", so nothing of ours runs in the picture. The FX6's high-ISO part is a pair of instructions.

| Part | Sony's instruction | Changed to | What the camera's code does then |
|---|---|---|---|
| Temporal | `cmp r2, #3` | `movs r2, #1` | what it does when its own "temporal off" setting is 1 |
| Luminance | `cmp r1, #2` (older code), `cbz r1` (newer) | `movs r1, #1` | what it does when its own spatial-off flag is set |
| Color | `ldrb r2, [r1, r2]` | `movs r2, #0` | what it does when that color row's enable byte is 0 |
| High ISO | `ldrh r1, [r2, r1]` | `uxtb r1, r1` | it reads a gain below the first point of its strength tables, where every strength is 0 |
| High ISO, FX6 | `movw r1, #0x10a8`; `ldrh r1, [r2, r1]` | `movw r1, #0x80`; `uxtb r1, r1` | the same, with a gain of 128: this body's tables start lower |

These were run on each body's own coprocessor program in an emulator. For temporal, luminance and color the changed code was compared
with Sony's own "off" on the same inputs: what it hands to the picture hardware is the same. For high ISO every strength it hands over
is 0. That holds on all 13 bodies.

**Not part of it:** the limiter some USB kits can switch off beside the spatial step (`LIM28`). It is another stage and nothing the camera saves.

**Why these places and not the camera's own settings.** The USB kits' noise reduction steps set bytes the camera keeps in its own storage. It
writes them there at a normal switch-off and loads them at each start, so such a step outlives a battery pull and looks permanent.
This menu never writes an "off" into a saved place. It only ever puts the camera's own value back there:

| A step that leaves a saved byte | Bodies | What the menu does with it |
|---|---|---|
| temporal off | A7 IV, A7S III, FX2, FX3, FX3A, ZV-E1 | NR: Temporal reads Off; choosing On writes the camera's 0 back |
| spatial off | A7S III, FX2, FX3, FX3A, ZV-E1 | NR: Luminance reads Off; On writes the 0 back |
| color off | A7 IV | NR: Color reads Off; On writes the ten enable bytes back |

After that, switch the camera off with the power switch, so that it saves the cleared value.

## How long a choice lasts

- **The power switch keeps it.** The coprocessor starts again with its own program, and Sony's mode-change routine runs after every
  switch-on. The block runs after that routine and writes the chosen parts again. Each time the main menu is built it looks once more.
- **A battery pull, or a full power-off, brings everything back to On**, in the camera and in the menu.
- With everything On the block writes nothing.

## Where the items are

| Bodies | Place |
|---|---|
| A7 IV 6.02, A7R V 4.00, A7S III 5.01, A7C II 2.01, A7CR 2.01, FX2 1.01, ZV-E1 2.02, ZV-E10 II 1.02, A6700 2.00 | the end of Movie Settings, after the Open Gate item when that is on the card too |
| FX3 7.02, FX3A 2.02, FX30 6.01 | the same place; they take the numbers of five leaves these bodies never show |
| FX6 6.02 | the end of Sony's own Noise Suppression page (Shooting). Sony's settings there are as they were |

The A1, A1 II and A9 III have the same four switches, but no menu place has been worked out for them. The A7C and A7 III run older software
and were not looked at.

A choice is refused, and the item goes back to what it was, when the camera is in playback, while it records (the same rule as Sony's
Rec Frame Rate), and when any byte in the coprocessor is not one the block knows. The FX6 has no stills mode: its choices are written
while the picture runs.

**One more instruction, outside the picture** (every body but the FX6). Sony explains an item that cannot be chosen with a small dialog.
Pressing Enter in it goes to a stop for any item Sony did not foresee, and the camera restarts. The first instruction of that stop
becomes a jump to the path Sony's own items take: back to the menu page. The Open Gate menu changes another instruction there, so each
menu works alone and both work together.

## The Spatial noise reduction off feature (A7 IV)

`nr-spatial-off` sets its byte at each start and after each switch-on. With both on one card NR: Luminance reads Off, On clears it, and the
next switch-on sets it again. Nothing breaks, but the menu then does not keep its word: use one or the other.

## How it is built and checked

`src/nr.c` is one source for every body. `src/nrmenu.py` builds it from `src/bodies/<MODEL>-<FW>.toml` (the switches, the hook, the item
numbers) and the Open Gate menu's body file for the same camera (the menu's places); every place is checked against the camera's own files.

- `src/emu_nr_block.py`: the block's cases on each body: every start and choice, a lost, refused or wrong transfer at each step, bytes that are
  nobody's, other modes, the switch-on, and the menu's refusals. After a failed choice the switches are as before.
- Sony's own menu code of each body around the block, with and without the Open Gate item (Arcane Lantern's research tools): the items are listed, every
  other item answers as before, and the choice goes through Sony's own confirm.
- The loader's own interpreter on each body's full card (`loader/tests/test_records.py`) and the start-up loader's whole emulation (`loader/emu/`).
- On the FX2 and the A7C II a card with every feature now takes all 61,440 bytes the loader lends for code. It still fits, but the next feature that
  brings code will not fit beside all the others there; `catalogue.py card` refuses such a card.

    python catalogue/features/nr-menu/src/nrmenu.py build catalogue/features/nr-menu/src/bodies/ILCE-7M4-6.02.toml --firmware <extracted update> --out inputs.json
    python catalogue/features/nr-menu/src/emu_nr_block.py catalogue/features/nr-menu/src/bodies/ILCE-7M4-6.02.toml --firmware <extracted update>
    python catalogue/features/nr-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json

## What to look at on a camera

Record the same dark scene at a high ISO (12800 and above) with everything On, with everything Off, and with one part Off at a time. On an
A7 IV the older temporal-off step made no difference anyone could see, so do not expect one from NR: Temporal there.

## Credit

SerialDestructor asked for noise reduction control in movies. Maximapple made the first such menu, for the ZV-E1 (zve1-open-gate-test, pull
request 59), and a list of off switches for 16 bodies; both were read while this was made. This feature uses other places and holds none of that
code.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.
