# Porting

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).

Three kinds of port, with one rule for all of them: **every place and every stock byte is read from the exact firmware it is for.** A place that "is probably the same" on another version is a guess, and a guess on a camera is how things break. The guards and `old` bytes are what let a wrong guess fail safely; never loosen them to make something apply.

## 1. The same change on another camera or firmware

1. **Find the same code or data in the new firmware.** Start from what doesn't move: a string the code uses, a call to a named function, a constant, the shape of the code around the place. Compare the two versions side by side; confirm it is the same function doing the same thing, not just similar bytes.
2. **Read the stock bytes there** for every guard, every `old` and every pointer value. If they differ from the original target's, find out why before you go on: it may not be the same place.
3. **Write a new target file**, `targets/<model>_<firmware>.json`, with that firmware's `version_txt`, and add it to the manifest's `targets` with status `test`.
4. **Check slot needs and option values again.** Table sizes, packing and option bytes can change between bodies, and so do the loader's slots (`alext slots`, per core API); a body with no loader yet can't take the extension.
5. **Say how you found each place** in the README, per target. The next person porting it starts from your notes.
6. `alext check`, `alext build --target <model>@<firmware>`, try it on the camera, then set the status.

`extensions/examples/example.rec-frame-colour` holds a port: the same change on two (made-up) bodies, at different places.

## 2. From another tool into this format

Most camera changes are already one of the card's records. Translate each step, keep the order, and keep every check the original made:

| The original does | Here |
|---|---|
| checks bytes before changing anything | `guard` |
| only acts when the camera is in some state (NTSC / PAL, a mode) | a module per state, each starting with `when`, sharing a `choice` name |
| writes bytes at a place | `write` with `old` = the stock bytes it replaces |
| writes a large table or block | an `alloc` and a `write` into it, then a `ptr` swap to it (when it fits the data slot; otherwise code that makes it, FORMAT.md section 3.5) |
| changes a pointer | `ptr` with old and new as `{ file, off }` / `{ alloc, off }`, never a run-time address |
| changes a value in a lookup map the application builds | `tree` |
| follows pointers to reach memory outside the application | `resolve`, then records with `reg` |
| waits for the camera | `wait` (≤ 1,000 ms) |
| lets the user pick a value | an option, with each value's bytes in the target's `values` |
| runs or places new code, or hooks a function | a **code** extension (`"class": "code"`, `alext new --kind code`): the code as a block in the code slot, its source in `src/`, link words filled by `ptr` records, the hook last. Developer mode only |

Records can't loop, compute values on the camera, or act on what they read beyond "apply or don't". If the original needs that, the part that does it becomes a code extension's block (FORMAT.md section 3.5), and the records place it. Writing the camera's flash or saved settings is not what extensions are for: don't port that part.

**From a .cube or other LUT.** Use the `cube` transform. Other LUT formats (3DL, CSP, …) convert to `.cube` in most grading software first. If the camera's table doesn't fit the transform's settings, make the bytes with a script in `tools/` and ship them as a `bin` resource.

## 3. From someone's extension (a fork)

```sh
node tools/alext/alext.mjs fork their.extension-1.2.0.alext my-version --id yourname.their-thing --author "Your Name"
```

Your copy gets your id and name; the original is credited in `based_on`, with every credit it already carried. Fill in `changes` with what you change. If the original is GPL-3.0-only, yours is too. Targets you change go back to `test`.

## Credit when you port

The work you port from keeps its credit:

- add a `based_on` entry for it (what, by, link, licence, what you changed) and keep the entries it already has;
- keep its licence when its licence requires that (GPL-3.0-only does);
- keep its copyright lines in any file you copy;
- say in your README that yours is a port, and of what.

Arcane Lantern's work (the kits, the loader, this app and its formats) is GPL-3.0-only with the terms in [NOTICE](../../NOTICE): keep the credit "Arcane Lantern" and the link https://github.com/ArcaneLantern, mark your changes, and don't present it as your own original work.

## Asking an AI to help

AI assistants can do much of the typing: the manifest, the target files, the README, running the checker and fixing what it reports. They cannot know the places or the stock bytes without the firmware files, and they must not guess them. Give the assistant:

- this repository (or at least `docs/extensions/`, `schemas/`, `tools/alext/` and `extensions/examples/`);
- what you want, in plain words;
- the facts only you have: the camera and firmware, the places and stock bytes you found (or the firmware files and your notes on where to look), the table layout;
- for a port: the original extension or tool, and its licence.

A prompt you can paste and fill in:

```text
In this repository (Arcane Lantern Patch Kit), read extensions/AGENTS.md, then docs/extensions/FORMAT.md,
AUTHORING.md and PORTING.md, and the two examples in extensions/examples/.

Make an alext/1 extension: <what it should do>.
Camera: <model> firmware <version>, /version.txt "<exact text>".
Places and stock bytes (read from that firmware): <list, or the files and notes to work from>.
<For a look:> the LUT is <file>; the camera's table is <size> points, <bits>-bit, <packing>, <order>.
<For a feature in code:> the hook is the pointer at <place> in <file>, stock value <hex>; the code should <what it does>.
<For a port:> it is based on <work, author, link, licence>; credit it in based_on.

Use tools/alext/alext.mjs: new, then check until there are no errors, then build for my camera (alext slots
lists the slot sizes; tell me if it doesn't fit). I will try it in RAM before the card.
Never invent a place or a byte: where something is missing, stop and ask me.
Keep every target at status "test". Tell me what you made, what the checker says, and what you could not verify.
```
