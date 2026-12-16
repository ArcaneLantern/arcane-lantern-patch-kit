# The start-up loader's built files

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../../LICENSE) and [NOTICE](../../../../NOTICE).

This folder ships inside the app. It holds, for every body that may have it, the start-up loader's built files and
`loaders.json`, the list of each file's size and SHA-256 that the app checks before it sends a file to a camera.

Nothing here but this README is in the repository: the files are built from source, never committed. CI builds them
(`loader/build_all.py`, which also checks every build against its expected list) and the installer workflow packs them.
To build them for a local build of the app:

```
pip install -r ../../../loader/requirements-build.txt
npm run loader            # in apps/desktop
```

A body is here only when its expected list for the loader's current version is in the repository, which is added once
that body's build has passed the whole emulation ([loader/RULES.md](../../../loader/RULES.md), section 5). The build made
only for the emulation's broken-claim test is never put here.
