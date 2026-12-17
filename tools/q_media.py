"""Package frame-accurate SDQ edits with corresponding MSU stereo tracks.

Use zero-based, half-open intervals in the original sdq.m2v file's 30000/1001
timeline, without the framefile's +3600 offset. Each chapter may be a pair
or a list of pairs. Each cut rounds out to the enclosing pair of frames.
"""
from __future__ import annotations

from numbers import Integral
from pathlib import Path
import subprocess

from q_color import FRAME_BYTES, INPUT_COUNT, cache_video
from msu_package import MsuFrame, _write_msu
import numpy as np

NAME = 'SuperDonQuixOte'
TITLE = 'SUPER DON QUIX-OTE   '
PCM_HEADER = b'MSU1' + bytes(4)
FADE = np.arange(88, dtype=np.float32)[:, None] / 87  # 2 ms at 44.1 kHz


def _spans(chapter):
    parts = [chapter] if isinstance(chapter[0], Integral) else chapter
    for a, b in parts:
        if not (isinstance(a, Integral) and isinstance(b, Integral)
                and 0 <= a < b <= INPUT_COUNT):
            raise ValueError(f'Invalid SDQ frame range {a}..{b}')
        yield int(a) // 2, (int(b) + 1) // 2


def frame_count(chapter):
    return sum(b - a for a, b in _spans(chapter))


def samples(frames):
    """Round the absolute 15000/1001 Hz picture clock to a 44100 Hz clock."""
    return (frames * 147147 + 25) // 50


def _frames(path, spans):
    with path.open('rb') as stream:
        for a, b in spans:
            stream.seek(a * FRAME_BYTES)
            for i in range(a, b):
                data = stream.read(FRAME_BYTES)
                if len(data) != FRAME_BYTES:
                    raise ValueError(f'Truncated picture {i} in {path}')
                yield MsuFrame(data[1280:-256], data[:1280], data[-256:])


def _decode(ogg, ffmpeg):
    cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin',
           '-i', str(ogg), '-map', '0:a:0', '-ac', '2', '-ar', '44100',
           '-f', 's16le', 'pipe:1']
    audio = np.frombuffer(subprocess.check_output(cmd), '<i2').reshape(-1, 2)
    # This dump's audio ends about 55 ms before the final video field.
    if abs(len(audio) - samples(INPUT_COUNT // 2)) > 44100:
        raise ValueError(f'Unexpected SDQ audio duration: {len(audio) / 44100:g} seconds')
    return audio


def _write_track(path, spans, audio):
    t = 0
    with path.open('wb') as f:
        f.write(PCM_HEADER)
        for a, b in spans:
            # Round cumulative duration only once at each boundary. Repeated
            # short edits must not accumulate fractional-sample drift.
            count = samples(t + b - a) - samples(t)
            t += b - a
            start = samples(a)
            frames = np.zeros((count, 2), '<i2')
            part = audio[start:start+count]
            frames[:len(part)] = part
            # Both sides of an edit meet at zero. Avoid clicks on retries.
            frames[:len(FADE)] = np.rint(frames[:len(FADE)] * FADE)
            frames[-len(FADE):] = np.rint(frames[-len(FADE):] * FADE[::-1])
            f.write(frames.tobytes())


def package(source, intervals, cache, output, workers=4, ffmpeg='ffmpeg'):
    """Write SuperDonQuixOte.msu and one matching .pcm per chapter."""
    source, output = Path(source), Path(output)
    entries = []
    for chapter in intervals:
        if not chapter:
            raise ValueError('Cannot encode an empty chapter')
        entries.append(tuple(_spans(chapter)))
    if not entries:
        raise ValueError('No chapters supplied')
    path = cache_video(source / 'sdq.m2v', cache, workers, ffmpeg)
    audio = _decode(source / 'sdq.ogg', ffmpeg)
    output.mkdir(exist_ok=True, parents=True)
    chapters = []
    for cid, spans in enumerate(entries):
        count = sum(b - a for a, b in spans)
        _write_track(output / f'{NAME}-{cid}.pcm', spans, audio)
        chapters.append((cid, count, _frames(path, spans), b''))
    _write_msu(output / f'{NAME}.msu', chapters, TITLE, 15, 4)
    print(f'Wrote {len(chapters)} MSU chapters and PCM tracks')
