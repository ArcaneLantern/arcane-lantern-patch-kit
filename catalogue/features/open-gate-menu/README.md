# Open Gate menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

An Open Gate item in the camera's own movie menu: choose Off or an open-gate state (4K 3:2; 5.7K 3:2 where the body has it) on the camera itself.

**How to use it:** Movie Settings now has Open Gate (FX6: Project › Rec Format, if the camera starts at Frequency 23.98). Choose the size in stills mode, then switch to movie; the FX6's choice takes at once. Chosen in movie mode: switch to stills and back before you record. Set it to Off before changing File Format or frame rate, or a recording may leave no file. To play 5.7K clips, keep 5.7K chosen and the dial on stills. Record 5.7K in 10-bit: an 8-bit (4:2:0) 5.7K clip can freeze playback until the battery is out; never use Recover Image DB on its card. FX3, FX3A, FX30, A7S III: SteadyShot Off or Standard. FX3: leave the item Off: entering Movie restarted a tester's camera (issue 22).

**What it changes (the A7 IV):** An Open Gate item in Movie Settings (Off, 4K 3:2, 5.7K 3:2). The card holds two modules, one for NTSC and one for PAL: the camera applies the one for its own setting (each starts with a WHEN record on the camera's NTSC/PAL state). The item's block keeps the chosen state, puts it back after the power switch, and puts the raw write buffer's words itself when a state is chosen on stills. Every state also carries the kit's hot-pixel step, and 5.7K 3:2 the two steps that let its clips play in the camera (both below).

**Where the records come from.** The A7 IV's design `ogmenu_v7` was the first; `ogmenu_v8` and every other body's module are built by `src/ogmenu.py` (next). Their card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Every body.** The A7 IV's block is built for each body by `src/ogmenu.py` from a body file (`src/bodies/<MODEL>-<FW>.toml`:
every place the block uses in that body's camera application, each checked against the body's own files when it is built) and
the body's kit (its default apply's steps, as a state with its own status). `src/menu.c` is one source for every body; a body's
layout says how its menu code keeps leaves and rows. Each body's modules pass its block cases (`src/emu_block.py`), Sony's own
menu code of that body run in an emulator with the block (Arcane Lantern's research tools), and the start-up loader's emulation
with the menu on its card (`loader/emu/`). **What ran on a camera, and what has not:** the A7 IV's `ogmenu_v7` (NTSC; the owner's report, 17 December 2026, loader 1.9),
the FX30's first version (NTSC; a tester's report, 22 December 2026, issue 21) and the ZV-E1's first version (NTSC; a tester's report,
23 December 2026, issue 30) worked from the card. **On an FX3 the first version failed** (below). Every body but the FX6 has had a new version since, with the steps below; none of the new versions has run on a
camera, so all of them are `emulated`. `ogmenu_v7` stays in this repository's history as the way back on the A7 IV.

| Body | Where the item is | States | Families |
|---|---|---|---|
| A7 IV 6.02 | Movie Settings | Off, 4K 3:2, 5.7K 3:2 (NTSC also 6.9K 1.6x) | NTSC, PAL |
| A7C II 2.01, FX2 1.01 | Movie Settings | Off, 4K 3:2, 5.7K 3:2 | NTSC, PAL |
| A7S III 5.01 | Movie Settings | Off, 4K 3:2 | NTSC |
| A7R V 4.00, A7CR 2.01, ZV-E1 2.02 | Movie Settings | Off, 4K 3:2 | NTSC, PAL |
| ZV-E10 II 1.02, A6700 2.00 | Movie Settings | Off, 4K 3:2 | NTSC, PAL |
| FX3 7.02, FX3A 2.02 | Movie Settings (takes over the hidden Viewfinder Magnifi. leaf) | Off, 4K 3:2 | NTSC, PAL |
| FX30 6.01 | as the FX3 | Off, 4K 3:2 (XAVC S 4K only) | NTSC, PAL |
| FX6 6.02 | Project › Rec Format (a new leaf, listed last) | Off, 4K 3:2 (XAVC-I or XAVC-L, 23.98p, FF; S&Q Motion and Proxy Rec off) | Frequency 23.98 |

