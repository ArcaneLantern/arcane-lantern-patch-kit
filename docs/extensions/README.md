# Extensions

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).

Extensions let anyone add a change the Patch Kit doesn't ship (a look from a `.cube`, a display colour, a menu value, or a whole feature in code of its own), try it once in RAM over USB, and build it into their own `ALANTERN.BIN`, next to the kit's features. An extension is written as the card's own records, per camera body and firmware, so the camera checks it exactly like everything else on the card: stock bytes are checked before anything is written, and anything wrong means nothing is applied.

| Page | For |
|---|---|
| [FORMAT.md](FORMAT.md) | the format alext/1: files, fields, records, transforms, packing, signing, how the card is built |
| [AUTHORING.md](AUTHORING.md) | making one, from an idea to a signed `.alext`: a look, a byte change, a feature in code, large tables |
| [PORTING.md](PORTING.md) | moving one to another camera or firmware, bringing in work from other tools, forks, and asking an AI to help |
| [../../extensions/AGENTS.md](../../extensions/AGENTS.md) | the rules for AI agents working on extensions |
| [../../extensions/examples/](../../extensions/examples) | two worked examples for made-up cameras |
| [../../schemas/](../../schemas) | JSON schemas for editors |
| [../../tools/alext/](../../tools/alext) | the command-line tool: `new`, `check`, `hash`, `build`, `slots`, `pack`, `keygen`, `sign`, `verify`, `fork`, `selftest` |

**Status:** the format and the tool are written and tested on the computer. The app's Extensions screen is a demo screen, no extension has run on a camera yet, and the RAM try-out and the 1 MiB data slot need core API 3 or later of the start-up loader, which has run on a camera (version 1.8 on an A7 IV, with a try-out card the app built from the catalogue, 16 December 2026) ([FORMAT.md section 6.1](FORMAT.md#61-routes-try-it-in-ram-then-put-it-on-the-card)).
