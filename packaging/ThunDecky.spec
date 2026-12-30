# -*- mode: python ; coding: utf-8 -*-
from importlib.metadata import distribution
from pathlib import Path
import sys

project = Path(SPECPATH).parent
fonts = ('x14y20pxScoreDozer.ttf', 'PixelMplus12-Bold.ttf', 'PixelMplus-LICENSE.txt',
         'Galmuri14.ttf', 'Galmuri-OFL.md', 'Tektur-ExtraBold.ttf', 'Tektur-OFL.txt')
ui = ('DustBox.png', 'FolderUI.png', 'NoImage.png', 'RoopUI_Off.png',
      'RoopUI_On.png', 'ThunDuckyAppIcon.ico', 'ThunDuckyAppIcon.png')
datas = [(str(project / 'assets/fonts' / name), 'assets/fonts') for name in fonts]
datas.extend((str(project / 'assets/ui' / name), 'assets/ui') for name in ui)
datas.extend((str(project / name), 'licenses')
             for name in ('THIRD_PARTY_FONTS.md', 'THIRD_PARTY_SOFTWARE.md'))
datas.extend((str(path), 'licenses')
             for path in (project / 'packaging/licenses').glob('*.txt'))
for name in ('numpy', 'Pillow', 'PyInstaller'):
    package = distribution(name)
    for entry in package.files:
        if any(part.lower().endswith('.dist-info') for part in entry.parts) and (
                'licenses' in entry.parts or entry.name.startswith(('LICENSE', 'COPYING'))):
            target = Path('licenses') / name / Path(*entry.parts[1:-1])
            datas.append((str(package.locate_file(entry)), str(target)))
python_license = Path(sys.base_prefix) / 'LICENSE.txt'
if python_license.is_file():
    datas.append((str(python_license), 'licenses/CPython'))

a = Analysis([str(project / 'src/music.py')], datas=datas)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ThunDecky',
          debug=False, strip=False, upx=False, console=False,
          icon=str(project / 'assets/ui/ThunDuckyAppIcon.ico'))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='ThunDecky')
