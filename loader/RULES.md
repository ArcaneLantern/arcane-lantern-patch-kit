# Rules for start-up loaders

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).


These are the owner's rules for any **start-up loader** in this repository: code that is installed on a camera's own storage and runs by
itself when the camera powers on (an "SD boot loader", a preload hook, a boot script, anything of that kind). They apply to every camera
body. This file is this repository's one copy of them; `AGENTS.md` and `CLAUDE.md` point here.

They do not restrict the ordinary kit, which is sent over USB, changes memory only, and is gone after the battery is taken out. The moment
something is meant to survive a power cycle and act on its own, these rules apply to it.

## Why these rules exist

On 2026-11-28 a start-up loader was installed on a camera's flash without being run through the project's emulation. A fault in how it
counted power-ons made it start a copy of itself in every program the camera launched. The camera has restarted in a loop since, and
because it never stays up long enough to reach USB Mass Storage mode, the uninstall cannot be sent to it. One untested change cost a camera.

A kit step that fails leaves a camera that works again after the battery is taken out. A loader that fails can leave a camera that nothing
short of a service centre or a hardware serial adapter can reach. So a loader is held to a different standard: it must be unable to do
harm, and it must be able to remove itself without a computer.

## 1. What a loader may do

This is the complete list. A loader is built so that nothing else can be reached, rather than by checking for forbidden things and
refusing them: a list of things to refuse will always miss one.

- **Read** anything. The owner's public key (section 4) is a file in the loader's folder, written at install over USB like the loader's
  other files; the loader never writes it.
- **Write its own files on the RAM disk** (log, results, marks).
- **Write camera memory** only through the loader's own interpreter, from a signed bundle (section 4), inside the windows compiled into
  the loader, each write with its old-value guard and an undo.
- **Make room for signed code inside the camera application (INJECT)**: the loader's own compiled stub, written into a fixed, unused,
  guarded place of the application's own program, is called once through one fixed, guarded pointer that the application leaves
  unused. It makes the two mappings the bundle's code needs, reports where they are, clears the pointer and ends. Only when the signed
  bundle names those mappings. The stub's text stays where it was written until the next battery pull: removing it while a thread
  could be entering it would be the greater risk.
- **Write the coprocessor's RAM through the loader's own writer**: a routine compiled into the loader (never code from the card), placed
  in the code mapping and called through the same fixed, guarded pointer, calls the camera application's own transfer function, as the
  kit does over USB. It writes only inside coprocessor-RAM windows compiled into the loader, which leave out every area the camera saves
  to its settings backup; each word with its old-value guard and an undo. The bundle gives it data only: places, old and new values.
- **Create and delete its three counter files** (two for Rule B, one for Rule A) on its own flash partition (section 3).
- **Remove itself** (section 3): delete the line or file that makes the camera load it, and after that its own files in its own folder.

The counters and the removal are the only permanent writes a loader ever makes.

## 2. What must be unreachable

The names are from the FX2 1.01 firmware. Other bodies have the same tools and files under the same or similar names; the category is the
rule, the names are examples.

| Category | On the camera | Why |
|---|---|---|
| Format and partition tools | `mkdosfs`, `uc_mkfs.elf`, `pformat.elf`, `edisx.elf`, `ud_fsys_format.elf`, `ud_lerase.elf`, `ud_wbi_drop.elf`, `ud_nor_pformat.elf` | Wipes a partition, the partition table or the boot snapshot |
| Raw block writes | Opening any `/dev/nflasha*`, `/dev/pnflasha*`, `/dev/cnflasha*` or `/dev/mmcb*` for writing | Bypasses every file-level check; `mmcb` is the user's footage |
| Firmware and loader writers | `loader_writer.sh`, `nor_loader_writer.sh`, the `ud_*_firmup.elf` tools, the coprocessor NOR write path | A half-written loader or NOR is the unrecoverable case |
| Boot configuration | `/setting/mode/dmode`, `preload`, `tmode`; `/setting/kemco.txt`; `/setting/sen/smode`; `/setting/updater/*`; `up.sh`, `change_mode.sh`, `ud_send_lsi.elf` | `dmode` set to `0` stops the camera application starting at all; the updater files hold model, region and version |
| Settings backup | `Backup.bin`, `Backup_write`, `NsBkSet.elf`, `bk.elf` | Holds the boot loader's boot-mode value and every camera setting |
| Any other flash file | Everything in `/etc`, `/var`, `/setting`, `/cert`, `/lens`, `/log`, `/cp`, `/system` | Includes the kernel, initrd, certificates and lens data |
| Its own hook and load line, rewritten at boot | Rewriting the hook library or `ld.so.preload` (deleting them for removal is allowed) | A hook that is cut short kills every program the camera starts; install and update are done over USB only, verified by read-back |
| Mounts | Remounting `/usr` or the root read-write; mounting any flash partition; unmounting anything; mounting the card read-write | Opens the read-only system to writes, or corrupts the card under the camera's own reader |
| Kernel and process control | `insmod`, `rmmod`, `reboot`, `poweroff`, `kill`, sysrq, `sysctl`, `/proc/udm/*` (reading `/proc/udm/upm_bootmode` alone is allowed: it has no side effect) | Can stop the camera or change what the kernel does |
| Physical memory | Opening `/dev/mem` other than to map the fixed windows compiled into the loader (on the A7 IV: the av-cam image; the codec's program area and its clock and release registers), and the one transfer buffer (at most 128 KiB, whole 4 KiB pages) the loader's own coprocessor writer has just been given by the camera's memory manager (64-byte aligned, inside that manager's own pool, on the A7 IV 0x430400000-0x4FFFFFFFF, never another reserved area; given back at the end) | Outside those windows are the kernel, the boot loader's data and every device register |
| Running anything from the card outside a verified bundle | Scripts, paths or arguments taken from the card; a program started by a name from the card; anything the bundle's signature does not cover | Only a signed bundle is acted on (section 4) |
| Network and USB | Starting `sshd` or `dhcpd`, changing the USB mode, sending service-mode commands | Opens the camera to others or changes its state |
| More than one helper | Starting a second helper **program**, or a shell at all. The one helper may divide itself, once, into a fixed number of processes of the same program (for example: one that holds the counters and the removal, one that reads the card, one that writes memory), each of which gives up what it does not need. | This is what caused the restart loop |