**The FX6's item is offered when the camera starts with Rec Format's Frequency on 23.98.** The FX6 has no NTSC/PAL setting:
Frequency is the one setting, and 23.98 is the one rate the state is made for, so that is the module's condition. Started at
another frequency, the loader leaves the module out and says so; set 23.98 and start the camera again. The first module
(`ogmenu_fx6_v1`, in 0.3.0 and 0.3.1) tested the word of another setting, the flicker-reduction frequency, and was left out on a
tester's FX6V at 25p and at 23.98p (issue 18; the word was identified by Maximapple). `ogmenu_fx6_v2` reads the Frequency word,
and the builder now checks that word against the camera's own file. Nothing of the FX6's menu has run on a camera yet.
`loader/DESIGN.md` section 35 has the details.

The FX6 has no stills mode: its block writes the kit's steps while the picture runs (its USB kit writes with the picture
stopped), in the kit's order, and puts them back in the reverse order. No menu yet on the A1, A1 II and A9 III (no open-gate
state that has not failed on a camera), the A7C (no open-gate state) and the A7 III (no start-up loader). `loader/DESIGN.md`
section 29 has the details.

**Playing the item's own clips in the camera.** A 3:2 clip is taller than the clips Sony's player is made for. What stops it depends on
the body and the size, so the steps are part of the state that records the clip: they are in place while that size is chosen, and
gone with Off. A clip of a size that is not chosen is refused by Sony's own check, as before.

