# Firmware files, and finding a recipe's places

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

Every catalogue feature, every start-up loader build and every emulation here is checked against **the camera's own files**: the
programs and libraries inside Sony's firmware update for that body and version. This page says how to get those files, how the
catalogue names them, and how to find a recipe's places in a body or firmware the catalogue does not have yet.

## Sony's files stay Sony's

The repository holds **none** of Sony's files. A catalogue record keeps only what a change needs: a place, the few stock bytes it
checks there, and the new bytes. Everything else is read from your own copy of the update, every time a recipe or check runs. Never
commit a firmware file, a part of one, or a dump from a camera.

## Getting the files

1. **Download the update** for the body and version from Sony's own support site (the Windows or macOS updater). The version must be
   the one the catalogue names: `catalogue/cameras/<MODEL>/<FW>/`, and the version line the camera reports (`version_txt` in
   `platform.json`).
2. **Extract it.** We use [fwtool.py](https://github.com/ma1co/fwtool.py) by ma1co, which unpacks Sony's updaters into the folder
   layout the catalogue's paths follow: the update's parts as numbered folders, and inside the partition image each flash
   partition as a folder, for example `0700_part_image/dev/nflasha15/lib/appFw.so`. Any other tool that gives the same bytes works
   too: the catalogue checks each file by its SHA-256, not by how it was made.
3. **Keep each extracted update in a folder of its own**, named as the body's `firmware.toml` says (`extracted_as`, for example
   `a7iv_602`), all under one folder. That folder is the `--firmware-root` of the checks below.

## How the catalogue names them

`catalogue/cameras/<MODEL>/<FW>/firmware.toml` lists every file the catalogue reads for that body and version: its path inside the
extracted update, its size and its SHA-256. `catalogue.py firmware` writes it from your extracted update; nobody types it.

```
python catalogue/tools/catalogue.py firmware MODEL/FW --firmware <extracted update> --extracted-as <name> --file appFw.so
python catalogue/tools/catalogue.py check --firmware-root <folder of extracted updates>
```

`check` alone proves the catalogue agrees with itself. With `--firmware-root` it also checks every file against `firmware.toml` and
makes every camera's feature files again from their recipes and the files: a hand edit, or a firmware that is not the one named, is
caught there.

The files most features and the loader read:

| File | What it is |
|---|---|
| `appFw.so` | The camera application's main library: menus, settings, recording. Most records are places in it. |
| `im.elf` | The camera application's program. The loader's stub goes in its zero tail. |
| `libMWF.so`, `libsencore.so` | The libraries the loader finds the application's own calls through (`catalogue/platform/`). |
| the coprocessor's program and the av-cam image | Where a record in the `cp` or `avcam` space points (A7 IV only today: `platform.json`'s `coprocessor`). |

The emulation (`loader/emu/`) and `loader/tests/` also need the body's main initrd, unpacked into WSL: [loader/emu/README.md](../loader/emu/README.md).

## Finding a recipe's places in another body or firmware

A record says **where** (a file and an address in it), **what must be there** (the stock bytes, guards) and **what to write**. The
recipe reads the stock bytes back from your file each time it runs and refuses a place that does not hold them. So a wrong place is
never written: it is refused at `build`. Finding the places for a new body is the work; the recipe then proves them.

The way that works for most features:

1. **Start from a body where the feature runs.** Its inputs (`catalogue/cameras/<MODEL>/<FW>/<feature>.json`, the `inputs` part)
   give each place, its stock bytes and its new bytes. Read the code around each place in that body's file, with a disassembler such
   as [rizin](https://rizin.re) or [Ghidra](https://ghidra-sre.org), until you know what the function does and why the change works.
2. **Find the same function in the other body's file.**
   - By name, where the library exports one (`appFw.so`'s dynamic symbols): the most reliable way.
   - By the text it uses: a menu string, a log message, a setting's name. Find the string, then the code that loads its address.
   - By its code: search for the function's bytes with the parts that depend on where things are masked out. On AArch64 those are
     mainly the 21-bit page offset of `ADRP`, the 12-bit offset of the `ADD` or `LDR` after it, and the 26-bit offset of `BL` and `B`.
     Sony's bodies of one generation share most of their code, so a function often matches with only those parts different.
3. **Check what you found the way the first body works:** the same instructions around the place, the same callers, the same values.
   Where a body differs (another menu, another table), the feature's README says so; follow it or leave the body out.
4. **Write the inputs and build.** For a feature made with the shared records recipe, `catalogue/tools/import_design.py` turns a
   design into inputs; then `python catalogue/features/<feature>/recipe.py build MODEL/FW --firmware <update> --inputs inputs.json`.
   The recipe refuses until every place holds its stock bytes.
5. **Emulate it.** `python -B loader/tests/test_records.py MODEL/FW --firmware <update>` applies the body's card with the loader's own
   interpreter and holds every byte it changes to the records. `python -B loader/emu/emu.py MODEL/FW --firmware <update>` runs the
   whole start-up loader with the card on that body's files ([loader/emu/README.md](../loader/emu/README.md)).
6. **Then a camera, by its owner's choice:** a RAM-only try from the app (nothing is written to the camera's storage; a battery pull
   puts it back), and a report. Only a run record from a camera makes a feature `works` there ([catalogue/README.md](../catalogue/README.md#status)).

Some places were found with Arcane Lantern's research tools, which are not in this repository. The records do not depend on them:
each place is proved by its stock bytes in the camera's own file, so anyone with the update can check it, and port it the way above.

**Never write a place you have not read in the camera's own file**, and never guess stock bytes. A record that cannot be checked
against a file (the coprocessor's RAM, the av-cam image) keeps the bytes a camera run recorded and says where they came from.
