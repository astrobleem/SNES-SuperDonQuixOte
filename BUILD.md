# Build Super Don Quix-Ote for MSU-1

The assembler and linker in this repository run on x86-64 Linux. Windows
users can build through WSL. Allow about 3 GB for temporary media, the
frame cache and the completed game. No arcade ROM is needed.

## First-time players

The [standalone converter ZIP](https://github.com/astrobleem/SNES-SuperDonQuixOte/releases/download/converter-v0.1/SuperDonQuixOte-Converter.zip) works with the separate v0.1 ROM. Extract the converter, put the ROM beside ConvertGame.cmd, then follow START-HERE.txt. This route needs Python, Pillow, NumPy and FFmpeg but not WSL or an assembler. The remainder of this guide is for rebuilding the ROM from source.

## Set up Linux or WSL

Use GNU Make, 64-bit Python 3.10 or newer, NumPy, Pillow and FFmpeg with
`-fps_mode` support. On Windows, use an x86-64 Linux distribution under
WSL and install the packages there. For Ubuntu 24.04 run

```sh
sudo apt update
sudo apt install make ffmpeg python3 python3-venv python3-numpy python3-pil
```

## Windows

Extract or clone the repository into a writable folder. Leave all three
ZIP parts together. Drag `Super Don Quix-Ote_2.zip.001` onto
`BuildGame.cmd`. You can also drag the inner `Super Don Quix-Ote.zip`
or the extracted `sdq.daphne` folder. If the media is beside the launcher,
double-click the launcher.

The launcher passes the Windows path to your default WSL distribution
and runs the same build as Linux. If Pillow or NumPy is missing, it
installs the Python dependencies in a local virtual environment.

## Linux

From the source directory, run the following command with your media path.

```sh
make -j4 game SOURCE_DISC="/path/to/Super Don Quix-Ote_2.zip.001"
```

The input can also be the inner ZIP or the extracted DAPHNE folder.
Use `WORKERS=2` for lower memory use. Keep `cache/` for repeat conversions.
To assemble the SNES ROM alone, use `make` without any media.

## Play

Copy the entire `distribution/` folder to the SD card. Keep the ROM,
`.msu` and all 137 numbered `.pcm` files together, then open
`SuperDonQuixOte.sfc`. See [PLAY.txt](PLAY.txt) for controls.

## Supported capture

The converter checks the capture against the timing used by the game.
If validation fails, check that the parts belong together and that
the files match this edition.

| File | Bytes | CRC32 |
| --- | ---: | --- |
| sdq.m2v | 1,115,930,563 | A0AADE3D |
| sdq.ogg | 21,437,159 | 29D045E0 |
