"""tools/prepare.py takes the game's folder only from a finished extraction: one that stops part way (here a stand-in
extractor that fails after writing the executables) leaves nothing a later run accepts, and the next run extracts
again. The package checks are stood in for; nothing of the real package is needed."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import prepare  # noqa: E402

GAME = 'payload/Contents/Resources/game'


class PrepareTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='tp-prepare-'))
        (self.tmp / 'config').mkdir()
        self.pins = {'package': {'scripts_sha256': 'scripts'}, 'executables': {n: {'size': 3, 'sha256': 'exe'} for n in
                                                                               ('GAME/MAIN.EXE', 'GAME/INTRO.EXE', 'CONFIG/MAIN.EXE')}}
        (self.tmp / 'config/inputs.json').write_text(json.dumps(self.pins))
        self.calls = 0

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def extractor(self, finish):
        def run(cmd, check):                       # tar -xf <scripts> -C <dir> <member>, as prepare.py calls it
            self.calls += 1
            if cmd[0] == 'xar':
                Path(cmd[cmd.index('-C') + 1], 'package.pkg/Scripts').parent.mkdir(parents=True, exist_ok=True)
                Path(cmd[cmd.index('-C') + 1], 'package.pkg/Scripts').write_bytes(b'')
                return
            game = Path(cmd[cmd.index('-C') + 1]) / GAME
            for name in self.pins['executables']:
                (game / name).parent.mkdir(parents=True, exist_ok=True)
                (game / name).write_bytes(b'exe')
            if not finish:
                raise KeyboardInterrupt('stopped part way')
            (game / 'GAME/DATA').mkdir(parents=True, exist_ok=True)
            (game / 'GAME/DATA/LANG.DAT').write_bytes(b'all of it')
        return run

    def prepare(self, finish):
        with mock.patch.object(prepare, 'ROOT', self.tmp), \
             mock.patch.object(prepare, 'which_input', return_value='mac_package'), \
             mock.patch.object(prepare, 'digest', side_effect=lambda p: 'scripts' if p.name == 'Scripts' else 'exe'), \
             mock.patch.object(prepare.shutil, 'which', return_value='/usr/bin/xar'), \
             mock.patch.object(prepare.subprocess, 'run', side_effect=self.extractor(finish)), \
             mock.patch.object(sys, 'argv', ['prepare.py', str(self.tmp / 'package.pkg')]):
            prepare.main()

    def test_a_cut_off_extraction_is_never_the_game(self):
        with self.assertRaises(KeyboardInterrupt):
            self.prepare(finish=False)
        self.assertFalse((self.tmp / 'work/extracted' / GAME).exists())        # nothing a later run would take
        self.prepare(finish=True)                                              # the next run extracts again
        game = self.tmp / 'work/extracted' / GAME
        self.assertEqual((game / 'GAME/DATA/LANG.DAT').read_bytes(), b'all of it')
        self.assertFalse((self.tmp / 'work/extracted.partial').exists())
        n = self.calls
        self.prepare(finish=True)                                              # finished: not extracted again
        self.assertEqual(self.calls, n)

    def test_an_earlier_unfinished_folder_is_replaced(self):
        left = self.tmp / 'work/extracted/payload/Contents'
        left.mkdir(parents=True)
        (left / 'stray.txt').write_text('left from an older run')
        self.prepare(finish=True)
        self.assertFalse((left / 'stray.txt').exists())
        self.assertTrue((self.tmp / 'work/extracted' / GAME / 'GAME/DATA/LANG.DAT').exists())


if __name__ == '__main__':
    unittest.main()
