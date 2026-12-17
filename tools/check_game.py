#!/usr/bin/env python3
"""Play Super Don Quix-Ote through Snes9x libretro using ordinary pad input.

The checker observes WRAM, video and sound. It never patches the game or
writes to emulated RAM. A build with a matching WLA symbol file is required.
"""

import argparse
from contextlib import ExitStack
import csv
import ctypes as c
from functools import lru_cache
from itertools import groupby
import os
from pathlib import Path
import struct
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
NAME = 'SuperDonQuixOte'
PAD, SYSTEM_RAM = 1, 2
B, Y, SELECT, START, UP, DOWN, LEFT, RIGHT, A = range(9)
ATTRACT, TITLE, PLAY, DEATH, CONTINUE, VICTORY, OVER = range(7)
ARCADE, ASSIST, EXPERT = range(3)
IDS = {'U': 1, 'D': 2, 'L': 3, 'R': 4, 'B': 5}
KEYS = {'U': UP, 'D': DOWN, 'L': LEFT, 'R': RIGHT, 'B': A}


def read_symbols(path):
    """WLA emits absolute WRAM labels as bbbb:7exxxx or bbbb:7fxxxx."""
    symbols = {}
    for line in path.read_text().splitlines():
        if line[4:7] in (':7e', ':7f'):
            addr, name = line.split()[:2]
            symbols[name] = int(addr.split(':')[1], 16) - 0x7e0000
    return symbols


def read_moves():
    with (ROOT / 'data/moves.csv').open(encoding='utf-8', newline='') as f:
        rooms = [list(g) for _, g in groupby(csv.DictReader(f), key=lambda r: r['name'])]
    if len(rooms) != 23 or sum(map(len, rooms)) != 156:
        raise ValueError('Expected 23 rooms and 156 prompts')
    return rooms


@lru_cache(None)
def icon(move):
    """Compare against the source art, independently of the ROM's OAM selection."""
    import cp_sprites as art
    turns = {'U': 0, 'R': 1, 'D': 2, 'L': 3}
    tile = np.asarray(art.sword() if move == 'B' else art.arrow(turns[move]))
    palette = np.frombuffer(art.palettes(), '<u2')[:16][tile]
    return ((palette & 31) << 11) | ((palette & 992) << 1) | (palette >> 10)


@lru_cache(None)
def digit(ch):
    import cp_sprites as art
    tile = np.asarray(art.letter(art.FONT[ch]))
    palette = np.frombuffer(art.palettes(), '<u2').reshape(-1, 16)[art.IVORY][tile]
    return ((palette & 31) << 11) | ((palette & 992) << 1) | (palette >> 10)


class GameInfo(c.Structure):
    _fields_ = [('path', c.c_char_p), ('data', c.c_void_p), ('size', c.c_size_t), ('meta', c.c_char_p)]


