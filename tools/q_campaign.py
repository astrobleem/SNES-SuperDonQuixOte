"""Translate the SDQ edit list and observed cues into one bank of QTE records.

Film intervals are zero-based, half-open ranges in the original 29.97 fps
capture. The 3600-frame offset belongs to the DAPHNE player, not the file.
Every retained picture is even-numbered. Round each edge forward to prevent
the last picture of a failed action from bleeding into a successful splice.
"""
import csv
import itertools
import json
from pathlib import Path
import struct
import sys

DATA = Path(__file__).resolve().parents[1] / 'data'
# U, D, L, R, action. B in the measurements means the cabinet's one button.
KEYS = ' UDLRB'
PAD = [0, 0x800, 0x400, 0x200, 0x100, 0x80]
# Frames before observed prompt, then frames following (inclusive).
WINDOWS = [(3, 6), (7, 10), (1, 5)]
ROOMS = 23
ROW = 32
START = 27


def trim(pairs):
    return [(a+(a&1), b+(b&1)) for a,b in pairs]


def frame_at(segments, raw):
    n = 0
    for a, b in segments:
        if a <= raw < b:
            return n + max(0, raw//2 - (a+1)//2)
        n += (b+1)//2 - (a+1)//2
    raise ValueError(f'Cue {raw} was cut out of {segments}')


def schedule():
    with open(DATA / 'moves.csv', encoding='utf8', newline='') as f:
        moves = [(k,list(g)) for k,g in itertools.groupby(csv.DictReader(f), key=lambda r:r['name'])]
    edits = json.loads((DATA / 'edits.json').read_text(encoding='utf8'))
    if len(moves)!=ROOMS or list(edits)!=[k for k, _ in moves]:
        raise ValueError('Movie and cue lists out of order')
    chapters = [[(0,1500)], [(1802,1982)]]
    chapters += [trim(edits[k]['play']) for k,_ in moves]
    chapters += [[(32252,32604)], [(31784,31786)]]
    result = []
    for number, (key, group) in enumerate(moves, 1):
        edit = edits[key]
        death0 = len(chapters)
        chapters.extend([clip] for clip in trim(edit['deaths']))
        frames = sum((b-a)//2 for a,b in chapters[number+1])
        anchors = [frame_at(edit['play'],int(q['frame'])) for q in group]
        active = []
        for i,(m,index) in enumerate(zip(group, edit['miss'], strict=True)):
            if not 0 <= index < len(edit['deaths']) or int(m['move'])!=i+1:
                raise ValueError(f'Invalid miss link in {key}')
            at = anchors[i]
            lo = 0 if not i else (anchors[i-1]+at)//2+1
            hi = frames-2 if i+1==len(group) else (at+anchors[i+1])//2
            windows = [(max(lo,at-left),min(hi,at+right)) for left,right in WINDOWS]
            if any(not (a<=at<=b and 4 <= b-a+1 <= 18) for a,b in windows):
                raise ValueError(f'Bad window {key} {m} {windows}')
            cue = KEYS.index(m['input'])
            alt = KEYS.index(m['alternate'] or ' ')
            active.append(dict(frame=at, windows=windows, cue=cue, alt=alt,
                               points=int(m['score']), miss=death0+index))
        result.append(dict(name=key,frames=frames,bonus=int(group[-1]['bonus']),events=active))
    return chapters, result


def chapters():
    return schedule()[0]


def build(folder):
    clips, rooms = schedule()
    # Rooms are numbered from one. A room record points into the event table.
    binary = bytearray((1+ROOMS)*8)
    meters = {}
    for width in range(1,19):
        meters[width] = len(binary)
        binary.extend((16*k+width-1)//width for k in range(1,width+1))
    if len(binary)&1:
        binary.append(0)
    for i, room in enumerate(rooms,1):
        start = len(binary)
        for move in room['events']:
            data = [move['cue'],PAD[move['cue']],PAD[move['alt']],move['points']//50,move['miss']]
            for a,b in move['windows']:
                data.extend((a,b,meters[b-a+1]))
            binary.extend(struct.pack('<14H4x', *data))
        assert len(binary)-start==ROW*len(room['events'])
        # The last room pays a bonus for each remaining life.
        bonus = room['bonus']//50
        if i==ROOMS:
            bonus //= 4
        struct.pack_into('<4H', binary, i*8, start,len(binary),bonus,room['frames'])
    if len(binary)>65528:
        raise ValueError('QTE data bank overflow')
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'q-records.bin').write_bytes(binary)
    (folder/'campaign.json').write_text(json.dumps(dict(rooms=rooms,clips=clips),indent=2)+'\n')
    print(f'Compiled {len(rooms)} rooms, {sum(len(r["events"]) for r in rooms)} moves, {len(clips)} chapters')


if __name__=='__main__':
    build(Path(sys.argv[1]))