| Body | Clips | Steps in the state | What ran |
|---|---|---|---|
| FX2 | 5.7K 3:2 | `play57`, `play57end` (yanispap) | one 10-bit XAVC HS clip, 23.98p, 300 pictures, played to its end on one FX2 on NTSC, over USB (the FX2 kit's pull request 37) |
| A7 IV | 5.7K 3:2 | the same two, at its own places | emulated only |
| A7C II | 5.7K 3:2 | the same two, and `avdec8k` | emulated only |
| FX30 | 4K 3:2 | `avdec8k` | one FX30, over USB: the clips play and recording works afterwards; HDMI shows the picture stretched to 16:9 (that kit's issue 27) |
| A7C II, A7CR, A6700 | 4K 3:2 | `avdec8k` | emulated only |
| ZV-E1 | 4K 3:2 | `avdec32` (Maximapple) | one ZV-E1 on PAL, over USB: a clip played at 3:2 (that kit's pull request 43) |
| A7S III | 4K 3:2 | `avdec32` (Maximapple) | emulated only |
| A7 IV, FX2 | 4K 3:2 | none needed | the player opens its 8K decoder, which these clips fit |
| A7R V, ZV-E10 II | 4K 3:2 | none | the player opens the same 8K decoder as the A7 IV's; not tried on a camera |
| FX3, FX3A | 4K 3:2 | none | **do not play them in the camera**: a second try after "Unable to display" froze testers' FX3s until the battery was out |
| FX6 | 4K 3:2 | none | not looked at |

- `play57` changes one word of `libmpr.so`, so that a 5760-pixel-wide clip gets the decoder's 8K type. `play57end` changes three
  instructions of the camera's running kernel image (av-cam), so that one late picture at the end of a clip is not an error.
- `avdec8k` gives the player the A7 IV's own 8K decode channel in place of one for 4096 x 2160: four instructions and one table entry
  of av-cam. `avdec32` makes that channel tall enough for 2560 rows: ten instructions.
- The block's code for these (`menu.c`, area `A_CODE`) is the FX3 kit's: one aligned 32-bit store per instruction through the
  kernel's own view, the cache cleaned and the instruction cache invalidated, the word read back, and the whole rest of the page as
  guard. It is memory only: a battery pull undoes it.
- The A7CR and A6700 kits have three more playback steps (`pbaspect`, `pbformat`, `pbmpr`). They are left out: the routines they
  change are the same, word for word, on the A7 IV, which plays 3840 x 2560 clips as it is, and on the FX30, which plays them with
  `avdec8k` alone.

**Two warnings come from the emulation, not from a camera.** An 8-bit (4:2:0) 5.7K clip can cost the camera its large picture
buffers until the battery is out, and no single place was found that refuses such a clip when it is opened. And with the dial on
movie the 5.7K recording state holds the same buffers the player needs. So: record 5.7K in 10-bit, and play 5.7K clips with the
dial on stills. The FX2 kit's own list adds: never use Recover Image DB on a card with 5.7K clips.

**A setting the 5.7K choice used to leave behind.** 5.7K (and the A7 IV's 6.9K) needs the coprocessor's four scaler units where 4K takes
two. The kits' 5.7K step asks for them with a byte of the coprocessor's settings block, and so did this item up to 0.3.1. The camera saves that
block at a normal switch-off and loads it at each start, so the byte outlived a battery pull. With it still set, the coprocessor's rule for
the scaler units ends in an error for modes that run on fewer: on a tester's FX30, S&Q in HD at 240 fps restarted the camera until the
byte was put back (fx30-open-gate-test issue 31; jeromykovatana found the cause). That camera's dump showed the byte at 3 with every
other place at stock; with 0 written over USB and a normal switch-off, 240 fps worked again. Two things are different now:

- the 5.7K and 6.9K states leave the byte alone. They change one instruction of that rule in the coprocessor's memory, so it answers "four"
  for full-frame 4K movies, and for nothing else. The rule was run on each body's own code for 2,400 inputs: every other answer it
  gives is as before, and no input ends in the error that did not before. Memory only, so a battery pull undoes it. It has not run on a
  camera;
- a byte left at 3 is accepted when the item looks at the camera, and the next choice you make puts the camera's own 0 back. This is on
  the A7 IV, A7C II and FX2, and on the FX30, A6700 and ZV-E10 II, whose USB kits leave the same byte.

**To clear a left-over byte:** choose any size once, set the item back to Off, and switch the camera off with the power switch, so
that the camera saves the 0. From the menu this is emulated only; the same two steps over USB cured that FX30. The block's emulator now also refuses any state that writes into one of the coprocessor's saved areas.

**The kits' hot-pixel step in the state.** In open gate the camera's stored defect-pixel entries, made for the 16:9 rows, are read as
full-sensor places, so its own pixel correction misses and footage shows dead and hot pixels. Several USB kits have an optional
step for it, `ddxbase` by Maximapple: a short routine in a free place of the coprocessor's program, then the branches that send the
camera's own code into it; the open-gate modes then use Sony's full-sensor defect table and the stock modes are left alone. A body
file puts those two kit steps into a state:

- the state's level 16 names them after the output size (`l16 = [output size, cave, commit]`);
- `order` keeps the kit's order, the routine before the branches, and the block writes in that order toward a gate and in the
  reverse toward Off and when a write fails (`menu.c` RANKED, as on the FX6);
- `hooks = [[cave, commit]]` names the pair: the builder refuses an order that has the branches first, and the block's emulator
  looks after every coprocessor write of every case that no branch is in place without the whole routine (a control with the order
  turned round is caught).

| Body | What ran over USB, by the kits' reports |
|---|---|
| FX30 | testers' FX30s (that kit's issues 46 and 49) |
| ZV-E1 | its author's camera, 25p: the very bright pixels of a dark clip went from 92 to 0 (that kit's pull request 49) |
| A7S III | a tester's camera, one body, 3840 x 2560, applied from the Mac kit: "the pixel fix seems to work", with a clip (that kit's issue 31, interlandim) |
| FX2, A7 IV, A7C II, A6700, A7R V, ZV-E10 II | emulated only |

From the menu the step has not run on any camera. The FX3 has a design for it that is not in the menu yet (it waits for issue 22); the
A7CR, FX3A and FX6 have none.

**The FX2 has its own routine.** The places are those of the FX2 kit's pull request 31 (Maximapple). The routine proposed there takes over
from 2,408 rows on, which is the normal 16:9 read-out of the 12-megapixel cameras. The FX2 reads 3,958 rows in normal 16:9 movies, so run in
the FX2's own code that routine acts there as well. The one in the menu keeps the A7C II's conditions, whose rows are the same: only above
3,958 rows (open gate reads 4,688), only when the stored list was made for another height, never when it is a full-sensor list already. It
is not a copy of the A7C II's either: the FX2's table key has a sixth byte that the routine must write. In the camera's own code, run in an
emulator, every marked pixel is found in open gate, NTSC and PAL, in all parts of the picture and all four flips; normal movies, the crop
mode and stills come out exactly as without it.

**The item now waits in every File Format Sony waits in (issue 27, found by Maximapple).** The item follows the greyed-out state of
Sony's own Rec Frame Rate, which the camera application keeps as one word per File Format. It read the words of XAVC HS 8K and
XAVC HS 4K and not the one of XAVC S 4K, so in that format the item could be changed while the camera recorded. All bodies with
Movie Settings now read the third word as well (the FX6 has its own rule and is not touched).

**The FX3: entering Movie with a size chosen restarts the camera (issue 22).** A tester's FX3 7.02 on PAL, with the loader
installed and XAVC S 4K at 25p: 4K 3:2 chosen in a still mode was taken, and entering Movie then flashed pink, went black and
the camera restarted, twice of two. After the restart the camera is stock again and the loader is still installed. The item's
state on the FX3 is its USB kit's default apply byte for byte (`ogmenu_fx3_v2` changes only the point above), and that kit has seen the same: a glitchy live view when Movie is
entered from a still mode, and on a PAL FX3 a restart on two of four entries; applying over USB with the camera left in Movie
gave a good clip there, once. So the item repeats the kit's weak path on this body, and its words told people to take it. The
cause is not found. Until it is, leave the item Off on an FX3; the FX3A has the same design and has not been tried. Two more
faults the same report shows: the item took 4K 3:2 at 59.94p, a rate its state is not made for (it looks at the File Format,
not at the frame rate), and it never says why it refuses a choice.

**SteadyShot: a rule the item left out, and a lead that did not hold.** The FX30's kit tells its users to keep SteadyShot on
Off or Standard, because Active asks for a larger picture than the open-gate records hold; the FX3 and A7S III kits ask for
"SteadyShot not on Active" when a dump of the 4K state is taken. The item said nothing about SteadyShot. Its words now say
Off or Standard on these four bodies.

For a day this was also a lead on the restart. The FX3's coprocessor picks a second set of drive modes (`0x28c0` and `0x2820`
beside `0x8c0` and `0x820`) when one word of its state is 2 (read in the FX3 7.02's own program, first pointed out by
Maximapple on issue 22), and one kit's notes name that set SteadyShot Active. It did not hold: the tester's camera was on
Standard at both restarts, Maximapple found nothing in the FX3's program that sets that word, and the A7R V kit's notes read
the same set as the raw modes. What the second set is for on the FX3 is not known, and the restart's cause is open.

**The getter's short memory (the A6700's second version, `ogmenu_a67_v2`).** Sony's menu asks the item for its value each time
it draws the page. Each answer set the block up to read the camera: it opened `/dev/mem`, took a transfer buffer and read the
coprocessor (138 transfers on the A6700). A tester's A6700 was slow to scroll Movie Settings with the item listed (issue 4). A
body file can now ask the block to keep its answer for a short time (`appfw.get_cache_ms`; the A6700's asks for one second):

- the answer is kept only after a whole read that found one settled state (no error, the three levels equal, nothing put right
  in that call, no commit running or started meanwhile);
- it is dropped when Sony builds the main menu, when a commit starts and when a commit fails; a commit that is taken keeps its own
  state;
- when the camera's clock cannot be read, or went back, the camera is read each time, as before;
- a state changed behind the block (the power switch) is seen at most that much later.

The idea of keeping the answer is Maximapple's (their branch `feat/ogmenu-cache-get`). The code here is a smaller form of it: one
word of the data page, compiled only for a body that asks. It is
not shown on a camera yet, neither that the reads are what made the page slow nor that this cures it: the A6700 waits for
its tester's report. `loader/DESIGN.md` section 33 has the details.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/open-gate-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
