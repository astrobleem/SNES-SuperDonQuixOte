#!/usr/bin/env python3
"""Package only the converter, using a separately downloaded release ROM."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
ROOT = Path(__file__).resolve().parents[1]
FILES = """LICENSE-VideoPlayer PLAY.txt requirements.txt ConvertGame.cmd
tools/build_game.py tools/q_campaign.py tools/q_color.py tools/q_media.py
tools/tiledpalettequant.py tools/msu_package.py data/moves.csv data/edits.json""".split()
def package():
    output = ROOT / 'distribution'
    output.mkdir(exist_ok=True)
    path = output / 'SuperDonQuixOte-Converter.zip'
    with ZipFile(path,'w',ZIP_DEFLATED,compresslevel=9) as z:
        z.write(ROOT / 'converter/START-HERE.txt','START-HERE.txt')
        for n in FILES:
            z.write(ROOT / n,n)
    print(path)
if __name__ == '__main__':
    package()
