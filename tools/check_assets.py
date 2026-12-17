"""Verify all SDQ video edits, frame pointers, tile maps and soundtrack cuts."""
from __future__ import annotations

import argparse
import hashlib
import mmap
from pathlib import Path
import struct
import tempfile

from build_game import media_folder, read_rom
from q_color import COUNT, FRAME_BYTES, INPUT_COUNT
from q_media import NAME, TITLE, _decode
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def check_cache(source, cache):
    digest = hashlib.sha256()
    for name in ('q_color.py', 'tiledpalettequant.py'):
        digest.update(Path(__file__).with_name(name).read_bytes().replace(b'\r\n', b'\n'))
    with (source / 'sdq.m2v').open('rb') as video:
        while block := video.read(1 << 20):
            digest.update(block)
    if (cache / 'frames.sha256').read_text().strip() != digest.hexdigest():
        raise ValueError('Cache does not match the supplied video and encoder')
    if (cache / 'frames.bin').stat().st_size != COUNT * FRAME_BYTES:
        raise ValueError('Wrong video cache length')


def spans(chapter):
    parts = [chapter] if isinstance(chapter[0], int) else chapter
    for a, b in parts:
        assert 0 <= a < b <= INPUT_COUNT, (a, b)
        yield a // 2, (b + 1) // 2


def timestamp(frame):
    return (frame * 44100 * 1001 + 7500) // 15000


def check_audio(path, cuts, audio):
    data = path.read_bytes()
    assert data[:8] == b'MSU1' + bytes(4), path
    track = np.frombuffer(data, '<i2', offset=8).reshape(-1, 2)
    frame = 0
    ramp = np.linspace(0, 1, 88, dtype=np.float32)[:, None]
    for first, end in cuts:
        start = timestamp(frame)
        frame += end - first
        stop = timestamp(frame)
        expected = np.zeros((stop - start, 2), dtype='<i2')
        pos = timestamp(first)
        source = audio[pos:pos + len(expected)]
        expected[:len(source)] = source
        expected[:88] = np.rint(expected[:88] * ramp)
        expected[-88:] = np.rint(expected[-88:] * ramp[::-1])
        assert np.array_equal(track[start:stop], expected), (path, start, stop)
    assert len(track) == timestamp(frame), path
    return len(data)


def u32(data, p):
    return struct.unpack_from('<I', data, p)[0]


def check_chapters(video, encoded, audio, output, intervals):
    count = len(intervals)
    header = struct.pack('<6s21sBBHx', b'S-MSU1', TITLE.encode(), 5, 15, count)
    assert video[:32] == header, 'Invalid MSU-1 header, title or chapter count'
    first = 32 + 4 * count
    assert u32(video, first) == 255
    directory = first + 4
    chapters = [list(spans(chapter)) for chapter in intervals]
    sizes = [sum(b - a for a, b in cuts) for cuts in chapters]
    cursor = directory + 4 * (count + sum(sizes))
    ids = np.arange(640)
    track_bytes = 0
    for cid, cuts in enumerate(chapters):
        assert u32(video, 32 + 4 * cid) == directory, (cid, 'Directory pointer')
        assert u32(video, directory) == (sizes[cid] << 8) | (cid & 255), (cid, 'Chapter length')
        directory += 4
        track_bytes += check_audio(output / f'{NAME}-{cid}.pcm', cuts, audio)
        i = 0
        for a, b in cuts:
            for frame in range(a, b):
                assert u32(video, directory) == cursor, (cid, i, 'Frame pointer')
                index, header = struct.unpack_from('<HI', video, cursor)
                assert index == (i & 0xffff) and header == 640 | (640 << 11) | (128 << 22)
                cursor += 6
                directory += 4
                p = frame * FRAME_BYTES
                data = video[cursor:cursor + FRAME_BYTES]
                assert data == encoded[p:p + FRAME_BYTES], (cid, i, frame, 'Frame contents')
                tilemap = np.frombuffer(data, '<u2', count=640)
                assert np.array_equal(tilemap & 1023, ids) and not np.any(tilemap & 0xe000)
                palette = np.frombuffer(data, '<u2', count=128, offset=FRAME_BYTES - 256)
                assert not np.any(palette & 0x8000) and not np.any(palette[::16])
                cursor += FRAME_BYTES
                i += 1
    assert cursor == len(video), 'Trailing data after last picture'
    print(f'Verified {count} chapters, {sum(sizes)} pictures and {count} PCM tracks '
          f'({len(video)} video bytes, {track_bytes} audio bytes).')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='sdq.daphne directory, ZIP or .zip.001')
    parser.add_argument('--output', type=Path, default=ROOT / 'distribution')
    parser.add_argument('--cache', type=Path, default=ROOT / 'cache')
    parser.add_argument('--ffmpeg', default=str(ROOT / 'ffmpeg.exe')
                        if (ROOT / 'ffmpeg.exe').is_file() else 'ffmpeg')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run this checker without Python optimization')
    from q_campaign import chapters
    read_rom(args.output / f'{NAME}.sfc')
    with tempfile.TemporaryDirectory() as tmp:
        media = media_folder(args.source.resolve(), Path(tmp) / 'sdq.daphne')
        check_cache(media, args.cache)
        audio = _decode(media / 'sdq.ogg', args.ffmpeg)
    with (args.output / f'{NAME}.msu').open('rb') as f, (args.cache / 'frames.bin').open('rb') as enc:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as video, \
             mmap.mmap(enc.fileno(), 0, access=mmap.ACCESS_READ) as cache:
            check_chapters(video, cache, audio, args.output, chapters())


if __name__ == '__main__':
    main()
