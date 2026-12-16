# Recording frame colour (example)

An example of a **byte change** extension in the alext/1 format, ported to a second body. It targets **EXAMPLE-0** and **EXAMPLE-1**, cameras that don't exist, so its places and bytes are made up and no real camera will ever take it. Copy it as a starting point; don't install it.

What it shows:

- an option whose bytes differ per choice, kept in each target's `values` table;
- a module that is left out for one choice (`"if": { "option": "colour", "not": "red" }`), so "Red" leaves the camera as it is;
- a **port**: `EXAMPLE-1_2.00.json` is the same change found again in another firmware. The places moved; the stock bytes did not. Every byte in it was read from that firmware, never copied across;
- **when records with a choice**: on EXAMPLE-1 one module is for a camera set to NTSC and one for PAL. The camera applies the one whose `when` bytes it finds and skips the other. Both write the same place, which the builder allows only because they are alternatives of one choice.

## Status

| Camera | Firmware | Status | Evidence |
|---|---|---|---|
| EXAMPLE-0 | 1.00 | Test: made-up body; checked and built by `alext selftest` only | |
| EXAMPLE-1 | 2.00 | Test: made-up body; checked and built by `alext selftest` only | |

## How the places were found

They weren't: both bodies are made up. In a real extension this section says, for each target, which firmware file holds each place, how it was found (and how it was found again on the other body), and how the stock bytes were read.

## Credits

Arcane Lantern (https://github.com/ArcaneLantern). GPL-3.0-only, see LICENSE.
