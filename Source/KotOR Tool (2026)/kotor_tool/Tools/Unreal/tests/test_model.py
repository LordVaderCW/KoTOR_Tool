import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"KotorFX"/"Content"/"Python"))
from kotor_fx_model import read_model, rotate

BASE = '''newmodel rain
node dummy rain
 parent NULL
 position 1 2 3
endnode
node emitter Rain
 parent rain
 orientation 1 0 0 3.141592653589793
 texture rain_tex
 birthrate 100
 lifeexp 1
 mystery 17 99
endnode
donemodel rain
'''


class ModelTests(unittest.TestCase):
    def parse(self,text):
        with tempfile.TemporaryDirectory(prefix="KotorFX-parser-") as tmp:
            path=Path(tmp)/"model.mdl"
            path.write_text(text)
            before=hashlib.sha256(path.read_bytes()).digest()
            result=read_model(path)
            self.assertEqual(before,hashlib.sha256(path.read_bytes()).digest())
            return result

    def test_duplicate_root_and_unknown_fields(self):
        nodes,warnings=self.parse(BASE)
        self.assertEqual(nodes[0]["position"],[1,2,3])
        self.assertEqual(nodes[0]["properties"]["mystery"],["17","99"])
        self.assertAlmostEqual(rotate(nodes[0]["rotation"],[0,0,1])[2],-1)

    def test_unsafe_texture(self):
        with self.assertRaises(ValueError): self.parse(BASE.replace('rain_tex','../secret'))

    def test_nonfinite(self):
        for value in ['nan','inf','1e99']:
            with self.assertRaises(ValueError): self.parse(BASE.replace('birthrate 100','birthrate '+value))

    def test_cycle(self):
        with self.assertRaises(ValueError): self.parse(BASE.replace('parent NULL','parent Rain'))

    def test_ambiguous(self):
        with self.assertRaises(ValueError): self.parse(BASE.replace('newmodel rain','node dummy rain\nendnode\nnewmodel rain'))

    def test_truncation(self):
        with self.assertRaises(ValueError): self.parse(BASE.rsplit('endnode',1)[0])

    def test_no_emitters(self):
        with self.assertRaises(ValueError): self.parse(BASE.replace('node emitter','node dummy'))

    def test_animations_reported(self):
        nodes,warnings=self.parse(BASE.replace('donemodel rain','newanim test rain'))
        self.assertTrue(warnings)


if __name__ == '__main__': unittest.main()
