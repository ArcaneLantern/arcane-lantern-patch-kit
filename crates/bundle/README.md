# alpk-bundle

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../LICENSE) and [NOTICE](../../NOTICE).

The card file `ALANTERN.BIN` (format ALB1) of the start-up loader, made, signed, read and checked in Rust, so the app
can make a card with no Python on the computer. It is the loader's own tool, [`loader/tools/alb.py`](../../loader/tools/alb.py),
written again, and it is held to that tool byte for byte.

**Status 0.1.0: built and tested on the computer.** It builds the loader test's sources to the same bytes as the loader's
tool, reads them to the same account, and gives the same answer as that tool's check to 1,235 sound and damaged files,
with at least one for every answer the check can give. Given the same source and key, it also made, byte for byte, a
card file that an installed loader 1.8 applies on an A7 IV. The app's core uses it to write the card key into the
loader's libraries; it does not make card files yet.

| Module | What it does |
|---|---|
| `format` | The format's numbers, as [`loader/core/alb_format.h`](../../loader/core/alb_format.h) has them. |
| `key` | The card key: Ed25519 (RFC 8032) through `ed25519-dalek`; the 8 bytes a header names its key by; the signature of a header; a new seed from the system's random numbers; and the key field of the loader's three libraries that take the person's key (the starter of a RAM-only try, the install library, the status library). |
| `build` | A source (the same JSON `alb.py build` reads) and a secret seed to the file's bytes. The same input gives the same bytes. |
| `inspect` | What a file holds, for looking at. It checks nothing. |
| `check` | What a loader will say of a file under its policy: the camera's check (`alb_check` in [`loader/core/alb.c`](../../loader/core/alb.c)) step for step, so a person knows before they walk to the camera. It is not the camera's protection: that is the check in the loader. |

A secret seed is handed in by the caller. This crate never writes, logs or keeps one, and nothing here talks to a camera or
to the network.

## How it is held to the loader

```
loader/core/alb.c  <--  loader/tests/test_alb.py  -->  loader/tools/alb.py  <--  tests/vectors/make_vectors.py  -->  this crate
 (the camera's check)    (sets the two against          (the loader's tool)       (runs the tool, writes alb_1.json)    (tests/reference.rs)
                          each other)
```

`tests/vectors/alb_1.json` is made by running the loader's tool on the sources and the damaged files of the loader's own
format test, and on more: every bundle under every policy, and random damages, half of them with the hashes and the
signature made good again so the damage reaches the inner checks. A case holds a bundle's name and the runs of bytes that
differ from it, so the file stays small. To make it again after a change to the format or to the loader's tool:

```
python -B crates/bundle/tests/vectors/make_vectors.py crates/bundle/tests/vectors/alb_1.json
```

It stops unless the loader's tool gives, for each of the loader test's own cases, the reason that test expects, and unless
every answer of the check has a case.

## Tests

```
cargo test
```

`tests/reference.rs`: the format's numbers and names; public keys and signatures (RFC 8032's test vectors and the tool's
own), and what is refused (a changed bit, the signature's second form, a key that is not a point's one proper spelling);
every source built to the tool's bytes; `inspect` equal to the tool's; the check's answer for every case; no length of a
file and no single changed byte accepted; the key field; sources that are no bundle refused with the reason.

## A command line

`examples/alb.rs` has the verbs of `alb.py` (`keygen`, `pub`, `build`, `inspect`, `check`, `setkey`, `getkey`):

```
cargo run --example alb -- build bundle.json -k my_camera.key -o ALANTERN.BIN
cargo run --example alb -- check ALANTERN.BIN -p <public hex> --policy policy.json
```

A key file holds the secret seed as 64 hex digits and is never printed. Keep it out of any repository (`*.key` is ignored here).

## Next

- The app's Keys and Card bundle screens, and the Setup edition's card step, on this crate.
- A bundle's source made from the catalogue's records for a body.
