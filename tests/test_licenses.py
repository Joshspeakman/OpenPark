"""platform/setup/licenses.py: the release check of the licence texts, on a made-up app (no toolkit, no game)."""
import io
import json
import shutil
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'platform/setup'))
import licenses

MACHO = b'\xcf\xfa\xed\xfe'


class Licenses(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.here = self.tmp / 'licenses'
        shutil.copytree(ROOT / 'platform/setup/licenses', self.here)
        spec = json.loads((self.here / 'components.json').read_text())
        self.spec = spec
        self.addCleanup(setattr, licenses, 'HERE', licenses.HERE)
        licenses.HERE = str(self.here)
        self.app = self.tmp / 'Theme Park.app'
        self.setup = self.app / 'Contents/Resources/setup'
        (self.setup / 'openpark/tools').mkdir(parents=True)
        (self.app / 'Contents/Info.plist').write_text('plist')
        self.toolkit = {'llvm/bin/clang-23': MACHO + b'Unknown frame descriptor', 'python/bin/python3.12': MACHO + b'OpenSSL 3.5 SQLite format 3 expat_2.9',
                        'python/lib/python3.12/site-packages/capstone/lib/libcapstone.dylib': MACHO + b'cs_disasm_iter',
                        'python/lib/python3.12/site-packages/pip/__init__.py': b'',
                        'python/lib/python3.12/site-packages/pip-26.2.2.dist-info/licenses/LICENSE.txt': b'pip licence ' * 30}
        self.build()

    def save(self):
        (self.here / 'components.json').write_text(json.dumps(self.spec))

    def build(self, wheel=None):
        with tarfile.open(self.setup / 'toolkit.tar.xz', 'w:xz') as t:
            for name, data in self.toolkit.items():
                m = tarfile.TarInfo(name)
                m.size = len(data)
                t.addfile(m, io.BytesIO(data))
        if wheel:
            with zipfile.ZipFile(self.setup / wheel, 'w') as z:
                z.writestr('lib/x.dylib', MACHO)
        licenses.collect(str(self.app), str(ROOT / 'LICENSE'))

    def problems(self):
        return licenses.check(str(self.app))

    def test_complete(self):
        self.assertEqual(self.problems(), [])
        folder = self.app / 'Contents/Resources/Licenses'
        self.assertIn('Capstone', (folder / 'Licenses.txt').read_text())
        self.assertIn('pip licence', (folder / 'pip.txt').read_text())

    def test_every_text_is_needed(self):
        folder = self.app / 'Contents/Resources/Licenses'
        names = [t for c in self.spec['components'] for t in c['texts']] + ['Licenses.txt']
        self.assertGreater(len(names), 15)
        for name in names:
            with self.subTest(name):
                data = (folder / name).read_bytes()
                (folder / name).unlink()
                self.assertTrue(any(name in p for p in self.problems()), name)
                (folder / name).write_bytes(b'')
                self.assertTrue(any(name in p for p in self.problems()), name)
                (folder / name).write_bytes(data)

    def test_something_new_is_shipped(self):
        self.build(wheel='numpy-2.1.3-cp312-cp312-macosx_14_0_arm64.whl')
        self.assertTrue(any('numpy' in p for p in self.problems()))

    def test_a_library_built_in(self):
        self.toolkit['python/bin/python3.12'] += b'tcl_library'
        self.build()
        self.assertTrue(any('Tcl/Tk' in p for p in self.problems()))

    def test_listed_but_not_shipped(self):
        del self.toolkit['python/lib/python3.12/site-packages/capstone/lib/libcapstone.dylib']
        self.build()
        self.assertTrue(any('Capstone' in p for p in self.problems()))

    def test_gpl_would_need_its_source(self):
        self.spec['components'][-1]['license'] = 'GPL-2.0-only'
        self.save()
        self.build()
        self.assertTrue(any('source would have to go with it' in p for p in self.problems()))

    def test_no_emulator(self):
        tool = self.setup / 'openpark/tools/dos.py'
        tool.write_text('# compared with Unicorn in development\n')
        self.assertEqual(self.problems(), [])
        tool.write_text('def run():\n    import unicorn\n')
        self.assertIn('emulator code: app:Resources/setup/openpark/tools/dos.py', self.problems())
        tool.unlink()
        for name, data in (('python/lib/python3.12/site-packages/unicorn/__init__.py', b''), ('python/lib/libhelper.dylib', MACHO + b'uc_emu_start'),
                           ('llvm/bin/qemu-img', b''), ('python/lib/libother.dylib', MACHO + b'QEMU TCG CPU')):
            with self.subTest(name):
                self.toolkit[name] = data
                self.build()
                self.assertIn('emulator code: toolkit:' + name, self.problems())
                del self.toolkit[name]
        self.build(wheel='unicorn-2.1.4-cp37-abi3-macosx_11_0_arm64.whl')
        self.assertTrue(any(p.startswith('emulator code: wheel:unicorn') for p in self.problems()))


if __name__ == '__main__':
    unittest.main()
