"""Turn a 29.97 Hz LaserDisc capture into opaque 4bpp Mode 1 pictures.

Choose one set of palettes per camera shot. Within each shot a small
hysteresis penalty keeps the palette of a stationary tile from flickering
between almost equally good alternatives. Moving details can freely switch.
"""
from __future__ import annotations

import os
for backend in ('OPENBLAS', 'OMP', 'MKL'):
    os.environ[backend + '_NUM_THREADS'] = '1'

from collections import deque
from concurrent.futures import ProcessPoolExecutor
import hashlib
from pathlib import Path
import subprocess

import numpy as np
from tiledpalettequant import fit_tile_palettes, color_distances, palette_colors

INPUT_COUNT = 32613
COUNT = (INPUT_COUNT + 1) // 2
RGB_BYTES = 256 * 160 * 3
FRAME_BYTES = 1280 + 640 * 32 + 256
TILES = np.arange(640)
SHIFTS = np.arange(4, dtype=np.uint8)[None, :, None]


def _words(rgb):
    p = np.rint(rgb).astype('uint16')
    return p[..., 0] | (p[..., 1] << 5) | (p[..., 2] << 10)


def _fit(tiles):
    """Sample tiles throughout the shot, including all tiles of short stills."""
    flat = tiles.reshape(-1, 64, 3)
    if len(flat) > 2048:
        # Fix the seed so identical shots give identical palettes after a seek.
        flat = flat[np.random.default_rng(0).choice(len(flat), 2048, replace=False)]
    return np.asarray(fit_tile_palettes(flat), dtype='<u2')


def _encode(data):
    # RGB24 has full range. Fit the unrounded colors, preserving shades
    # that would otherwise be lost before palette selection.
    rgb = np.frombuffer(data, np.uint8).reshape(-1, 20, 8, 32, 8, 3)
    tiles = rgb.transpose(0, 1, 3, 2, 4, 5).reshape(-1, 640, 64, 3) * np.float32(31 / 255)
    pals = _fit(tiles)
    pal = pals.tobytes()
    words = _words(tiles)
    # Each RGB555 bin retains its actual mean color across the whole shot.
    bins = words.ravel()
    counts = np.bincount(bins)
    used = np.flatnonzero(counts)
    values = np.stack([np.bincount(bins, weights=c.ravel())[used] / counts[used]
                       for c in np.moveaxis(tiles, -1, 0)], axis=1).astype(np.float32)
    cost = color_distances(values, palette_colors(pals).reshape(-1, 3)).reshape(-1, 8, 15)
    index = np.empty((32768, 8), np.uint8)
    loss = np.empty((32768, 8), np.float32)
    index[used] = cost.argmin(axis=2) + 1
    loss[used] = cost.min(axis=2)
    result = bytearray()
    previous = None
    for frame in words:
        errors = loss[frame].sum(axis=1)
        best = np.argmin(errors, axis=1)
        if previous is not None:
            # Allow up to 4% error plus a quarter of one RGB555 step
            # per channel in exchange for keeping a palette stable.
            keep = errors[TILES, previous] <= errors[TILES, best] * 1.04 + 26
            best[keep] = previous[keep]
        previous = best
        pixels = index[frame, best[:, None]].reshape(640, 8, 8)
        planes = np.packbits((pixels[:, :, None, :] >> SHIFTS) & 1, axis=-1)
        tilemap = (TILES | (best << 10)).astype('<u2')
        result.extend(tilemap.tobytes())
        result.extend(planes.reshape(640, 8, 2, 2).transpose(0, 2, 1, 3).tobytes())
        result.extend(pal)
    return result


def _shots(stream):
    """Detect hard cuts before fitting. Keep RAM bounded on long pans."""
    data = bytearray()
    last = None
    while frame := stream.read(RGB_BYTES):
        if len(frame) != RGB_BYTES:
            raise ValueError('Short FFmpeg frame')
        sample = np.frombuffer(frame, np.uint8).reshape(160, 256, 3)[2::5, 2::5].astype(np.int16)
        if last is not None:
            delta = np.abs(last - sample).mean()
            n = len(data) // RGB_BYTES
            if n == 90 or (delta >= 37 and n >= 4) or delta >= 86:
                yield bytes(data)
                data.clear()
        data.extend(frame)
        last = sample
    if data:
        yield bytes(data)


def _convert(video, output, workers, ffmpeg):
    # The full 512x480 frame is active, progressive BT.601 television range.
    # Select by decoded picture number instead of timestamps in the bare
    # MPEG stream. One picture now spans exactly two LaserDisc frames.
    filters = (r'select=not(mod(n\,2)),scale=256:160:flags=lanczos+accurate_rnd+full_chroma_int'
               ':in_color_matrix=bt601:in_range=tv:out_range=full,format=rgb24')
    command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin',
               '-threads', '2', '-filter_threads', '1', '-i', str(video),
               '-vf', filters, '-fps_mode', 'passthrough', '-threads', '1',
               '-f', 'rawvideo', 'pipe:1']
    total = 0
    pending = deque()
    with ProcessPoolExecutor(max_workers=workers) as pool, output.open('wb') as f:
        with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
            try:
                for shot in _shots(proc.stdout):
                    pending.append(pool.submit(_encode, shot))
                    if len(pending) >= 2 * workers:
                        part = pending.popleft().result()
                        n = len(part) // FRAME_BYTES
                        f.write(part)
                        if (total + n) // 500 > total // 500:
                            print(f'Encoded {total+n}/{COUNT} pictures', flush=True)
                        total += n
            finally:
                proc.stdout.close()
            if proc.wait():
                raise ValueError('FFmpeg failed while decoding the SDQ video')
        while pending:
            part = pending.popleft().result()
            total += len(part) // FRAME_BYTES
            f.write(part)
    if total != COUNT:
        raise ValueError(f'Expected {COUNT} SNES pictures, got {total}')
    print(f'Encoded {total} pictures', flush=True)


def cache_video(video, cache, workers=4, ffmpeg='ffmpeg'):
    video, cache = Path(video), Path(cache)
    if workers < 1:
        raise ValueError('Supply at least one worker')
    cache.mkdir(exist_ok=True, parents=True)
    target = cache / 'frames.bin'
    stamp = cache / 'frames.sha256'
    digest = hashlib.sha256()
    for name in ('q_color.py', 'tiledpalettequant.py'):
        digest.update(Path(__file__).with_name(name).read_bytes().replace(b'\r\n', b'\n'))
    with video.open('rb') as f:
        while block := f.read(1 << 20):
            digest.update(block)
    key = digest.hexdigest()
    if (stamp.is_file() and stamp.read_text().strip() == key
            and target.is_file() and target.stat().st_size == FRAME_BYTES * COUNT):
        return target
    temp = cache / 'frames.part'
    try:
        _convert(video, temp, workers, ffmpeg)
        stamp.unlink(missing_ok=True)
        temp.replace(target)
        stamp.write_text(key + '\n')
    finally:
        temp.unlink(missing_ok=True)
    return target


if __name__ == '__main__':
    import sys
    cache_video(sys.argv[1], sys.argv[2], int(sys.argv[3]))
