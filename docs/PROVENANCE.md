# Method and reference provenance

Read from the author's private [LLM-Decomp-Guides](https://github.com/Joshspeakman/LLM-Decomp-Guides):
README, general working practices, Dungeon Siege 1 overview and chapters 02
(recompiler), 03 (Win32), 04 (graphics), 09 (verification), 12 (pitfalls), and the
Dungeon Siege 2 springboard. Applied its survey-first method, original-vs-native
differential testing, scratch-only outputs, and explicit limits on claims.

Existing ports reviewed read-only:

- Freedom Force: executable analysis/lifting, the CPU context and flags, test
  harness, background/muted runs, and overlay architecture. `prove_native.py`
  and the build import its lifter and include its runtime headers. Since
  2026-10-19 (issue #8) the six files used are vendored unchanged in
  `vendor/freedom-force-recomp/recomp/` (both projects are the author's own);
  `config/reference.json` pins the source commit and their hashes, checked
  before every use (`flow_targets.py`, imported lazily by `lift.py`, was missing
  from the pins and is now included). All game hooks and overrides are empty in this
  proof; the lifter's game-specific command-line build is not invoked.
  The DOS adapter now also reuses only its generic instruction emitters. It
  replaces collection/dispatch, segment accesses, DOS boundaries and string
  handling; no Win32 service implementation or game hook is imported into the
  native product. Python bytecode writes into reference directories are disabled.
- Delta Force: Watcom conventions, code discovery, self-modifying renderer
  treatment, paletted/software framebuffer handling, and platform-service reuse.
  Those findings are leads for Theme Park, not proof that it has the same engine.
- Brutal Half-Life: bounded routine/startup proofs, original-data preservation,
  explicit unsupported behavior and honest milestone acceptance criteria.

LE parsing is newly written here using the structures and constants documented
by [Open Watcom's exeflat.h](https://github.com/open-watcom/open-watcom-v2/blob/master/bld/watcom/h/exeflat.h).
That reference is downloaded only under ignored `work/reference/`. No game code
or original assets are included in project sources. Synthetic parser fixtures
are constructed by the tests.

The owned package and three executable identities are in `config/inputs.json`.
Unpacking archive data does not run the package's installation scripts. The
bundled DOSBox configuration was read as evidence of the shipped platform;
neither DOSBox nor the GOG launcher was launched.

## The list of the start's code blocks (`config/start_blocks.json`)

The translation keeps the extents of the code blocks the game's start runs. A
source build finds them by running the start in Unicorn, the development
oracle (`tools/trace_startup.py`). The downloaded app carries no emulator, so it
has a list of where those blocks are.

How it is made: the development build runs MAIN.EXE for its first 8,000,000
blocks (title, menu, a first park) and INTRO.EXE for its first 30,000,000, and
notes the address and the length of every block that ran. `tools/start_blocks.py
list` writes those two numbers for each block under the executable's SHA-256.
They are measurements of the running game; nothing in the list comes from
Unicorn's source, and it holds no bytes of the game.

Setup reads the bytes at those addresses from the player's own files. Two kinds
of block aren't in the executable as it is on disk:

- Five blocks of MAIN.EXE's trace are this project's own interrupt stub
  (`SYNTHETIC` in `tools/build_game.py`).
- One block of MAIN.EXE changes while it runs. The start-up code at 0x17dfc9
  allocates its buffers the first time and then stores a jump over itself, so
  that it does it only once. The jump's four bytes are the operand of that store
  instruction. The list says where the operand is and where it is written, and
  setup copies it from the player's file.

An executable with another hash is refused. `tools/start_blocks.py check`
compares the rebuilt blocks with fresh traces; `tests/check_macos.sh --park`,
`tests/test_start_blocks.py` and `tools/make_dropin.sh` run it.

## Where a block ends (`tools/build_game.py`, `block_end`)

The game's timer counts code blocks, and the checks compare those counts with
the development oracle's. Blocks the traces have keep their traced extents. The
rest are cut by the rules below, which come from the traces: MAIN.EXE's 3,640
blocks and INTRO.EXE's 809 (this project's own interrupt stub left out). Each
rule was counted both ways, blocks that end at such an instruction and blocks
that run past one. `tools/measure_blocks.py` counts them again.

| Instruction | MAIN.EXE ends / runs past | INTRO.EXE ends / runs past |
|---|---|---|
| Transfer of control: jumps, loops, CALL, RET, RETF, IRET, INT | 3,545 / 0 | 758 / 0 |
| Repeated string instruction (REP MOVS, STOS, SCAS) | 40 / 0 | 12 / 0 |
| Load of DS or ES (MOV, POP) | 52 / 0 | 37 / 0 |
| STI | 2 / 0 | 1 / 0 |
| The one instruction after STI, where nothing else ended the block | 1 | 1 |
| For comparison: a string instruction without REP | 0 / 560 | 0 / 38 |
| For comparison: load of FS or GS (POP, LFS) | 0 / 10 | 0 / 6 |
| For comparison: CLI | 0 / 1 | none ran |

What the traces don't have:

- **INT1, INT3, INTO, HLT, UD2, far CALL and JMP** count as transfers of control
  because the translated C hands over to the target or stops there.
- **LDS, LES, LSS, MOV and POP to SS, POPFD, REP LODS and REP CMPS** are in code
  the traces don't reach. `measure_blocks.py probe` runs a few bytes of its own
  through the oracle and watches, from outside, where the block ends: after each
  of these it does, and after LFS, a load of FS and CLI it doesn't.
- **REP INS** ends a block in that probe too. The rules leave it out: the game has
  one (0x187eee, which reads the palette back), and its block counts as one
  instead of two.
- **The longest block** is this project's own limit, 256 instructions. The longest
  run in either executable is 210, so no block of the game is cut by it; it keeps
  data mistaken for code from becoming one huge block. In a sound driver's image,
  where a block starts at every byte, the limit is 64.

The first version of these rules (2026-10-16) called them QEMU/Unicorn's and had
limits of 512 instructions and about 4 KiB; the repository doesn't record where
they came from. On 2026-12-23 every rule was measured as above, without looking
at the oracle's source, and the two limits were replaced. The translated C of
both executables came out byte for byte the same.

Additional primary references and synthetic host choices are recorded in
[DOS-CONTRACT.md](DOS-CONTRACT.md). The optional mouse extension is treated as
unavailable, not as successful hardware emulation. No external implementation
source was copied for DOS services, memory allocation, VGA presentation or input.
