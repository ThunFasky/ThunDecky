# Third-party software

The following components are distributed with ThunDecky under their respective licenses.

| Component | Version and source | License |
| --- | --- | --- |
| CPython | [3.13.13](https://github.com/python/cpython/tree/v3.13.13) | Python Software Foundation License |
| pygame | [2.6.1](https://github.com/pygame/pygame/tree/2.6.1) and [Windows wheel build sources](https://github.com/pygame/pygame/tree/2.6.1/buildconfig) | LGPL-2.1-or-later and bundled dependency licenses |
| NumPy | [2.4.6](https://github.com/numpy/numpy/tree/v2.4.6) | BSD-3-Clause and bundled dependency licenses |
| Pillow | [11.3.0](https://github.com/python-pillow/Pillow/tree/11.3.0) | MIT-CMU and bundled dependency licenses |
| TinyTag | [2.3.4](https://pypi.org/project/tinytag/2.3.4/) | MIT |
| PyInstaller bootloader | [6.20.0](https://github.com/pyinstaller/pyinstaller/tree/v6.20.0) | GPL-2.0-or-later with the PyInstaller distribution exception |
| FFmpeg and ffprobe | [8.1.1 corresponding source](https://github.com/FFmpeg/FFmpeg/tree/239f2c733de417201d7ad3b3b8b0d9b63285b2b1) | LGPL-2.1-or-later |
| zlib | [1.4](https://github.com/madler/zlib/tree/v1.4), from [MSYS2 UCRT64](https://packages.msys2.org/package/mingw-w64-ucrt-x86_64-zlib) | zlib License |
| Inno Setup installer | [6.7.3](https://github.com/jrsoftware/issrc/tree/is-6_7_3) | [Inno Setup License](https://github.com/jrsoftware/issrc/blob/is-6_7_3/license.txt) |

The Windows release supplies the exact FFmpeg source archive. The build recipe is `packaging/build-ffmpeg.sh`. The installed executables and license are in `_internal/ffmpeg`. Compatible executables can be substituted at that location. A source checkout uses FFmpeg and ffprobe on `PATH`.
