# alext

The command-line tool for Patch Kit extensions (format alext/1): make (a look, a byte change or a code block), check, pack, sign, verify, fork, and build extensions into the source of a bundle, for the card or for a try in RAM, within each camera's slot sizes (`alext slots`). Node.js 22 or newer; no dependencies, nothing fetched.

```sh
node tools/alext/alext.mjs --help
node tools/alext/alext.mjs selftest
```

| File | What |
|---|---|
| `alext.mjs` | the command line |
| `lib.mjs` | reading, checking, signing and building; the reference for [docs/extensions/FORMAT.md](../../docs/extensions/FORMAT.md) |
| `transforms.mjs` | the build-time transforms (`bytes`, `cube`) |
| `zip.mjs` | the `.alext` package writer and its strict reader |
| `selftest.mjs` | the tool's tests, run by `npm run check` in `apps/desktop` |

It also signs and checks the catalogue file the app ships (`alcatalogue/1`, made by `catalogue.py compile`):

```sh
node tools/alext/alext.mjs catalogue-sign apps/desktop/src/generated/catalogue.json --key release.key
node tools/alext/alext.mjs catalogue-verify apps/desktop/src/generated/catalogue.json [--release]
```

The signature goes beside the file as `catalogue.json.sig` (Ed25519 over the file's SHA-256, in a domain of its own, so it
can't stand for an extension's signature or the other way round). The app's core checks it with the same domain and the
same release keys, and a test there holds the two to one test vector. Without a release key's signature the file counts
as unsigned, and the app says so. `--release` passes only a release key's signature (the release build uses it); making the key
and signing a release: [docs/RELEASING.md](../../docs/RELEASING.md).

The slot sizes and the bodies that have a loader are not in the tool: `lib.mjs` reads them from the catalogue
(`catalogue/platform/core_api.json` and each `catalogue/cameras/<MODEL>/<FIRMWARE>/platform.json`), so the tool runs from
this repository.

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).
