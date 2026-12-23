# Super Don Quix-Ote for SNES MSU-1

Rescue the princess with a D-pad and one sword button. This SNES adaptation
uses the DAPHNE video and stereo audio from your copy of Super Don Quix-Ote.
It includes the animated title, 23 rooms, 156 timed decisions, 14 secret
inputs, 110 failure sequences and the ending.

## Download & play

### First-time players: two downloads

1. [**Download the ROM (v0.1)**](https://github.com/astrobleem/SNES-SuperDonQuixOte/releases/download/v0.1/SuperDonQuixOte.sfc)
2. [**Download the media converter ZIP**](https://github.com/astrobleem/SNES-SuperDonQuixOte/releases/download/converter-v0.1/SuperDonQuixOte-Converter.zip) — no source checkout, WSL, or ROM assembly needed.

Extract the converter, place the separately downloaded ROM next to `ConvertGame.cmd`, and follow `START-HERE.txt`. Supply your own matching DAPHNE `sdq.daphne` folder, inner ZIP, or three split ZIP parts. Install Python 3.10+ with Pillow, NumPy and FFmpeg; Windows users can drag the folder or archive onto `ConvertGame.cmd`. Keep the ROM, MSU file and all 137 PCM tracks together in `distribution/`. The original film and soundtrack are not included; no arcade ROM is needed.

### Already have a working set of MSU/PCM files?

Download the matching ROM above and replace the SFC only. Keep the existing media files and saves. See [PLAY.txt](PLAY.txt) for controls and [BUILD.md](BUILD.md) for source development and the exact supported capture.

## Playing

Press Start to go from the opening movie to the title. Select cycles through
Assist, Expert and Arcade. Press Start again to begin. Each arrow calls for
a fresh press on the D-pad. The sword accepts A or B. Start pauses and
resumes, and Select while paused returns to the title.

| Mode | Time per move | Wrong input |
| --- | --- | --- |
| Assist | 0.87–1.20 s | Correct it before the meter runs out |
| Arcade | 0.60–0.67 s | Lose a life |
| Expert | 0.47 s, prompts hidden | Lose a life |

The meter appears above the picture, where it remains visible during video
transfers. Tightly spaced prompts use shorter windows to keep them separate.
A held button counts once. Start with three lives and earn one more at
100,000 points. After a miss, replay that room. Each move pays only once.
The first 22 rooms award a bonus when cleared on the first try. The last
room awards 51,000 per remaining life. The two verified perfect scores are
636,500 using the displayed moves and 776,500 with all secret inputs.

## How the conversion works

The source film contains the successful actions and the failed takes
interleaved. The arcade board supplied the prompts separately. The
conversion removes the failed takes from each room, joins successful
shots into one continuous stream, and stores each failure as an independent
MSU chapter. Some moves share a failure where there is no separate take.

The raw frame numbers in data/moves.csv are local to sdq.m2v, starting at
zero. Add 3,600 for the DAPHNE framefile. In this file B means the cabinet
action button. In data/edits.json each pair is a start frame and an exclusive
end. The miss list uses zero-based indexes into that room's failure clips.
tools/q_campaign.py maps the observations onto the edited film and compiles
the resulting cue windows, scores and branches into the ROM.

The 512×480 progressive MPEG-2 capture is converted to 256×160 at 15000/1001
pictures per second. The encoder filters the original video in BT.601,
fits eight palettes per shot and retains all 640 background tiles. A small
bias favors the previous palette on stable tiles to reduce color flicker.
The MSU player advances input windows on completed pictures. Sprite updates
run independently. Audio stays at 44.1 kHz stereo with short ramps at edits.

This build uses a fixed route from a successful arcade playthrough. The
response windows and some failure assignments are reconstructed. The retry and continue rules, HUD and
short synthesized feedback sounds are specific to this version.

## Reassemble and test

The included WLA-DX executables target x86-64 Linux. Use GNU Make and the
Python dependencies listed in requirements.txt. Run from this directory.

```sh
make -j4
make test
make game SOURCE_DISC="/path/to/Super Don Quix-Ote_2.zip.001"
python3 tools/check_assets.py "/path/to/Super Don Quix-Ote_2.zip.001"
python3 tools/check_game.py /path/to/snes9x_libretro.so
```

The first two commands require no movie files. The asset checker uses
cache/ from the conversion. The emulator test reads build/SuperDonQuixOte.sym
and drives the ROM through controller input. For the optional CPU-level
checks, put py65 and tmr4/py65816 on PYTHONPATH and run
tools/check_cp_input.py and tools/check_msu_runtime.py with Python.

The default build is NTSC. Both routes were also run in Snes9x using a PAL
region test copy. Actual cartridge timing and a physical SNES still need
testing. The Python converter was tested on Linux. BuildGame.cmd has not
been run on Windows.

## Credits and references

- This port builds on [SNES VideoPlayer](https://github.com/astrobleem/SNES-VideoPlayer)
  and [the Mad Dog McCree port](https://github.com/astrobleem/SNES-mad-dog-mccree).
- Paul Keir's [arcade scoring research](https://pkeir.github.io/blog/2015/06/24/maximum-score-super-don-quixote/)
  and [published color and score measurements](https://github.com/pkeir/sdq_explorer/blob/master/game_data.txt)
  supplied references for matching all 156 prompts to this capture. The
  observations locate visible prompts. The original board’s precise input
  deadlines remain unknown.
- The inherited engine license is in LICENSE-VideoPlayer. The WLA-DX license
  is in tools/wla-dx-9.5-svn/LICENSE. The original film and soundtrack
  remain the property of their respective rightsholders.
