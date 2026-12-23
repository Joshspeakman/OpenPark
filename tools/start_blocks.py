#!/usr/bin/env python3
"""The code blocks the game's start runs, without running it: config/start_blocks.json and the player's own files.

A development build traces the start (tools/trace_startup.py) and keeps, for each block, where it begins and how many bytes
it covers. The build needs those blocks with their bytes. For an executable with a known hash the addresses and lengths are
always the same, so the list holds only them, and this tool reads the bytes from the executable the player owns. How the
list is made and what it holds: docs/PROVENANCE.md.

    start_blocks.py list MAIN.EXE TRACE.JSON [INTRO.EXE TRACE.JSON]    write config/start_blocks.json from fresh traces
    start_blocks.py trace EXE --out TRACE.JSON                         what build_game.py reads (--trace), rebuilt from EXE
    start_blocks.py check EXE TRACE.JSON [EXE TRACE.JSON]              fails unless both are the same, block for block

A block's bytes come from one of three places:
  - the executable's code, as loaded;
  - the DOS host's own interrupt stubs (tools/build_game.py SYNTHETIC), for blocks below the program;
  - "stores": a block the game rewrote before running it again. The game's store instruction writes bytes it carries as an
    operand; the list has where they go, where that operand is and how many bytes there are."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_game import SYNTHETIC  # noqa: E402
from dos import load_image  # noqa: E402

LIST = Path(__file__).resolve().parent.parent / 'config/start_blocks.json'
PER_LINE = 12


class Unknown(Exception):
    """An executable the list doesn't have, or a list that doesn't fit it."""


def code_of(image):
    code, = [o for o in image.objects if o.flags & 4]
    return code.base, bytes(code.data)


def known(exe):
    """The list's entry for this executable, by its hash."""
    blocks = json.loads(LIST.read_text())
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest not in blocks['executables']:
        raise Unknown("This copy's %s isn't one this app knows. It needs GOG's Theme Park with its files unchanged." % Path(exe).name)
    return blocks['executables'][digest]


def rebuild(entry, base, data):
    """{address: [hex bytes, ...]} as trace_startup.py reports it ("variants"), from the list and the loaded code."""
    def read(at, n, code):
        if base <= at and at + n <= base + len(code):
            return code[at - base:at - base + n]
        for host, stub in SYNTHETIC.items():
            if host <= at and at + n <= host + len(stub):
                return stub[at - host:at - host + n]
        raise Unknown('start_blocks.json: no code at 0x%x (%d bytes)' % (at, n))
    out = {}
    for at, n in entry['blocks']:
        out.setdefault(str(at), set()).add(read(at, n, data).hex())
    for s in entry['stores']:
        code = bytearray(data)
        code[s['to'] - base:s['to'] - base + s['bytes']] = read(s['from'], s['bytes'], data)
        out.setdefault(str(s['block']), set()).add(read(s['block'], s['length'], bytes(code)).hex())
    return {k: sorted(v) for k, v in out.items()}


def differences(entry, base, data, trace):
    """Lines saying where the rebuilt blocks and a trace's differ; none when they are the same."""
    ours = rebuild(entry, base, data)
    theirs = {k: sorted(v) for k, v in trace['variants'].items()}
    return ['0x%x: %s' % (k, 'not in the list' if str(k) not in ours else 'not in the trace' if str(k) not in theirs else 'other bytes')
            for k in sorted({int(k) for k in (*ours, *theirs)}) if ours.get(str(k)) != theirs.get(str(k))]


def store_of(at, seen, base, data, ran):
    """The rule for a block whose traced bytes aren't the executable's: the one instruction the start ran, in the 256 bytes
    from the block on, that stores a 32-bit operand equal to the block's new first four bytes through a register."""
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32, x86
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    found = []
    for k in range(at - base, min(at - base + 256, len(data) - 8)):          # (MAIN.EXE's: 81 bytes on, in the same function)
        i = next(md.disasm(data[k:k + 16], base + k, 1), None) if any(b <= base + k < b + n for b, n in ran) else None
        if i is None or i.mnemonic != 'mov' or len(i.operands) != 2 or i.operands[0].type != x86.X86_OP_MEM or i.imm_size != 4 or i.operands[0].size != 4:
            continue
        if i.disp_size or data[k + i.imm_offset:k + i.imm_offset + 4] != seen[:4] or len(seen) < 4:
            continue
        if data[at - base + 4:at - base + len(seen)] == seen[4:]:
            found.append({'block': at, 'length': len(seen), 'to': at, 'from': i.address + i.imm_offset, 'bytes': 4})
    # a prefixed instruction also decodes from its second byte on: the same operand
    found = list({s['from']: s for s in found}.values())
    if len(found) != 1:
        raise Unknown('0x%x: traced bytes that are neither the executable\'s nor one store\'s (%d candidates)' % (at, len(found)))
    return found[0]


def make(exe, trace):
    base, data = code_of(load_image(exe))
    entry = {'file': Path(exe).name, 'blocks': [], 'stores': []}
    ran = [(int(k), len(v) // 2) for k, seen in trace['variants'].items() for v in seen]
    for at, seen in sorted((int(k), sorted(v)) for k, v in trace['variants'].items()):
        for b in map(bytes.fromhex, seen):
            try:
                same = rebuild({'blocks': [(at, len(b))], 'stores': []}, base, data)[str(at)] == [b.hex()]
            except Unknown:
                same = False
            if same:
                entry['blocks'].append([at, len(b)])
            else:
                entry['stores'].append(store_of(at, b, base, data, ran))
    return entry


def write(entries):
    lines = ['{', ' "about": "The code blocks the start of each executable runs: [address as loaded, length in bytes]. No bytes of the game: '
             'tools/start_blocks.py reads them from the player\'s copy. How this is made: docs/PROVENANCE.md.",', ' "executables": {']
    for n, (digest, e) in enumerate(entries.items()):
        rows = [', '.join(json.dumps(b, separators=(',', ':')) for b in e['blocks'][k:k + PER_LINE]) for k in range(0, len(e['blocks']), PER_LINE)]
        lines += ['  "%s": {' % digest, '   "file": "%s",' % e['file'], '   "stores": %s,' % json.dumps(e['stores']), '   "blocks": [',
                  ',\n'.join('    ' + r for r in rows), '   ]', '  }' + (',' if n + 1 < len(entries) else '')]
    LIST.write_text('\n'.join(lines + [' }', '}']) + '\n')


def pairs(items):
    if len(items) % 2:
        sys.exit('start_blocks.py: give each executable with its trace')
    return [(Path(items[k]), json.loads(Path(items[k + 1]).read_text())) for k in range(0, len(items), 2)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('list', 'trace', 'check'))
    ap.add_argument('files', nargs='+')
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    try:
        if a.what == 'list':
            write({hashlib.sha256(exe.read_bytes()).hexdigest(): make(exe, trace) for exe, trace in pairs(a.files)})
        elif a.what == 'trace':
            entry = known(a.files[0])
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(json.dumps({'variants': rebuild(entry, *code_of(load_image(a.files[0])))}) + '\n')
        else:
            bad = 0
            for exe, trace in pairs(a.files):
                d = differences(known(exe), *code_of(load_image(exe)), trace)
                bad += len(d)
                print('%s: %d blocks, %d differences%s' % (exe.name, len(trace['variants']), len(d), ': ' + '; '.join(d[:6]) if d else ''))
            if bad:
                sys.exit("config/start_blocks.json doesn't match the trace: tools/start_blocks.py list makes it again")
    except Unknown as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
