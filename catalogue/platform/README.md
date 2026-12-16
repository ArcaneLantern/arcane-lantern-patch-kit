# Platform: a body's facts for the start-up loader

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).

`recipe.py` writes `cameras/<MODEL>/<FIRMWARE>/platform.json`: everything the start-up loader ([loader/](../../loader/README.md))
needs to know about one camera body and firmware. Its first lines say what each fact is and how it is found.

- **`facts`** are read out of the camera's own files (`im.elf`, `libMWF.so`, `libsencore.so`, `appFw.so`) and read again at every
  check that has the files. Nobody types them.
- **`inputs`** are the facts no file holds: the camera application's process id, the card driver's device nodes, and the
  coprocessor's ranges, write windows and saved areas. They are kept by hand, and each says where it was seen. The recipe refuses a
  window that could reach an area the camera saves to its settings backup.
- **A body nobody has read yet** has `"pid": null`, no markers and no windows. `loader/build.py` then makes the RAM-only route
  only (no installed gate, no hook, no install library): the starter hands the camera application's process id to the RAM-only
  gate, and the report of that one try lists the id, the card-driver nodes and how `/etc` is mounted, which is what the missing
  inputs are.
- **A body whose coprocessor is not read yet** has `"coprocessor": null`. Its loader's writer then has no window and an empty
  read range, pool and av-cam window: it reads and writes nothing of the coprocessor, and `catalogue.py card` makes no coprocessor
  or av-cam record for it. Every body but the A7 IV is so today (`loader/DESIGN.md` 27).
- **The app offers a body's loader** only when that body's build has passed the whole emulation on its own files, which
  `loader/bodies/<MODEL>/<FW>/expected_*.json` records (`loader/RULES.md` section 5). A `platform.json` alone offers nothing.

```
python catalogue/tools/catalogue.py firmware MODEL/FW --firmware <extracted update> --extracted-as <name> \
    --file im.elf --file libMWF.so --file libsencore.so --file appFw.so
python catalogue/platform/recipe.py build MODEL/FW --firmware <extracted update> --inputs inputs.json
python catalogue/tools/catalogue.py check --firmware-root <folder of extracted updates>
```

`core_api.json` is the one fact here that is not about a body: what a loader of each core interface lends a card's modules
inside the camera application (its two slots, in bytes). The slots are the loader core's own, so the sizes are the same on
every body that has a loader. `loader/build.py` stops unless every row agrees with the loader's source, and
`catalogue.py slots`, `tools/alext` and the app take the sizes from this file, so a size is written in one place.

**A `platform.json` is not a loader that works.** It lets `loader/build.py` build one for that body. Before that loader is
installed anywhere it has to pass the whole emulation on that body's own files and a RAM-only run on a camera
([loader/RULES.md](../../loader/RULES.md), section 5). Never write an input you have not read on a camera or in its files.
