# Disable SD card speed-class gate (`cardspeed-off`)

Disables the SD card media-rate inhibit checks in `appFw.so` so high-bitrate movie recording modes stay selectable even when the inserted SD card does not pass the camera's speed-class check.

## How it works

In `appFw.so`, `mpr::GetMovieRecStatus` passes its bitmask into a 14-instruction mapper (`inhibit_map`):

1. Bit `0x400` indicates an unavailable mode/setting and returns `1`.
2. Bits `0x800`–`0x8000` indicate insufficient SD card transfer speed and return `2`–`6`.

The recipe patches `inhibit_map + 8` to `mov w0, #0; ret` (preserving the `0x400 -> 1` branch at `+0x00..+0x08` while clearing all card-speed returns to `0`), and `nop`s the `ldrb w0, [x21, #0xc]; cmp w0, #0; csel w0, wzr, w6, ne` guard in both the Slot 1 and Slot 2 `GetMovieRecStatus` wrappers so `during_media_writing_inhibit_by_system_and_media_rate` also follows the `inhibit_map` return value instead of latching `w6`.

## Hardware & emulation status

- **OFFLINE-EMULATED ONLY — not yet tested on physical hardware** via this `alpk` card/RAM bundle.
- Tested in Unicorn across all 16 covered firmwares (`ILME-FX2/1.01`, `ILCE-7CM2/2.01`, `ILCE-7M4/6.02`, `ILCE-7SM3/5.01`, `ZV-E1/2.02`, `ILCE-7RM5/4.00`, `ILCE-6700/2.00`, `ILME-FX3/7.02`, `ILME-FX30/6.01`, `ZV-E10M2/1.02`, `ILCE-1/4.00`, `ILCE-1M2/4.00`, `ILCE-7CR/2.01`, `ILCE-9M3/4.00`, `ILME-FX3A/2.02`, `ILME-FX6/6.02`).

## Attribution

Based on community cardspeed-bypass research (`cs-step` / `cardspeed_off_*`) adapted into self-verifying `appFw.so` recipes by Arcane Lantern and Maximapple (`NOTICE` §7).
