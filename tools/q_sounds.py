"""Synthesize four short cues and encode the SPC700 BRR instrument pack."""
from pathlib import Path
import struct
import sys
import numpy as np

def _predict(mode, a, b):
    # a and b are the two most recently decoded samples in DSP 15-bit units.
    if mode == 0:
        return 0
    if mode == 1:
        return a + (-a >> 4)
    if mode == 2:
        return 2 * a - b + (b >> 4) + (-3 * a >> 5)
    return 2 * a - b + (3 * b >> 4) + (-13 * a >> 6)


def _block(samples, prev, older):
    """Try all useful BRR filters and ranges against the reconstructed history."""
    best_error = float('inf')
    best = None
    for mode in range(4):
        for shift in range(1, 13):
            a, b = prev, older
            step = 1 << (shift - 1)
            error = 0
            nibbles = 0
            for target in samples:
                prediction = _predict(mode, a, b)
                code = (target - prediction + step // 2) // step
                code = min(7, max(-8, code))
                current = prediction + code * step
                # Reject overflows instead of letting the DSP wrap to opposite polarity.
                if current < -16384 or current > 16383:
                    break
                error += (target - current) ** 2
                if error >= best_error:
                    break
                b, a = a, current
                nibbles = (nibbles << 4) | (code & 15)
            else:
                best_error = error
                header = (shift << 4) | (mode << 2)
                best = bytes([header]) + nibbles.to_bytes(8, 'big'), a, b
    return best


def _encode(samples):
    # Two silent filter-zero blocks start and end each non-looping instrument.
    signal = samples - np.median(samples)
    peak = np.max(np.abs(signal))
    if not peak:
        raise ValueError('Empty disc effect')
    signal *= 12288 / peak
    signal[-40:] *= np.linspace(1.0, 0.0, 40)
    signal = np.pad(np.rint(signal).astype(int), (0, -len(signal) % 16))
    result = bytearray(9)
    a = b = 0
    for block in signal.reshape(-1, 16):
        encoded, a, b = _block(block.tolist(), a, b)
        result.extend(encoded)
    result.extend(b'\x01' + bytes(8))
    return result



def _effects():
    def chime(start, end, seconds):
        t = np.arange(round(seconds * 8000)) / 8000
        phase = 2*np.pi*(start*t + (end-start)*t*t/(2*seconds))
        wave = np.sin(phase) + 0.24*np.sin(2*phase) + 0.11*np.sin(3*phase)
        return np.minimum(1,t*600)*np.exp(-4*t/seconds)*wave
    def steps(*notes):
        return np.concatenate([chime(f,f,.076) for f in notes])
    return ((chime(790, 1046.5, .105), 68), (steps(659,988,1319),72),
            (chime(290, 90, .23), 82), (steps(523, 784), 72))


def write_fx(output_path):
    """Write the sample count, 16-byte SPC directory records and BRR payload."""
    effects = _effects()
    record = struct.Struct('<HHBBHHB5x')
    header = bytearray([len(effects)])
    data = bytearray()
    for samples, volume in effects:
        offset = 1 + len(effects) * record.size + len(data)
        # $1000 is unity at 32 kHz. The synthesized source is 8 kHz.
        header.extend(record.pack(offset, offset, volume, volume, 0x400, 0, 0x7f))
        data.extend(_encode(samples))
    pack = header + data
    # The CPU sends two three-byte words per iteration.
    pack.extend(bytes(-len(pack) % 6))
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(pack)


if __name__ == '__main__':
    write_fx(sys.argv[1])
