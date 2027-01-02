# The autofocus in open gate (focus)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../../../LICENSE) and [NOTICE](../../../../../NOTICE).

Steps for fifteen camera bodies. Every 3:2 size and the 6.9K of the Open Gate menu item carry them. (The rows in Sony's own 16:9 shape, HD 10-bit, HD from 6K and the ZV-E1's 4K 16:9 300M, do not need them.) They change the program of the camera's coprocessor in its memory only. Nothing is saved.

**Status: the first two parts work on three testers' cameras,** an A7C II, where it was measured, an FX2 and an FX30, in tries in RAM with the fifth test build of 0.3.2 (30 December 2026 to 2 January 2027). **On the other bodies they are emulated only, and so is the third part,** for the A7R V and A7CR. The fault itself was measured on salt-fx30's FX30, with its USB kit's open gate (this repository, issue 58).

## What was wrong

In open gate the camera focused beside the place you had chosen, or beside the face in its box. Two numbers in the coprocessor's program still stood for 16:9. On the A7R V and A7CR four lines that are no focus rows were counted as rows, too.

### 1. Which focus row comes first

Beside the picture the sensor sends lines for the phase detection. They come as rows, spread evenly over the sensor's height. A table in the program, which Sony's own messages call `ZafSgcTable`, tells it for each read-out mode which row is the first one that comes, and how many come.

A 3:2 read-out begins higher up on the sensor and sends more rows. Every open gate of ours, over USB too, left Sony's numbers in that table. The camera then took the first row that came for a row further down. So everything it measured belonged to a place higher up in the picture, by the same distance everywhere, in the middle of the picture too.

| bodies | rows in 16:9: the first, how many | in open gate | off by |
|---|---|---|---|
| A7 IV, A7C II, FX2 | 8, 81 | 0, 97 | 8 rows, 8% of the picture's height |
| A6700, FX30, ZV-E10 II | 9, 68 | 2, 82 | 7 rows, 9% |
| A6700, FX30 at 50p | 11, 64 | 5, 76 | 6 rows, 8% |
| A7S III, FX3, FX3A, FX6, ZV-E1 | 2, 25 | 0, 29 | 2 rows, 7% |
| A1, A1 II | 5, 49 | 0, 59 | 5 rows, 8% |
| A7R V, A7CR | 1, 55 | 0, 57 | 1 row, 2%, and four more by the third part below |
| A7R V at 60p and 50p | 7, 43 | 0, 57 | 1 row: the contributed step had set 1; and four more |

**Maximapple found this** in the FX30's and the A6700's program, and which numbers of a record follow from the first row and the count (issue 58). Before that Himpq had found that the same records must have the open gate's line numbers, or the live view turns purple or loses its lower part ([a6700-open-gate-test, pull request 32](https://github.com/ArcaneLantern/a6700-open-gate-test/pull/32)).

It fits what salt-fx30 measured. With the FX30 upright, its top on the left, the bottle was sharp when the focus spot stood two to three steps of the joystick to its right. The camera focused to the left of the spot, which is above it in a level picture. In 16:9 it was even on both sides. One step of the joystick moves the spot by 20 of the picture's 480 lines (Sony's own function in the FX30's application, run on a PC). This number and the next one together ask for 2.4 steps in the middle of the picture.

### 2. The shape of the picture

The program has a number for the picture's shape: 0 is 16:9, 1 is 4:3, 2 is 3:2, 4 is 1:1, 6 is 17:9. With it the program turns the place you chose, and the boxes of faces and eyes, into a place on the sensor, and the focused place back into a frame on the screen. For photos it is the photo's aspect ratio. In Movie Sony's program writes 0, whatever the photo setting is, on all 15 bodies.

