# Extensions

Patch Kit extensions in the alext/1 format. See [docs/extensions](../docs/extensions/README.md) for the format, how to make one and how to port one.

- `examples/example.slide-look`: a look from a `.cube` (an alloc and a pointer swap, an option that changes a transform setting).
- `examples/example.rec-frame-colour`: a byte change with per-choice bytes, ported to a second body, with NTSC / PAL alternatives.

A feature in code starts from `node tools/alext/alext.mjs new <folder> --kind code ...` (see [AUTHORING.md](../docs/extensions/AUTHORING.md#a-feature-the-camera-doesnt-have-code)).

Both examples target made-up cameras (EXAMPLE-0, EXAMPLE-1), so no real camera will take them. Check them with:

```sh
node tools/alext/alext.mjs check extensions/examples/example.slide-look
node tools/alext/alext.mjs build extensions/examples/example.slide-look extensions/examples/example.rec-frame-colour --target EXAMPLE-0@1.00 --target EXAMPLE-1@2.00
```

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).