**Mounting.** A loader needs no mount: its files are on a partition the camera has already mounted, and what it writes goes to the RAM
disk. The only reason to touch the card is to read the bundle file. If that needs a mount, it is read-only and of the card only. Reading
the card's directory straight from the block device, read-only, is preferred, because the camera's own reader has the card open at the
same time.

## 3. Self-removal

A loader must be able to remove itself and return the camera to stock with no computer attached. "Removal" below always means the same
thing: **first** delete the line or file that makes the camera load the loader (on these bodies `/etc/ld.so.preload`), which alone makes
the next start a stock one; **then** delete the loader's own files in its own folder. Nothing else is touched. The first step is a single
operation that is safe from any number of programs at once.

**Rule A: two cold boots in a row with no SD card.** If the camera cold boots or resets twice in a row with no SD card present, the
loader removes itself.

- A cold boot or reset is a start from power-off or a restart. A switch-off and switch-on with the battery in is a suspend and resume on
  these bodies and may not count. The gesture to document for users is: battery out, card out, power on; twice.
- **A card that is present but holds no settings file does not count and must not cause removal.** The loader applies nothing at that
  power-on, the camera runs stock, and the loader stays installed.
- Any power-on with a card present, with or without the file, sets the count back to none. Only an unbroken run of two no-card boots removes.
- At the first no-card boot the loader applies nothing and the camera runs stock.

**Rule B: two boot loops or crashes in a row.** If the camera fails to stay up twice in a row after the loader acted, the loader removes
itself and applies nothing.

- Before its first step at a power-on, the loader notes an attempt in a counter file.
- It clears that note only after the camera application has stayed up (the same process) for one minute after the last step.
- If it starts and finds two uncleared notes, that is two crashes in a row: removal, and no step is run.
- This rule holds whatever the card says. It covers the case where the settings file is present and the plan itself stops the camera.

**Rule C: every doubt ends in removal.** A counter that cannot be read, cannot be written, or holds more than these rules allow is
treated as "two". A wrong count must cost the user a reinstall, never a camera.

**Rule D: one helper per boot, by a claim only one program can win.** The loader decides that it has already run at this boot by
creating a file that must not yet exist, never by comparing clock values, uptimes or counts read at different moments. A fault here must
fail towards removal: if every program wrongly believes it is the first, each one counts once and Rule C removes the loader within the
first two program starts.

**Rule E: nothing is started or applied before Rules A and B have been read.** The checks sit in the one helper that won the claim,
before its first step. The part that is loaded into every program does nothing but try the claim.

**Counters are empty files** that are created and deleted, not numbers that are rewritten. An empty file cannot hold a damaged number.

## 4. The SD card: one signed bundle, never a command

- The card may hold one **bundle file** (the settings file of section 3). The loader acts on it only if its signature verifies against
  the owner's key, whose public half was installed with the loader over USB. Nothing else on the card is read.
- The bundle has a size limit and a fixed format. Anything in it that is not recognised, does not verify, is not for this body and
  firmware, or asks for more than the loader's compiled limits makes the loader behave as if the file were absent: nothing is applied at
  this power-on. It does not cause removal.
- Nothing from the card is ever used as a path or an argument, and no program on the camera is started by a name taken from the card.
- What a bundle may make the loader do is limited to: writes inside the memory windows compiled into the loader, each with its old-value
  guard; writes into the coprocessor-RAM windows compiled into the loader, through the loader's own writer (section 1); and bringing
  signed code into the memory windows.

