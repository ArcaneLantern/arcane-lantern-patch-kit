# Sony-PMCA-RE's login constants (packed at release)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../../../LICENSE) and [NOTICE](../../../../../NOTICE).

The camera's service mode opens only after a login. The engine computes it the way
[Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) by ma1co (MIT licence) does, and reads the values it needs at run
time from that project's `pmca/usb/constants.py` (`crates/engine/src/keys.rs`). None of them is in this repository.

The release build fetches that file and the project's licence at the commit named in [pin.json](pin.json), checks each
file's SHA-256, and packs both into the installer next to this README (`scripts/fetch-login-keys.mjs`, run by
`.github/workflows/desktop-build.yml`). A build without them, such as a local one, runs everything that needs no camera
session and says that the file is missing; a developer can point `alpk-dev` at any kit's copy with `--pmca-constants`.

To fetch them for a local build of the app (in `apps/desktop`):

```
node scripts/fetch-login-keys.mjs
```
