"""Build Super Don Quix-Ote MSU-1 files from a DAPHNE folder or ZIP."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import io
from pathlib import Path, PurePosixPath
import shutil
import struct
import tempfile
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
NAME = 'SuperDonQuixOte'
TITLE = b'SUPER DON QUIX-OTE'.ljust(21)
# This capture's picture numbers and lengths are baked into the ROM.
MEDIA = {'sdq.m2v': (1115930563, 0xA0AADE3D), 'sdq.ogg': (21437159, 0x29D045E0)}
PART_SIZES = (524288000, 524288000, 70896249)


class SplitZip(io.RawIOBase):
    """A seekable view of the three contiguous archive parts, without a disk copy."""
    def __init__(self, path, stack):
        self.files = []
        self.position = 0
        for i, size in enumerate(PART_SIZES, 1):
            part = path.with_suffix(f'.{i:03d}')
            if not part.is_file() or part.stat().st_size != size:
                raise ValueError(f'Missing or incomplete {part.name} (expected {size} bytes)')
            self.files.append(stack.enter_context(part.open('rb')))

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        position = (0, self.position, sum(PART_SIZES))[whence] + offset
        if position < 0:
            raise OSError('Negative ZIP file offset')
        self.position = position
        return position

    def readinto(self, buffer):
        if self.position >= sum(PART_SIZES):
            return 0
        part, offset = divmod(self.position, PART_SIZES[0])
        f = self.files[part]
        f.seek(offset)
        n = f.readinto(buffer)
        self.position += n
        return n


def check_file(name, size, crc):
    if (size, crc) != MEDIA[name]:
        raise ValueError(f'{name} does not match the expected DAPHNE capture '
                         f'(got {size} bytes, CRC32 {crc:08X})')


def media_folder(path: Path, scratch: Path) -> Path:
    """Validate a folder or write just the two known media files in a fresh directory."""
    if path.is_dir():
        if (path / 'sdq.daphne').is_dir():
            path /= 'sdq.daphne'
        for name in MEDIA:
            file = path / name
            crc = 0
            with file.open('rb') as stream:
                while chunk := stream.read(1024 * 1024):
                    crc = zlib.crc32(chunk, crc)
            check_file(name, file.stat().st_size, crc)
        return path

    with ExitStack() as stack:
        source = path
        if path.suffix in ('.001', '.002', '.003'):
            source = stack.enter_context(io.BufferedReader(SplitZip(path, stack)))
        arc = stack.enter_context(zipfile.ZipFile(source))
        members = arc.infolist()
        if len(members) == 1 and members[0].filename.lower().endswith('.zip'):
            if members[0].file_size != 1119472071:
                raise ValueError('Unexpected inner ZIP length. Check all three archive parts.')
            nested = stack.enter_context(arc.open(members[0]))
            arc = stack.enter_context(zipfile.ZipFile(nested))
        scratch.mkdir()
        for name in MEDIA:
            matches = [i for i in arc.infolist()
                       if PurePosixPath(i.filename).name.lower() == name and not i.is_dir()]
            if len(matches) != 1:
                raise ValueError(f'Expected exactly one {name} inside {path.name}')
            entry = matches[0]
            check_file(name, entry.file_size, entry.CRC)
            # Never use a path supplied by the archive. ZipExtFile verifies
            # the decompressed bytes against the known CRC when it reaches EOF.
            with arc.open(entry) as src, (scratch / name).open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
                check_file(name, dst.tell(), entry.CRC)
    return scratch


def read_rom(path):
    rom = path.read_bytes()
    if len(rom) < 65536 or rom[0xffc0:0xffd5] != TITLE or len(rom) != 1024 << rom[0xffd7]:
        raise ValueError('Expected an unheadered Super Don Quix-Ote ROM')
    complement, checksum = struct.unpack_from('<HH', rom, 0xffdc)
    if complement ^ checksum != 0xffff or sum(rom) & 0xffff != checksum:
        raise ValueError('Bad ROM checksum')
    return rom


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', type=Path, help='sdq.daphne folder, ZIP or .zip.001')
    cli.add_argument('--rom', type=Path, default=ROOT / 'build' / (NAME + '.sfc'))
    cli.add_argument('--cache', type=Path, default=ROOT / 'cache')
    cli.add_argument('--output', type=Path, default=ROOT / 'distribution')
    cli.add_argument('--workers', type=int, default=4)
    cli.add_argument('--ffmpeg', help='FFmpeg executable or path')
    args = cli.parse_args()
    if args.workers < 1:
        cli.error('--workers must be positive')
    local = ROOT / 'ffmpeg.exe'
    exe = shutil.which(args.ffmpeg or (str(local) if local.is_file() else 'ffmpeg'))
    if not exe:
        cli.error('Install FFmpeg on PATH or put ffmpeg.exe next to BuildGame.cmd')
    if not args.rom.is_file():
        cli.error('Missing ROM. Run make in the source directory first or pass --rom')

    import q_media  # sets numerical thread limits before importing NumPy
    from q_campaign import chapters
    rom = read_rom(args.rom)
    intervals = chapters()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.sdq-', dir=output.parent) as tmp:
        print('Checking DAPHNE video and audio...', flush=True)
        source = media_folder(args.source.resolve(), Path(tmp) / 'sdq.daphne')
        stage = Path(tmp) / 'game'
        stage.mkdir()
        q_media.package(source, intervals, args.cache.resolve(), stage,
                        workers=args.workers, ffmpeg=exe)
        files = [stage / f'{NAME}-{i}.pcm' for i in range(len(intervals))]
        files.append(stage / (NAME + '.msu'))
        for file in files:
            if not file.is_file() or file.stat().st_size <= 8:
                raise ValueError(f'Missing or empty {file.name}')
        files.append(stage / (NAME + '.sfc'))
        files[-1].write_bytes(rom)
        output.mkdir(exist_ok=True)
        for file in files:
            file.replace(output / file.name)
    print(f'Built {len(intervals)} chapters. Copy the ROM, MSU and all PCM files from {output}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, zlib.error) as exc:
        raise SystemExit(f'Build failed. {exc}') from exc
