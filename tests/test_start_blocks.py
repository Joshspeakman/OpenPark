"""tools/start_blocks.py: the start's code blocks rebuilt from the player's executable are the traced ones, block for block."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
try:
    import start_blocks as sb
except ImportError as e:                      # (Capstone: requirements.txt)
    raise unittest.SkipTest(str(e))

GAME = ROOT / 'work/extracted/payload/Contents/Resources/game/GAME'
BASE = 0x110000
# nop; ret; then: mov dword ptr [eax], 0x00000009e9 (the bytes a jump over the block needs)
CODE = bytes.fromhex('6800100000' 'c3' '90' 'c700e9090000' 'c3') + bytes(32)
ENTRY = {'blocks': [[0xf010, 5], [BASE, 5], [BASE, 6], [BASE + 7, 7]], 'stores': [{'block': BASE, 'length': 5, 'to': BASE, 'from': BASE + 9, 'bytes': 4}]}
TRACE = {'variants': {str(0xf010): ['0fa90fa107'], str(BASE): ['6800100000', '6800100000c3', 'e909000000'], str(BASE + 7): ['c700e9090000c3']}}


class MadeUp(unittest.TestCase):
    def test_same(self):
        self.assertEqual(sb.differences(ENTRY, BASE, CODE, TRACE), [])

    def test_the_store_is_found(self):
        ran = [(int(k), len(v) // 2) for k, seen in TRACE['variants'].items() for v in seen]
        self.assertEqual(sb.store_of(BASE, bytes.fromhex('e909000000'), BASE, CODE, ran), ENTRY['stores'][0])
        with self.assertRaises(sb.Unknown):                                  # bytes nothing in the code writes
            sb.store_of(BASE, bytes.fromhex('e908000000'), BASE, CODE, ran)
        with self.assertRaises(sb.Unknown):                                  # a store the start didn't run
            sb.store_of(BASE, bytes.fromhex('e909000000'), BASE, CODE, [(BASE, 5)])

    def test_a_block_outside_the_code(self):
        with self.assertRaises(sb.Unknown):
            sb.rebuild({'blocks': [[BASE + len(CODE) - 2, 5]], 'stores': []}, BASE, CODE)

    def test_an_unknown_executable_is_refused(self):
        with self.assertRaisesRegex(sb.Unknown, "test_start_blocks.py isn't one this app knows"):
            sb.known(__file__)


class List(unittest.TestCase):
    def test_only_addresses_and_lengths(self):
        """The list in the repo and the app: numbers, two hashes and two file names."""
        spec = json.loads(sb.LIST.read_text())
        pins = {v['sha256'] for v in json.loads((ROOT / 'config/inputs.json').read_text())['executables'].values()}
        self.assertEqual(set(spec), {'about', 'executables'})
        self.assertEqual({e['file'] for e in spec['executables'].values()}, {'MAIN.EXE', 'INTRO.EXE'})
        self.assertLessEqual(set(spec['executables']), pins)
        for e in spec['executables'].values():
            self.assertEqual(set(e), {'file', 'blocks', 'stores'})
            self.assertTrue(all(len(b) == 2 and all(type(n) is int for n in b) for b in e['blocks']))
            self.assertTrue(all(set(s) == {'block', 'length', 'to', 'from', 'bytes'} and all(type(n) is int for n in s.values()) for s in e['stores']))


class Real(unittest.TestCase):
    """The owned executables against this tree's own traces (skipped without them)."""
    def fits(self, name, trace):
        exe, path = GAME / name, ROOT / 'work' / trace / 'trace.json'
        if not exe.exists() or not path.exists():
            self.skipTest('no %s or no trace of it here' % name)
        traced = json.loads(path.read_text())
        if traced.get('quantum') != 1000:
            self.skipTest('%s is not the first-park trace' % path)
        entry, (base, data) = sb.known(exe), sb.code_of(sb.load_image(exe))
        differ = lambda e, d: sb.differences(e, base, d, traced)
        self.assertEqual(differ(entry, data), [])
        at, n = next(b for b in entry['blocks'] if b[0] >= base and b[1] > 4)
        k = entry['blocks'].index([at, n])
        for change in ([at + 1, n], [at, n - 1], [at, n + 1]):               # one address, one length
            other = copy.deepcopy(entry)
            other['blocks'][k] = change
            self.assertTrue(differ(other, data), change)
        other = copy.deepcopy(entry)                                         # one block left out
        del other['blocks'][k]
        self.assertTrue(differ(other, data))
        changed = bytearray(data)                                            # one byte of the executable
        changed[at - base] ^= 1
        self.assertTrue(differ(entry, bytes(changed)))
        for s in entry['stores']:                                            # one byte of what the game stores over its own code
            changed = bytearray(data)
            changed[s['from'] - base] ^= 1
            self.assertIn('0x%x: other bytes' % s['block'], differ(entry, bytes(changed)))

    def test_main(self):
        self.fits('MAIN.EXE', 'check-startup')

    def test_intro(self):
        self.fits('INTRO.EXE', 'intro-trace')


class BlockRules(unittest.TestCase):
    """tools/build_game.py block_end, where a block nobody traced ends, against the measurements (tools/measure_blocks.py)."""
    def test_a_rule_that_does_not_fit_is_named(self):
        import measure_blocks as mb
        # nop, mov es, ax | nop, jmp $; then one block that runs past the load and one that ends at a nop
        self.assertEqual(mb.measure({'4096': ['908ec0'], '4099': ['90ebfe']})[2], [])
        self.assertEqual(mb.measure({'4096': ['908ec090ebfe']})[2], ['0x1000 runs past mov es, eax'])
        self.assertEqual(mb.measure({'4096': ['9090']})[2], ['0x1000 ends at nop '])

    def test_probe(self):
        try:
            import unicorn  # noqa: F401 (the development oracle)
        except ImportError as e:
            self.skipTest(str(e))
        import measure_blocks as mb
        for name, code in mb.PROBES.items():
            code = bytes.fromhex(code)
            self.assertEqual(mb.probe(code), bool(mb.block_end(list(mb.md.disasm(code, mb.AT))[-1])), name)

    def test_traces(self):
        import measure_blocks as mb
        for trace in ('check-startup', 'intro-trace'):
            path = ROOT / 'work' / trace / 'trace.json'
            if not path.exists():
                self.skipTest('no trace here')
            variants = {k: v for k, v in json.loads(path.read_text())['variants'].items() if int(k) >= BASE}
            self.assertEqual(mb.measure(variants)[2], [])


if __name__ == '__main__':
    unittest.main()
