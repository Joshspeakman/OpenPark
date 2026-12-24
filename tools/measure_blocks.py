#!/usr/bin/env python3
"""Development only (not in the downloaded app): the measurements behind the block rules of tools/build_game.py block_end.

    measure_blocks.py EXE TRACE.JSON [EXE TRACE.JSON]    what the traced blocks end with, and what they run past
    measure_blocks.py probe                              where the development oracle ends a block around one instruction

The oracle is watched from outside, by the addresses and lengths of the blocks it reports. The probe is for instructions
the game has in code no trace reached; its bytes are this file's own. Fails when a measurement and a rule disagree.
docs/PROVENANCE.md, "Where a block ends", has the results."""
import collections
import json
import sys
from pathlib import Path

from capstone import CS_ARCH_X86, CS_MODE_32, Cs

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_game import SYNTHETIC, block_end  # noqa: E402

# Also counted, because they are close to a rule and don't end a block.
NEAR = ('cli', 'cld', 'std', 'in', 'out', 'lfs', 'lgs', 'pushfd', 'popal')
STRINGS = ('movs', 'stos', 'lods', 'scas', 'cmps', 'insb', 'insw', 'insd', 'outs')
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True


def label(i):
    """What an instruction is counted as, or None: every one a rule ends a block at, and its near misses."""
    words = i.mnemonic.split()
    rule = block_end(i)
    if rule == 'repeat':
        return 'rep ' + words[-1][:4]
    if words[-1][:4] in STRINGS:
        return 'one ' + words[-1][:4]
    if i.mnemonic in ('mov', 'pop') and i.operands and i.op_str.split(',')[0] in ('ds', 'es', 'ss', 'fs', 'gs'):
        return '%s %s' % (i.mnemonic, i.op_str.split(',')[0])
    if rule == 'transfer' and i.mnemonic[0] == 'j' and i.mnemonic != 'jmp':
        return 'jcc'
    return i.mnemonic if rule or i.mnemonic in NEAR else None


def measure(variants):
    """Over {address: [hex bytes, ...]}: ends and passes by label, the blocks that disagree with block_end, the longest."""
    ends, passes, against, longest = collections.Counter(), collections.Counter(), [], (0, 0)
    blocks = [(int(k), list(md.disasm(bytes.fromhex(v), int(k)))) for k, seen in variants.items() for v in seen]
    after = {b[-1].address + b[-1].size for _, b in blocks if b[-1].mnemonic == 'sti'}
    for at, b in blocks:
        longest = max(longest, (len(b), sum(i.size for i in b)))
        for i in b[:-1]:
            passes[label(i)] += 1
            if block_end(i):
                against.append('0x%x runs past %s %s' % (at, i.mnemonic, i.op_str))
        if block_end(b[-1]):
            ends[label(b[-1])] += 1
        elif at in after and len(b) == 1:               # (the one instruction after STI is a block of its own)
            ends['the instruction after sti'] += 1
        else:
            against.append('0x%x ends at %s %s' % (at, b[-1].mnemonic, b[-1].op_str))
    return ends, passes, against, longest


# name: bytes; whether the rules say that a block ends there. AT, FAR: where the probe's code and a far pointer are.
AT, FAR, STACK = 0x10000, 0x11000, 0x12000
_FAR = FAR.to_bytes(4, 'little')
PROBES = {'nop': '90', 'mov es, ax': '8ec0', 'mov ds, ax': '8ed8', 'mov ss, ax': '8ed0', 'mov fs, ax': '8ee0', 'pop ss': '5017',
          'lds edx, [m]': 'c515' + _FAR.hex(), 'les edx, [m]': 'c415' + _FAR.hex(), 'lss esp, [m]': '0fb225' + _FAR.hex(),
          'lfs edx, [m]': '0fb415' + _FAR.hex(), 'sti': 'fb', 'cli': 'fa', 'popfd': '9d', 'rep movsb': 'f3a4',
          'rep lodsb': 'f3ac', 'repe cmpsb': 'f3a6', 'movsb': 'a4'}


def probe(code):
    """True when the oracle ends the block after the instruction(s), False when it runs on to the next ones."""
    from unicorn import UC_HOOK_BLOCK
    from dos import GDT, descriptor
    from trace_startup import Original
    m = Original()
    m.write(GDT, bytes(8) + descriptor(0, access=0x9a) + descriptor(0))
    m.segments({'cs': 8, 'ds': 16, 'es': 16, 'ss': 16, 'fs': 16, 'gs': 16})
    m.write(AT, b'\x90' + code + b'\x90\x90\xeb\xfe')   # nop, the instruction, nop, nop, a jump to itself
    m.write(FAR, STACK.to_bytes(4, 'little') + (16).to_bytes(2, 'little'))
    m.write(STACK - 64, (0x202).to_bytes(4, 'little'))
    for name, value in (('esp', STACK - 64), ('eax', 16), ('ecx', 1), ('esi', STACK + 256), ('edi', STACK + 512), ('eflags', 0x202)):
        m.set(name, value)
    seen = []
    m.uc.hook_add(UC_HOOK_BLOCK, lambda uc, pc, size, _: seen.append((pc, size)))
    m.uc.emu_start(AT, 0, count=8)
    return seen[0] == (AT, 1 + len(code))


def main():
    a, bad = sys.argv[1:], []
    if a == ['probe']:
        for name, code in PROBES.items():
            code = bytes.fromhex(code)
            got, rule = probe(code), bool(block_end(list(md.disasm(code, AT))[-1]))
            print('%-14s %s' % (name, 'ends a block' if got else 'runs on'))
            bad += [name + ': the oracle and block_end differ'] if got != rule else []
    elif a and len(a) % 2 == 0:
        for exe, trace in zip(a[::2], a[1::2]):
            variants = {k: v for k, v in json.loads(Path(trace).read_text())['variants'].items() if int(k) & ~0xff not in {s & ~0xff for s in SYNTHETIC}}
            ends, passes, against, longest = measure(variants)
            print('%s: %d blocks of the game, the longest %d instructions (%d bytes)' % (Path(exe).name, sum(ends.values()) + sum('ends at' in x for x in against), *longest))
            for k in sorted({*ends, *passes} - {None}):
                print('  %-26s ends %5d  runs past %5d' % (k, ends[k], passes[k]))
            bad += against
    else:
        sys.exit(__doc__)
    if bad:
        sys.exit('\n'.join(bad))


if __name__ == '__main__':
    main()
