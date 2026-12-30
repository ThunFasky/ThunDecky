#!/usr/bin/env bash
# Run from the extracted FFmpeg n8.1.1 source directory in MSYS2 UCRT64.
set -euo pipefail

./configure --target-os=mingw32 --arch=x86_64 --cc=gcc \
  --disable-autodetect --enable-zlib --disable-network --disable-doc --disable-debug \
  --disable-ffplay --disable-avdevice \
  --disable-shared --enable-static --extra-ldflags=-static \
  --disable-encoders --enable-encoder=pcm_s16le,png \
  --disable-muxers --enable-muxer=wav,pcm_s16le,image2pipe
make -j "${1:-12}" ffmpeg.exe ffprobe.exe
strip ffmpeg.exe ffprobe.exe