## 5. Before anything is installed on a camera

1. **The repository's emulation of the loader passes in full**, on the exact files to be installed (checked by SHA-256). If the emulation
   cannot run on the machine at hand, the answer is to make it run, not to skip it.
2. **The storm test ends with exactly one helper.** One ordinary program is started under the camera's own loader with the loader
   installed; one helper may follow, and nothing else.
3. **The broken-claim test ends in removal.** The same files with Rule D deliberately broken (every program wins the claim) must end with
   the load line deleted and no helper left.
4. **Power-on sequences end as Rules A to C say:** card in and out, a card without the file, a plan that kills the camera application, a
   counter that is damaged.
5. **The trace test passes.** Every file opened for writing, every delete, rename, mount and program start during a full run is recorded,
   and anything outside section 1 fails the build.
6. **RAM-only first.** The loader's plan is run from the RAM disk, started over USB, on a real camera before any install.
7. **The owner's explicit go-ahead for this install.** Installing on flash is never done on an earlier or general approval.
   For people installing with the app on their own camera, the owner gives that go-ahead by the rule below (2026-12-14); for the
   maintainers' own cameras and test builds it stays one go-ahead per install.

**Installing with the app (the owner, 2026-12-14).** In his words: *"For anything that hasn't been approved/proven, allow the user
to install the RAM SD bootloader, the user then must mark it as working and provide feedback as working (so we can update the app),
then allow the persistent version to unlock for them once they have done this if possible."* So the app offers Install on a camera
only when all of these hold:

- that body's installed build has passed items 1 to 5 above on its exact files, and the maintainers have published it;
- this camera's own RAM-only try (item 6) read back as worked, matched to this camera by its card key, never by a serial number;
- the person marked the try as working, and gave the link of the report they sent;
- they typed the confirmation the app asks for.

Where a body's installed build cannot exist yet because it needs facts only a camera gives (such as the camera application's process
id or the card's nodes), the first person's report brings them; the installed build is then made, passes items 1 to 5, and is
published, and Install unlocks after that. Nothing here lets the app install a build that has not passed items 1 to 5.

## 6. For anyone, human or AI, changing a loader

- If a task needs something from section 2, or something not in section 1, stop and tell the owner which rule it meets. Do not look for
  a way around it.
- Do not relax a check, a guard, a counter or a test to make something pass. A loader that fails a test is not ready.
- Do not install, update or re-flash a loader on a camera as a side effect of another task.
- Say plainly what has been emulated, what has run on a camera, and what has not. "Built" is not "tested", and "emulated" is not "run".
- A change to these rules is the owner's decision alone.

## 7. Changes

- 2026-12-05, by the owner: sections 1, 2 and 4, for loaders that take a signed bundle from the card. Memory is written by the loader's
  own interpreter from signed lists, in place of pinned step libraries and a compiled list of plans; `/dev/mem` is allowed as windows
  compiled into the loader; three counter files; one helper program in a fixed number of processes. Rules A to E, the removal, section 5
  and section 6 are as they were.
- 2026-12-07, by the owner: sections 1 and 4, INJECT (the loader's own stub makes the two mappings for signed code inside the camera
  application, once, through a fixed unused pointer; its text stays until the next battery pull). Section 2: reading
  `/proc/udm/upm_bootmode` is allowed, to recognise a charging start; nothing under `/proc/udm` is ever written. Everything else is as
  it was.
- 2026-12-10, by the owner: sections 1 and 4, the loader's own coprocessor writer (a compiled routine, called through INJECT's pointer,
  that uses the camera application's own transfer function; coprocessor-RAM windows compiled into the loader, leaving out every area
  saved to the settings backup; the bundle supplies data only). Areas the camera saves stay unreachable (section 2 unchanged).
  Everything else is as it was.
- 2026-12-10, by the owner: section 2, physical memory: besides the compiled windows, the one 4 KiB transfer buffer the loader's own
  coprocessor writer is given by the camera's memory manager may be mapped through `/dev/mem` (64-byte aligned, inside that manager's
  own pool, on the A7 IV 0x430400000-0x4FFFFFFFF, never another reserved area; given back at the end), as the kit does over USB.
  The owner's standing note with it: RAM patches proven temporary (gone after a battery pull) may widen this rule as they need, each
  widening the owner's decision as before. Everything else is as it was.
- 2026-12-11, by the owner: section 2, physical memory: the writer's one transfer buffer may be up to 128 KiB (whole 4 KiB pages, one
  allocation from the camera's memory manager, wholly inside its own pool, mapped alone, given back at the end), so that a check or a
  look reads its lines in one call (version 1.4). Each transfer stays at most 4 KiB. Everything else is as it was.
- 2026-12-14, by the owner: section 5, item 7, for people installing with the app: the go-ahead is his rule "Installing with the
  app" (their own RAM-only try worked, marked working, the report sent, the body's installed build published after items 1 to 5).
  Items 1 to 6 and everything else are as they were.
