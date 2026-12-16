# Making an extension

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).

This page takes you from an idea to a signed `.alext` file that anyone with the Patch Kit can add and build into their card. [FORMAT.md](FORMAT.md) is the reference for every field; [PORTING.md](PORTING.md) covers moving an extension to another camera, or bringing in work from another tool. The commands below run from the repository's root and need [Node.js](https://nodejs.org) 22 or newer, nothing else.

```sh
node tools/alext/alext.mjs --help
```

## What you need

- **The exact firmware** your camera runs, and a way to read it: the decrypted files of that version, and a disassembler or hex viewer. Every place and every stock byte in your extension is read from these files. Nothing is guessed, and nothing is copied from another version.
- **A way to try it.** First in RAM, over USB (RAM patches > Try extensions): the app writes your try-out to the card as `ALANTERN.BIN` (keeping the card's own one to put back) and starts the RAM-only loader with your card key; nothing is installed and a battery pull undoes it. Then on the card as `ALANTERN.BIN`, with **the start-up loader** installed on the camera with **your own card key** (SD loader screen). Either way a wrong bundle never harms the camera: anything the loader doesn't like means "no file", and nothing is applied. The RAM try-out needs core API 3 of the loader, which has not run on a camera yet ([FORMAT.md section 6.1](FORMAT.md#61-routes-try-it-in-ram-then-put-it-on-the-card)).
- **A cold boot** before every try: battery out for 10 seconds. Memory changes are gone after it, so you always start from stock.
- **Room in the slots.** The loader lends each camera two blocks of memory, shared with the kit's own modules on the same card: on the A7 IV 6.02, 60 KiB for code, and for data 1 MiB less 4 KiB on a card that asks for core API 3 or newer (16 KiB on one that asks for less). A loader of core API 4 keeps the last 4 KiB of each slot for itself, and a card must fit the newest loader a camera may carry. `node tools/alext/alext.mjs slots` lists every body with a loader. See [FORMAT.md section 3.4](FORMAT.md#34-slots).

## A look from a .cube

1. **Make the folder.**
   ```sh
   node tools/alext/alext.mjs new my-look --id yourname.warm-look --kind look --target ILCE-7M4@6.02 --author "Your Name" --url https://example.org/you
   ```
   It writes `extension.json`, one target file, a README and the licence, with `TODO` wherever only you know the answer.
2. **Put your LUT** at `my-look/resources/look.cube` (a 3D `.cube` from your grading software), then write its hash into the manifest:
   ```sh
   node tools/alext/alext.mjs hash my-look
   ```
3. **Find where the camera keeps the table it uses**, and the pointer that leads to it, in the firmware files. Write down how you found them: that goes into the README.
4. **Fill in the target file**: `version_txt` (the camera's `/version.txt`), the guard (stock bytes near the pointer, read from the firmware), the pointer's place and its stock value, and the `cube` transform settings that match the camera's table (size, bits, packing, order). The table goes into an alloc, and the pointer swap moves the camera onto it: you never ship the camera's own table. The table must fit the data slot beside whatever else is on the card: a 17-point 8-bit table is 14,739 bytes, which fits the 16 KiB of older cores on its own; beside the kit's De-Squeeze Display menu (4 KiB), or as a 33-point table (107,811 bytes at 8 bits, 215,622 at 16), it needs core API 3's 1 MiB, and the builder sets the card's core API to 3 for it. For bigger tables, see [Large tables](#large-tables-and-looks-the-camera-has-no-setting-for).
5. **Name it by what it does** ("Warm look", "Soft contrast"), not after a film stock or another maker's picture style.
6. **Check** until there are no errors:
   ```sh
   node tools/alext/alext.mjs check my-look
   ```
7. **Build it** for your camera. The tool knows the slot sizes of every body with a loader; tell it what the kit's own modules on the same card take (the app does this for you):
   ```sh
   node tools/alext/alext.mjs build my-look --target ILCE-7M4@6.02 --route ram -o try-source.json
   node tools/alext/alext.mjs build my-look --target ILCE-7M4@6.02 --kit-uses code=8192,data=4096 -o bundle-source.json
   ```
   It lists every module and record it made, how much of each slot is used, and the core API the card needs (and why). The two routes give the same modules and records; the RAM one is marked as a try-out, which the installed start-up loader never applies. In the app, RAM patches > Try extensions signs it with your card key, writes it to the card as `ALANTERN.BIN` and applies it once over USB; Card bundle > Build signs it and writes `ALANTERN.BIN`; Card bundle > Check like the camera says what the camera will do with it.
8. **Try it in RAM**: cold boot, connect, try, look. Then cold boot again and confirm the camera is back to stock. One try per battery start.
9. **Then on the card**: build it with the card route (Card bundle > Build writes `ALANTERN.BIN` in place of the try-out), power on, look; take the card out, cold boot, and confirm stock again.
10. **The power switch**: with the change in place, switch the camera off and on, wait 20 seconds, and look again. The power switch only puts the camera to sleep, and the coprocessor wakes with its own memory: an extension that writes the coprocessor must say `"when": ["session", "wake"]` to be put back (FORMAT.md, section 2; the checker warns with `W_WAKE`).

## A byte change

The same steps with `--kind patch`: one guard and one write. Every `write` states the stock bytes it replaces (`old`), so a camera in another state, or on other firmware, is left alone. If the new bytes depend on a setting, make it an option and put the bytes for each value into the target's `values`; if one value means "leave it as it is", give the module `"if": { "option": "…", "not": "…" }`. See `extensions/examples/example.rec-frame-colour`.

A change that only applies in one camera state, such as NTSC or PAL, gets one module per state, each starting with a `when` record and the same `choice` name.

## A feature the camera doesn't have (code)

When there is nothing to change because the camera has no such feature at all, bring it in code: a **code extension**. The kit doesn't need to support the feature; your extension carries all of it, and the card (or the RAM try-out) places it. [FORMAT.md section 3.5](FORMAT.md#35-code-extensions-a-feature-the-camera-doesnt-have) has the rules.

1. **Make the folder.**
   ```sh
   node tools/alext/alext.mjs new my-feature --id yourname.my-feature --kind code --target ILCE-7M4@6.02 --author "Your Name"
   ```
   It writes a code block that does nothing yet (`src/block.S`, already built into `resources/block.bin`), a 4 KiB code alloc for it, a 4 KiB data page, and the records that place and link it.
2. **Find the hook**: a pointer in `appFw.so` that the application calls through at the right moment (a table of functions, a callback), and the function it holds. Your code runs whenever the camera calls it.
3. **Write the code** in `src/block.S` (or C compiled to position-independent code, with the bytes copied into the block). Read link words for everything outside the block; add one link word (a `.quad` and a `ptr`) for each function of the application you call or table you read. End by going on to the replaced function.
4. **Build the bytes** and refresh the hash:
   ```sh
   aarch64-linux-gnu-as my-feature/src/block.S -o block.o
   aarch64-linux-gnu-objcopy -O binary -j .text block.o my-feature/resources/block.bin
   node tools/alext/alext.mjs hash my-feature
   ```
   If the block grows past 4 KiB, raise its alloc (in 4 KiB steps) and keep within the code slot.
5. **Fill in the target file**: `version_txt`, a guard near the hook, the hook's place and its stock pointer, and the replaced function's place for the link word at +0x18.
6. **Check** (`W_CODE` is expected and stays: tell everyone it's code), **build**, run it in an emulator if there is one for your body, **try it in RAM**, then the card.

Code runs unconfined inside the camera application. Keep it small and do the least you can; a crash in your code is a crash of the camera application (take the card out and cold boot to get back to stock). Never write the camera's flash or saved settings from an extension.

## Large tables, and looks the camera has no setting for

A look is a table the camera's image engine uses. Which way to go depends on the table's size and on whether the camera already has a setting that takes one:

| The camera | The table | The way |
|---|---|---|
| has a table you can point at a new one | fits the data slot, beside the rest of the card (on a card that asks for core API 3 or newer: a 33-point table at 16 bits, or 65 points at 8 bits) | a data extension: alloc + pointer swap (`--kind look`) |
| has a table you can point at a new one | larger than the data slot | a code extension that asks the application for memory at run time, makes the full table there from data in its block (a smaller table to interpolate up, or curve points and a matrix), then swaps the pointer |
| has an image-engine stage that takes a table, but no setting that uses it | any size | a code extension that fills and switches that stage itself, hooked where the camera sets up its picture |
| has no stage that can take a table | | not possible in the camera's hardware; code is far too slow to change every frame itself |

A card that uses more than 16 KiB of data needs a camera whose start-up loader is core API 3 or newer; on an older one the camera applies nothing from it ("no file").

## Status and evidence

Set each target's `status` truthfully:

| Status | When |
|---|---|
| `test` | Built and checked on the computer; not run on that camera. Every new target starts here. |
| `emulated` | Passed an emulator of that firmware. |
| `works` | Ran on that camera and firmware and did what it should. `evidence` says who ran it, on which camera and firmware, when, which route (RAM or card), and what was seen. |

A target goes back to `test` whenever you change its records. Built is not tested.

## Sharing it

```sh
node tools/alext/alext.mjs pack my-look
node tools/alext/alext.mjs keygen ~/my-extension.key           # once; keep it private, back it up
node tools/alext/alext.mjs sign yourname.warm-look-1.0.0.alext --key ~/my-extension.key
node tools/alext/alext.mjs verify yourname.warm-look-1.0.0.alext
```

Publish the `.alext` file and your public key (printed by `keygen`) wherever you like. Others add it in the app's Extensions screen and trust your key once. To ask for a listing in the Patch Kit's catalogue, open an issue or pull request on this repository; the maintainers review every listing.

## Credit

- `authors` names you. `licence` is your choice, except that a work based on GPL-3.0-only work stays GPL-3.0-only.
- If any part of it comes from someone else's work (places they found, a table they made, an extension you forked), add a `based_on` entry: what, by whom, a link, its licence and what you changed. `alext fork` does this for you and keeps every entry the original had.
- Keep the README's "How the places were found" and "Credits" sections; they are how others check and build on your work.
