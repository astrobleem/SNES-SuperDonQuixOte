"""Check the scene splices and the exact event bank consumed by the SNES."""
from pathlib import Path
import csv
import json
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import q_campaign as q


class Quixote(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clips, cls.rooms = q.schedule()
        cls.edits = json.loads((q.DATA / 'edits.json').read_text())
        with (q.DATA / 'moves.csv').open() as f:
            cls.moves = list(csv.DictReader(f))
        with tempfile.TemporaryDirectory() as d:
            q.build(Path(d))
            cls.data = (Path(d) / 'q-records.bin').read_bytes()

    def test_no_failure_frames_on_main_path(self):
        self.assertEqual(len(self.rooms), 23)
        self.assertEqual(len(self.clips), 137)
        success = set()
        misses = set()
        for room in self.rooms:
            spans = self.edits[room['name']]
            for field, acc in [('play', success), ('deaths', misses)]:
                for a,b in spans[field]:
                    self.assertTrue(0 <= a < b <= 32613)
                    acc.update(range(a,b))
        self.assertFalse(success & misses)
        for i, room in enumerate(self.rooms,2):
            film = [k for a,b in self.clips[i] for k in range(a,b,2)]
            self.assertEqual(len(film), room['frames'])
            self.assertTrue(set(film) <= success)
        for clip in self.clips[27:]:
            self.assertTrue(all(k in misses for a,b in clip for k in range(a,b,2)))

    def test_cue_location(self):
        idx = 0
        for cid, room in enumerate(self.rooms,2):
            film = [k for a,b in self.clips[cid] for k in range(a,b,2)]
            for move in room['events']:
                observation = self.moves[idx]
                self.assertEqual(observation['name'], room['name'])
                self.assertLessEqual(abs(film[move['frame']] - int(observation['frame'])),1)
                self.assertEqual(q.KEYS[move['cue']], observation['input'])
                idx += 1
        self.assertEqual(idx,156)

    def test_bank_links_and_meter(self):
        all_misses = set()
        for number,room in enumerate(self.rooms,1):
            start,end,bonus,length = struct.unpack_from('<4H',self.data,8*number)
            self.assertEqual(end-start,len(room['events'])*32)
            self.assertEqual(length,room['frames'])
            self.assertEqual(bonus*50*(4 if number==23 else 1),room['bonus'])
            prior = [-1]*3
            for addr,move in zip(range(start,end,32),room['events'],strict=True):
                cue, button, secret, points, lost = struct.unpack_from('<5H',self.data,addr)
                self.assertEqual(button,q.PAD[cue])
                self.assertNotEqual(secret,button)
                self.assertEqual(points*50,move['points'])
                all_misses.add(lost)
                for m in range(3):
                    a,b,p = struct.unpack_from('<3H',self.data,addr+10+6*m)
                    self.assertTrue(prior[m] < a <= move['frame'] <= b < length-1)
                    prior[m] = b
                    gauge = self.data[p:p+1+b-a]
                    self.assertEqual(gauge[-1],16)
                    self.assertEqual(list(gauge),sorted(gauge))
                    self.assertGreater(gauge[0],0)
        self.assertEqual(all_misses,set(range(27,len(self.clips))))

    def test_scores(self):
        points = sum(int(m['score']) for m in self.moves)
        bonuses = sum(room['bonus'] for room in self.rooms)
        self.assertEqual(points+bonuses,636500)
        self.assertEqual(points+bonuses+10000*sum(bool(m['alternate']) for m in self.moves),776500)

    def test_assembled_rom(self):
        path = ROOT / 'build/SuperDonQuixOte.sfc'
        self.assertTrue(path.is_file(), 'Run make test to assemble the ROM before testing it')
        rom = path.read_bytes()
        self.assertEqual(rom[0xe0000:0xe0008],b'SDQPLAY1')
        self.assertEqual(rom[0xe0008:0xe0008+len(self.data)],self.data)
        self.assertEqual(rom[0xffc0:0xffd5],b'SUPER DON QUIX-OTE'.ljust(21))
        self.assertEqual(sum(rom)&0xffff,struct.unpack_from('<H',rom,0xffde)[0])


if __name__ == '__main__':
    unittest.main()
