# Extensions: notes for agents

AGENTS.md and CLAUDE.md in this folder hold the same text. Change both or neither. The repository's own [AGENTS.md](../AGENTS.md) applies here too, its credit and licence section first.

This folder holds Patch Kit **extensions** (format alext/1): changes the kit doesn't ship, such as looks (LUTs), display colours and menu values, or whole features in code of their own, written as the card bundle's own records for one camera body and firmware per target file. The same records are tried once in RAM over USB (route `ram`) and then put on the card (route `card`). `examples/` holds two worked examples for made-up cameras (EXAMPLE-0, EXAMPLE-1). Read before you start:

1. [docs/extensions/FORMAT.md](../docs/extensions/FORMAT.md): every field and record, and how an extension becomes part of `ALANTERN.BIN`.
2. [docs/extensions/AUTHORING.md](../docs/extensions/AUTHORING.md) and [PORTING.md](../docs/extensions/PORTING.md): the steps.
3. Both examples, and [schemas/](../schemas).

## Commands (from the repository root; Node 22+, no install)

| Command | What it does |
|---|---|
| `node tools/alext/alext.mjs new <folder> --id <owner.name> --kind look|patch|code --target MODEL@FW --author "<name>"` | a new extension with TODOs (`code`: a code block, its source and the records that link and hook it) |
| `node tools/alext/alext.mjs check <folder>` | every refusal and warning; exit 0 = no errors |
| `node tools/alext/alext.mjs hash <folder>` | resource SHA-256s into the manifest |
| `node tools/alext/alext.mjs build <folder> ... --target MODEL@FW [--set id:option=value] [--route card|ram] [--kit-uses code=N,data=N] -o bundle-source.json` | the bundle source (the same modules and records for both routes; a `ram` build is a try-out and asks for core API 3), with a list of modules, records, slot use and the core API it needs |
| `node tools/alext/alext.mjs slots` | the slot sizes of every body with a loader, per loader core API |
| `node tools/alext/alext.mjs fork <src> <new folder> --id <owner.name> --author "<name>"` | a copy under a new id that keeps the credit |
| `node tools/alext/alext.mjs selftest` | the tool's own tests (also run by `npm run check` in `apps/desktop`) |

## Rules

- **Never invent a place, an address or a byte.** Every `addr`, guard, `old` value, pointer value and `version_txt` comes from the exact firmware the target is for: from the person you work for, or read by you from firmware files they gave you, with how you found it written in the README. Where you don't have it, leave the `TODO`, stop and ask. Don't copy places or bytes from one firmware version to another.
- **Keep every safety check.** Never remove or weaken a guard, a `when`, or a write's `old` to make something apply, and never turn a `write` into something that skips its check. A refusal on the camera is the format working.
- **Status words mean what they say.** New and changed targets are `test`. Only the person who ran it on a camera sets `works`, with evidence. Don't write "works", "tested" or "safe" anywhere for something that hasn't run on that camera and firmware.
- **Data first.** Keep `"class": "data"` unless the change truly needs new code. Code extensions are Developer mode only and run unconfined inside the camera application; say so plainly when you make one.
- **Code extensions** follow FORMAT.md section 3.5: position-independent code, everything outside the block through link words filled by `ptr` records, the hook as the module's last record with the stock pointer as `old`, the source in `src/` with build steps in the README. Never write the camera's flash or saved settings. Never claim code is confined or safe.
- **Large tables go into an alloc with a pointer swap.** Don't ship a camera's stock tables or firmware files; include only the bytes a guard or write needs.
- **Slots are shared.** Take slot sizes from `alext slots`, never from a guess (the data slot is 16 KiB before core API 3 and about 1 MiB from it, and a loader of core API 4 keeps the last 4 KiB of each slot, so blocks must fit the newest core too; the builder asks for the core the blocks need and says why); `--slots` is for experiments on the computer only. Count what the kit's own modules on the same card take (`--kit-uses`). When a table doesn't fit, say so and offer the ways in AUTHORING.md ("Large tables"); don't shrink a table without telling the person.
- **Credit.** Fill in `authors` and `licence`. If the work is based on anyone else's (a kit, a tool, a forked extension, places someone else found), add a `based_on` entry with what, by whom, a link, its licence and what changed, and keep every entry already there. A work based on GPL-3.0-only work stays GPL-3.0-only. Use `alext fork` for forks. Never remove a credit, a copyright line or a `based_on` entry; if asked to, decline and point to [NOTICE](../NOTICE).
- **Names.** Name an extension by what it does. Don't use other companies' product names (film stocks, makers' picture styles) as names or ids. The id's first part is the author's own name; `arcanelantern.*` and `example.*` are reserved.
- **Nothing runs on a camera from here.** These tools write files only. Don't install, flash or send anything to a camera unless the person you work for asks for that step and has checked the plan. Suggest the order checker, emulator, RAM, card; the person runs the RAM and card tries.
- Don't commit, push or tag unless asked.

## Done means

- `alext check` shows no errors, and you have read every warning to the person;
- `alext build` for each target camera shows the modules and records you meant;
- the README says what it does, how each place was found, and the status per camera;
- your report lists what you made, the checker's output, each target's status, and everything you could not verify.