class Console:
    def __init__(self, core_path, path, symbols, video_file=None, audio_file=None):
        self.symbols = symbols
        self.tick_count = 0
        self.frame = None
        self.peak = self.samples = 0
        self.pad = ()
        self.callbacks = []
        self.video_file = video_file
        self.audio_file = audio_file
        core = self.core = c.CDLL(str(core_path.resolve()))
        ptr, ui, size = c.c_void_p, c.c_uint, c.c_size_t

        def register(name, fn, *types):
            callback = c.CFUNCTYPE(*types)(fn)
            self.callbacks.append(callback)
            getattr(core, 'retro_set_' + name)(callback)

        def environment(cmd, data):
            if cmd == 10:  # RETRO_ENVIRONMENT_SET_PIXEL_FORMAT
                return c.c_uint.from_address(data).value == 2  # RGB565
            return cmd in (11, 18, 35, 36)

        register('environment', environment, c.c_bool, ui, ptr)
        register('video_refresh', self.video, None, ptr, ui, ui, size)
        register('audio_sample', lambda l, r: None, None, c.c_int16, c.c_int16)
        register('audio_sample_batch', self.audio, size, ptr, size)
        register('input_poll', lambda: None, None)
        register('input_state', lambda p, d, i, b: int(p == 0 and d == PAD and b in self.pad),
                 c.c_int16, ui, ui, ui, ui)
        rom = path.read_bytes()
        checksum = sum(rom) & 0xffff
        if struct.unpack_from('<HH', rom, 0xffdc) != (checksum ^ 0xffff, checksum):
            raise AssertionError('Invalid HiROM checksum')
        core.retro_init()
        self.buf = c.create_string_buffer(rom)
        info = GameInfo(os.fsencode(path.resolve()), c.addressof(self.buf), len(rom), None)
        core.retro_load_game.restype = c.c_bool
        if not core.retro_load_game(c.byref(info)):
            core.retro_deinit()
            raise RuntimeError('Snes9x failed to load ROM')
        self.pal = bool(core.retro_get_region())
        core.retro_get_memory_data.restype = ptr
        core.retro_get_memory_size.restype = size
        addr = core.retro_get_memory_data(SYSTEM_RAM)
        if not addr or core.retro_get_memory_size(SYSTEM_RAM) < 0x20000:
            self.close()
            raise RuntimeError('Snes9x did not expose WRAM')
        self.ram = (c.c_ubyte * 0x20000).from_address(addr)
        core.retro_set_controller_port_device(0, PAD)
        core.retro_set_controller_port_device(1, 0)

    def video(self, data, width, height, pitch):
        if data:
            pixels = (c.c_uint16 * (height * pitch // 2)).from_address(data)
            self.frame = np.ctypeslib.as_array(pixels).reshape(height, -1)[:, :width].copy()

    def audio(self, data, n):
        if n:
            samples = np.ctypeslib.as_array((c.c_int16 * (n * 2)).from_address(data))
            self.peak = max(self.peak, abs(int(samples.min())), int(samples.max()))
            if self.audio_file:
                self.audio_file.write(samples.astype('<i2', copy=False).tobytes())
            self.samples += n
        return n

    def close(self):
        self.core.retro_unload_game()
        self.core.retro_deinit()

    def word(self, name):
        return struct.unpack_from('<H', self.ram, self.symbols[name])[0]

    def require(self, condition, message):
        if not condition:
            fields = ('cpState', 'cpDifficulty', 'cpRoom', 'cpCue', 'cpMeter', 'cpClock',
                      'cpScore', 'cpLives', 'cpPaused', 'cpFlash', 'cpBonus', 'cpTimer',
                      'GLOBAL.currentChapter', 'GLOBAL.currentFrame')
            details = ' '.join(f'{k}={self.word(k)}' for k in fields if k in self.symbols)
            raise AssertionError(f'Tick {self.tick_count} — {message}\n{details}')

    def tick(self, *pad):
        self.pad = pad
        self.core.retro_run()
        self.tick_count += 1
        if self.video_file:
            if self.frame is None:
                self.video_file.write(bytes(256 * 224 * 2))
            else:
                self.video_file.write(self.frame.astype('<u2', copy=False).tobytes())

    def idle(self, ticks):
        for _ in range(ticks):
            self.tick()

    def tap(self, button):
        self.tick(button)
        self.idle(5)

    def wait(self, limit=240, **fields):
        for _ in range(limit):
            if all(self.word(k) == v for k, v in fields.items()):
                return
            self.tick()
        self.require(False, f'Timed out waiting for {fields}')

    def boot(self):
        self.idle(100)
        self.require(self.frame is not None and self.frame.shape == (224, 256),
                     'Expected 256x224 output')
        self.require(self.word('cpState') == ATTRACT, 'Expected the opening movie')
        self.require(self.word('GLOBAL.currentFrame') > 0, 'Opening movie failed to start')

    def title(self):
        self.tap(START)
        self.wait(cpState=TITLE, cpDifficulty=ASSIST)
        self.idle((275 if self.pal else 330) if self.video_file else 30)

    def start(self, difficulty):
        self.title()
        for _ in range((difficulty - ASSIST) % 3):
            self.tap(SELECT)
        self.wait(cpDifficulty=difficulty)
        self.tap(START)
        self.wait(cpState=PLAY, cpRoom=1, cpLives=3, cpScore=0)
        self.idle(24)

    def cue(self, room, move):
        for _ in range(3600):
            state = self.word('cpState')
            self.require(state == PLAY, f'Expected room {room} cue {move}')
            if self.word('cpCue'):
                break
            self.tick()
        self.require(self.word('cpRoom') == room and self.word('cpCue') == IDS[move],
                     f'Expected room {room} cue {move}')
        # Allow the OAM DMA and PPU to catch up with the game logic.
        self.idle(6)
        self.require(self.word('cpCue') == IDS[move], 'Prompt disappeared early')
        expected = icon(move)
        left = 128 - expected.shape[1] // 2
        area = self.frame[2:26, left:left + expected.shape[1]] & 0xffdf
        if self.word('cpDifficulty') == EXPERT:
            self.require(not np.array_equal(area, expected), 'Expert mode exposed a cue')
        else:
            self.require(np.array_equal(area, expected), f'Incorrect visible cue {move}')

        self.check_header()

    def check_header(self):
        score = f"{self.word('cpScore') * 50:06d}"
        room = f"{self.word('cpRoom'):02d}"
        for text, x, y in ((score, 194, 16), (room, 50, 6)):
            area = self.frame[y:y + 8, x:x + 8*len(text)] & 0xffdf
            expected = np.hstack([digit(ch) for ch in text])
            self.require(np.array_equal(area, expected), f'Expected visible HUD digits {text}')

    def hit(self, button, bonus=False):
        self.tap(button)
        self.require(self.word('cpState') == PLAY and self.word('cpCue') == 0,
                     f'Button {button} did not clear the cue')
        self.require(self.word('cpFlash') > 0, 'Missing feedback on correct input')
        self.require(bool(self.word('cpBonus')) == bonus, 'Wrong bonus indicator')


def check_pad(g):
    first = g.word('GLOBAL.currentFrame')
    g.idle(50 if g.pal else 60)
    g.require(g.word('GLOBAL.currentFrame') - first in (14, 15), 'Unexpected MSU cadence')
    g.title()
    for mode in (EXPERT, ARCADE, ASSIST):
        g.tap(SELECT)
        g.wait(cpDifficulty=mode, cpState=TITLE)
    g.tap(START)
    g.wait(cpState=PLAY, cpRoom=1, cpLives=3)
    g.cue(1, 'R')
    g.tap(START)
    g.wait(cpPaused=1)
    frozen = g.word('GLOBAL.currentFrame'), g.word('cpMeter')
    g.idle(75)
    g.require(frozen == (g.word('GLOBAL.currentFrame'), g.word('cpMeter')), 'Pause failed')
    g.tap(START)
    g.wait(cpPaused=0, cpCue=IDS['R'])
    g.tap(LEFT)
    g.require(g.word('cpState') == PLAY and g.word('cpScore') == 0, 'Assist punished a wrong input')
    g.hit(RIGHT)
    g.wait(cpScore=3)
    g.tap(START)
    g.wait(cpPaused=1)
    g.tap(SELECT)
    g.wait(cpState=TITLE)
    g.require(g.peak > 500, 'Silent gameplay')


def check_retries(g):
    g.start(ARCADE)
    g.cue(1, 'R')
    g.hit(RIGHT)
    g.wait(cpScore=3)
    g.cue(1, 'R')
    g.tap(LEFT)
    g.wait(cpState=DEATH, cpCue=IDS['R'], cpLives=2, limit=10)
    g.wait(cpState=PLAY, cpRoom=1, limit=1000)
    g.cue(1, 'R')
    g.hit(RIGHT)
    g.require(g.word('cpScore') == 3, 'Repeated prompt changed the score')
    g.cue(1, 'R')
    g.wait(cpState=DEATH, cpCue=IDS['R'], cpLives=1)
    g.wait(cpState=PLAY, cpRoom=1, limit=1000)
    g.cue(1, 'R')
    g.tap(A)
    g.wait(cpState=CONTINUE, limit=1000)
    g.idle(24)
    g.tap(START)
    g.wait(cpState=PLAY, cpRoom=1, cpLives=3)
    for lives in (2, 1, 0):
        g.cue(1, 'R')
        g.tap(LEFT)
        g.wait(cpState=DEATH, cpLives=lives)
        g.wait(cpState=PLAY if lives else CONTINUE, limit=1000)
    g.idle(24)
    g.tap(B)
    g.wait(cpState=OVER)
    g.idle(24)
    g.tap(START)
    g.wait(cpState=TITLE)


def check_expert(g):
    g.start(EXPERT)
    g.cue(1, 'R')
    g.tap(LEFT)
    g.wait(cpState=DEATH, cpCue=IDS['R'], cpLives=2, limit=10)


def play(g, *, alternate=False, record=False):
    rooms = read_moves()
    g.start(ASSIST if alternate or record else ARCADE)
    points = count = secrets = 0
    for number, room in enumerate(rooms, 1):
        for move in room:
            g.cue(number, move['input'])
            hidden = move['alternate'] if alternate else ''
            button = KEYS[hidden or move['input']]
            if record:
                g.idle(23)
            elif button == A and count % 2:
                button = B
            g.hit(button, bool(hidden))
            secrets += bool(hidden)
            count += 1
            points += int(move['score']) + (10000 if hidden else 0)
            actual = g.word('cpScore') * 50
            g.require(actual in (points, points + int(move['bonus'])),
                      f'{move["name"]} move {move["move"]} expected {points}, got {actual}')
            points += int(move['bonus'])
        if record:
            g.wait(cpRoom=2, limit=1400)
            g.idle(30)
            g.require(g.samples and g.peak > 500, 'Preview is silent')
            print(f'Captured {g.tick_count} RGB565 frames and {g.samples} stereo sample pairs')
            return
    g.wait(cpState=VICTORY, limit=6500)
    expected = 776500 if alternate else 636500
    g.require(points == expected == g.word('cpScore') * 50, f'Expected {expected} points')
    g.require(g.word('cpLives') == 4, 'Did not earn exactly one extra life')
    g.require(secrets == (14 if alternate else 0), 'Incorrect number of secret moves')
    print(f'{len(rooms)} rooms, {count} moves, {secrets} secrets, {points} points')
    g.idle(30)
    g.check_header()
    g.tap(START)
    g.wait(cpState=TITLE)


TESTS = {
    'pad': check_pad,
    'retries': check_retries,
    'expert': check_expert,
    'campaign': play,
    'alternate': lambda g: play(g, alternate=True),
    'preview': lambda g: play(g, record=True),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('core', type=Path, help='Snes9x libretro shared library')
    parser.add_argument('--folder', type=Path, default=ROOT / 'distribution')
    parser.add_argument('--symbols', type=Path, default=ROOT / 'build' / (NAME + '.sym'))
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--only', choices=[key for key in TESTS if key != 'preview'])
    group.add_argument('--record', type=Path, help='Capture room 1 to PREFIX.raw and PREFIX.pcm')
    args = parser.parse_args()
    symbols = read_symbols(args.symbols)
    for name, test in TESTS.items():
        if bool(args.record) != (name == 'preview'):
            continue
        if args.only and name != args.only:
            continue
        with ExitStack() as stack:
            streams = []
            if args.record:
                for suffix in ('.raw', '.pcm'):
                    streams.append(stack.enter_context(Path(str(args.record) + suffix).open('wb')))
            game = Console(args.core, args.folder / (NAME + '.sfc'), symbols, *streams)
            stack.callback(game.close)
            game.boot()
            test(game)
            print(f'PASS {name} ({game.tick_count} frames)', file=sys.stderr, flush=True)


if __name__ == '__main__':
    main()