In open gate that is wrong. The program takes the picture for 360 of the sensor's 428 units high, and it is all 428. The middle of the picture stays where it is. Towards the top and the bottom edge every place moves to the middle, by up to 8% of the picture's height at the edge. (The 6.9K's picture covers the whole height of the sensor too, it is only recorded flatter. So 3:2 is right for it as well.)

We found this one while following the first one through the program. christian-ofigueiredo had described it a month before, on an FX30 with its USB kit ([fx30-open-gate-test, issue 5](https://github.com/ArcaneLantern/fx30-open-gate-test/issues/5)): with the smallest spot in the strip above or below the 16:9 part, the camera focused at the edge of that part, as if nothing else existed. Nobody has measured it there.

### 3. Four lines before the rows, on the A7R V and A7CR

When the whole height of this sensor is read, its stream for the phase detection has 65 lines: the 57 focus rows, four lines before them and four after them. Sony's own modes for the whole height, seven on each body, tell the receiver to skip the four before. Modes that read a cut of this sensor send no such lines, and on the other thirteen bodies as many lines come before the rows at the whole height as in 16:9.

Our step for the whole height had the right number of rows, but it left the skip at 0, as Sony's 16:9 mode has it. The receiver got as many lines as it expected, the picture was right, and nothing complained. But the program took the first line that came for row 0, and it was four rows above it. So everything that was measured belonged to a place four rows higher up: 384 of the sensor's 6,336 lines, 6% of the picture's height, on the same side as with the first number. Together it had been five rows, almost 8%.

Lukasedv's A7CR showed that something was left (issue 57). With the first two parts in place the box still changed between the face and the eye in open gate, and in the clip the focus seemed to stay on the face. With the item on Off it holds the eye. The answer came from the sensor's own window: its registers say at which block of 96 lines the read-out starts and how high it is, and in all of the 31 modes looked at on each body the number of lines, the skip and the first row follow from that. Ours did not.

Whether these four rows are all that this camera's eye needs, only a camera can show.

## How it works

### The table (`focus_rows.py`)

The steps `zafrec…` write the records of the modes a size uses. In every one of Sony's own modes a whole record follows from two things: the sensor's own row of numbers for that stream (how many blank lines, how many lines before the rows, how many rows, how many lines after them) and the number of the first row. The rule is `rule()`, and `--rule` holds it against Sony's records: 479 modes on the 15 bodies, with 336 records for the focus and 481 for the picture, and all of them follow it. The steps are the same rule with the row that open gate's sensor step sets. The number of the first row follows from the sensor line at which the step reads it.

**The A1 and A1 II send each focus row as two lines,** and as four in Sony's modes for 120p. The eight rows before the first focus row come in the same way. So a record there counts both: rows for the focus system, lines for the receiver. `stacked()` is the
rule for them. `a_row()` reads from Sony's own record how many lines make a row. How many rows come before the first focus row does not stand in this sensor's numbers, so `stream()` takes it from Sony's own modes that read as many rows from the same line on.

`before()` looks up how many lines come before the rows in Sony's own modes that begin with the same one. If a size's sensor step has another number, no step is made. With the sensor steps of the fifth test build it refuses the A7R V and the A7CR, and only those.

So the steps now do four things:

- the 17 line numbers for the receiver, as before (Himpq's finding);
- the first row, the count, and everything in the record that follows from them (Maximapple's finding);
- two slips in our earlier steps that came out on the way: on the A7S III, FX3, FX3A, FX6 and ZV-E1 the line at which the focus rows begin had stayed at Sony's 31 and is 30 in open gate; and the A7R V's step for 60p and 50p had the first row at 1 instead of 0;
- the ten numbers that the picture's own record holds about the same lines. On the A7S III, FX3, FX3A, FX6 and ZV-E1 two of them had stayed at Sony's 16:9 number: 5 lines before the rows, where 4 come in open gate.

On the A7R V and A7CR the sensor's own steps (`ogh2560`, and `og60` for 60p and 50p) skip the four lines since the item's version 9.

Eight bodies have a mode of Sony's own with the same rows. There our main record has Sony's own value in every number we change. The A1 and A1 II have such modes too, but with other blank lines before the rows. Of the 23 numbers that change, 15 are Sony's own there; the other eight count lines and follow by the rule.

### The shape (`focus.S`, `build_focus.py`)

The steps `focus32_…_cave_v1` put a small routine into the program, and `focus32_…_commit_v1` two or three words that lead to it. The routine answers 2, for 3:2, while the camera is in Movie, and Sony's own number in every other mode. Movie is what Sony's own function asks before it writes its 0.

On most bodies a size is in place on stills too, and there a photo in 1:1 or 16:9 must keep its own number. That is why the routine asks for Movie each time, and why the number itself is not simply changed.

It is asked at three places: the function that gives the number, the one that makes a height into a row, and the one that hands a chosen area on. The older programs of the A1, A7S III, FX3, FX3A and FX6 have only the first two.

| body | routine | bytes | gives the number | height to row | chosen area | Movie |
|---|---|---|---|---|---|---|
| A1 4.00 | `0xb11f00` | 56 | `0x8aa134` | `0x8aa0b4` | - | `0x1b18720` |
| A1 II 4.00 | `0xcc8f00` | 76 | `0xa202a6` | `0xa20134` | `0xa20286` | `0x1f15138` |
| A7 IV 6.02 | `0xb10ec0` | 76 | `0x8aa9ea` | `0x8aa8e2` | `0x8aa9ca` | `0x1a10288` |
| A7C II 2.01 | `0xc2fc00` | 72 | `0x99c99c` | `0x99c894` | `0x99c97c` | `0x2013160` |
| A7CR 2.01 | `0xc2fc00` | 76 | `0x99ca1a` | `0x99c912` | `0x99c9fa` | `0x2012f40` |
| A7R V 4.00 | `0xbefc00` | 76 | `0x96f8e6` | `0x96f7de` | `0x96f8c6` | `0x1f0af20` |
| A7S III 5.01 | `0xae2fc0` | 56 | `0x87e588` | `0x87e50a` | - | `0x1a195dc` |
| A6700 2.00 | `0xc12ef4` | 76 | `0x98156a` | `0x981462` | `0x98154a` | `0x2011ce0` |
| FX2 1.01 | `0xccce00` | 76 | `0xa215ae` | `0xa2143c` | `0xa2158e` | `0x1f15048` |
| FX3 7.02, FX3A 2.02 | `0xacae00` | 56 | `0x8692b2` | `0x868648` | - | `0x1a16ffc` |
| FX6 6.02 | `0xad8e00` | 56 | `0x86f1ec` | `0x86e54c` | - | `0x1c08abc` |
| FX30 6.01 | `0xb79c00` | 76 | `0x8f7fac` | `0x8f7ea2` | `0x8f7f86` | `0x1b0ef98` |
| ZV-E1 2.02 | `0xc0fe00` | 72 | `0x97eeec` | `0x97ede4` | `0x97eecc` | `0x2011cb8` |
| ZV-E10 II 1.02 | `0xbc3c00` | 76 | `0x931f6a` | `0x931df8` | `0x931f4a` | `0x1c138b0` |

**The free place** lies between the end of the program's code and the end of its last memory page. The program's own start-up code holds a list of its sections, and that list says where the code ends. Everything behind it, up to the page's end, is zero and belongs to nothing (`free_place()`).

### What a chosen place is, and a touch

The application hands a chosen place on as a fraction of the picture, 0 to 640 across and 0 to 480 down, whatever the picture's shape. The limits it keeps a spot within show it: on the FX30 41 to 439 in a 3:2 picture and 4 to 476 in a 16:9 one, which is the same part of the sensor. The coprocessor draws the focus frames itself, by the same fraction, into the picture as it stands on the screen. So with the right number the frame and the place that is measured agree, also in the strips that open gate adds.

The box of a face or an eye comes with the size of the recognizer's own picture and is scaled from that size, on the A7 IV at every place where the areas are built. So it does no harm that this picture keeps its 16:9 frame in Movie.

**A touch is one step further away.** The application turns the finger's place on the screen into such a fraction with a rectangle of its own, and in Movie it always takes the one for 16:9 (38 to 442 of the screen's 480 lines on a 3:2 screen, 60 to 420 on a 4:3 one). In open gate the rear screen shows the picture taller than that. So the frame lands farther out than the finger, by up to 8% of the picture's height near the top and bottom edge, and a touch in one of the added strips puts it at the limit. That comes with the rear-screen step and was so before. Before, the second number undid it for the place that was measured, but not for the frame. Now the camera measures where it shows the frame. The rectangle lies in the application, which these steps do not touch.

### The order

The camera's coprocessor keeps recently used instructions in a cache of its own, which a write from outside does not refresh. So the routine is the very first thing a size writes and the words that lead to it are the very last: between them lie all of the size's other writes. On the way back the words go first and the routine last. The body files say it with `order` and `hooks`, and the item's emulator looks after every single write that no word leads into a routine that is not whole.

A record of the table is written from its first changed word to its last in one piece: the number of transfers to the coprocessor is what takes time, not their length. Counted on four bodies, putting 4K 3:2 in place takes 0.1 to 8% more of them than before (the A7CR 299 instead of 276).

## Modes that share a record

Sony uses one record for several read-out modes. While a size is in place, these would get the size's numbers with Sony's own rows:

- the same read-out at another frame rate;
- RAW output's modes;
- on the A7S III, FX3, FX3A, FX6 and ZV-E1, HD.

A size is never in place in any of them. The item looks at the File Format, the frame rate and RAW output, and is Off before Sony's own step for the mode runs. `emu_rows.py` runs Sony's own function that chooses the read-out mode, for every picture size, to show that a 4K picture never gets HD's modes.

## How it was checked

All of this is the camera's own program (`cpapp-b.bin`), run in Unicorn on a PC. No address is carried over from one body to another without being held to that body's own file.

| script | what was compared | last run |
|---|---|---|
| `focus_rows.py --rule` | Sony's own records against the rule | 479 modes of 15 bodies, 336 records for the focus and 481 for the picture: all follow it |
| `emu_rows.py` | the function that hands the first row and the count to the focus system, in every mode with a record: in Sony's program they are what the sensor sends; with a size's sensor steps alone they are the old ones (the fault); with the new steps they are right again in the size's modes and as before in all others. Then each of the size's records is read back and held against the rule, and its lines before the rows against Sony's own modes | 15 bodies, all as said. Seven tables made wrong on purpose, the A7R V's and A7CR's old sensor steps among them: each noticed |
| `emu_focus.py` | the three places in every mode and for every number, against Sony's own program with the right number in its record: the same result, registers and stack, and nothing else written; Sony's own function that writes the 0 | 211,140 cases, 0 failed |
| `emu_focus.py --broken` | each of the routine's instructions and each word that leads to it left out once | 343 instructions and 40 words: each noticed |

`emu_focus.py` also runs every mixture of the two or three words, which is what the camera has for the moments in which they are written. Each place then answers either as before or rightly.

With the finished item's bytes the steps are checked by `src/emu_block.py`, like all others.

The A7R V's and A7CR's new sensor steps were also worked out a second time by the camera's own function that makes a mode's stored record: it gives every byte they write into that record, on NTSC and on PAL. The one exception is the picture's own scaling ratio, which these steps set on purpose.

The application's side (`appFw.so`) was read on the A7 IV, and its functions were run on a PC in every body's own file: the picture's rectangle on the screen on all 15, the limits of a spot on 13 (not the A1 and A1 II), one step of the joystick on 12 (it was not found in the FX6's file either). Every body turns a touch into a place in the same way.

## Not known

- Whether the focus is right on the other twelve bodies, and whether the third part is what the A7CR's eye needed. The way from the numbers to the lens goes through parts that were not run here: the hardware that compares the two halves of each row, and everything behind it.
- What reads two of the numbers. One is the picture's record on the 12-megapixel bodies (the fourth point above). The other is the first row for 16:9, 8, which still stands at one more place on the A7 IV, A7C II and FX2, in the table of the sensor's windows; from there Sony's program copies it into the mode's stored record. The A7C II focused evenly with it, so it was left alone.
- How far off the focus was near the edges. It has been described once and measured never. (With the steps it is right near both on the A7C II.) By the two numbers together the top strip should have been nearly right and the bottom one 16% off, but christian-ofigueiredo saw the same in both.

## Run it again

Python 3.13 with `unicorn`, `capstone` and `pyelftools`, and `ziglang` 0.13.0 for the routine. `DIR` holds the extracted updates, one folder per body, each named as its `firmware.toml` says ([docs/FIRMWARE.md](../../../../../docs/FIRMWARE.md)).

```
python -B focus_rows.py --rule --firmware DIR
python -B build_focus.py --firmware DIR                # the routine's two tables for each body, in tab
python -B emu_focus.py --firmware DIR --broken
python -B emu_rows.py --firmware DIR --tables FOLDER...  # the tables of the sizes' other steps: the maintainers' working files
```

`records.json` says which records each mode uses. It was found by running Sony's own function that picks one, for every mode.

## Credits

- Maximapple: the first row and the count (issue 58). The steps here are Arcane Lantern's own, made after that finding from each camera's own files.
- Himpq: the table itself and its line numbers (a6700-open-gate-test, pull request 32).
- salt-fx30: the first report, and the measurement that shows it on a camera (issue 58). christian-ofigueiredo: a focus frame in the added strips that did nothing (fx30-open-gate-test, issue 5).
- Lukasedv: the report from an A7CR that led to the four lines (issue 57).
- cheilladalv-commits measured the cure on an A7C II (issue 58), and cristinivideo-rgb used it on an FX2 (fx2-open-gate-test, issue 29).
- Arcane Lantern: the rule, the shape number, the four lines, the routine, the builders and the checks.
