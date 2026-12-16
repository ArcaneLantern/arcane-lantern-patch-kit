# Slide film look (example)

An example of a **look** extension in the alext/1 format: a 3D LUT (`resources/slide.cube`) that the card applies at every start. It targets **EXAMPLE-0**, a camera that doesn't exist, so its places and bytes are made up and no real camera will ever take it. Copy it as a starting point; don't install it.

What it shows:

- a `.cube` resource, turned into a camera table at build time by the `cube` transform (17 points per side, 8-bit: 14,739 bytes, which fits the 16 KiB data slot);
- an option (Strength: Soft / Full) that changes a transform setting;
- an **alloc**: the new table goes into the data slot, so no stock table bytes are needed, and the builder decides where in the slot it goes;
- a **pointer swap**: one 8-byte pointer moves from the camera's table to the new one. The pointer's old value is checked first, so a camera in another state is left alone;
- a **guard** that refuses any other firmware before anything is written.

## Status

| Camera | Firmware | Status | Evidence |
|---|---|---|---|
| EXAMPLE-0 | 1.00 | Test: a made-up body; checked and built by `alext selftest` only | |

## How the places were found

They weren't: EXAMPLE-0 is made up. In a real extension this section says, for every guard, write and pointer, which firmware file holds the place, how it was found, and how the stock bytes were read. See [docs/extensions/PORTING.md](../../../docs/extensions/PORTING.md).

## Remaking the .cube

```sh
node tools/make_cube.mjs > resources/slide.cube
node ../../../tools/alext/alext.mjs hash .
```

## Credits

Arcane Lantern (https://github.com/ArcaneLantern). GPL-3.0-only, see LICENSE.
