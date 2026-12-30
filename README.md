# ThunDecky

ジャケット付きでフォルダー内の曲を再生する、Windows向けのローカル音楽プレーヤー。

## インストール

[GitHub Releases](https://github.com/ThunFasky/ThunDecky/releases/latest) の `ThunDecky-<バージョン>-Windows-x64-Setup.exe` を実行する。対象は Windows 10 バージョン 2004 以降の x64 環境と Windows 11 x64。現在のユーザーにインストールされ、スタートメニューの **ThunDecky** から起動できる。

インストール時にデスクトップにもショートカットを作成する。インストーラー版を更新するときは ThunDecky を閉じて新しいセットアップを実行する。既存のインストール先を自動で使用する。同じバージョンか、それより新しいバージョンが入っている場合はセットアップを終了する。

v1.0.0 のポータブル版から移行する場合は、展開済みの `ThunDecky.exe` と同じフォルダーか、その `ThunDecky` フォルダーの親にセットアップを置いて実行する。その場所で更新され、Windows の「インストールされているアプリ」に登録される。

左上のフォルダーボタンから曲の入ったフォルダーを選ぶ。右上の全画面ボタン、`F11`、`Alt + Enter` で全画面を切り替え、`Esc` で解除する。全画面では曲一覧、時計と日付、ジャケットとスペクトラム、時間目盛り付きの再生バーを表示する。

設定と編集したジャケットは `%LOCALAPPDATA%\ThunDecky` に保存される。アップデートやアンインストール後も引き継げる。旧ポータブル版の設定を引き継ぐには、初回起動前に旧版のフォルダーにある `player_state.json`、`thumb_map.json`、`track_volume_map.json`、`saved_thumbnails` をこの保存先にコピーする。保存先の指定には `THUNDECKY_DATA_DIR` を使う。

## ソースから起動

Python 3.13 x64 と、パスの通った `ffmpeg.exe` および `ffprobe.exe` が必要。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\music.py
```

## インストーラーの再ビルド

Python 3.13 x64、Inno Setup 6.7.3、FFmpeg 8.1.1 のビルドを使う。FFmpeg のソースはリリース添付の `ffmpeg-n8.1.1.tar.gz`、または [対応するコミットのアーカイブ](https://codeload.github.com/FFmpeg/FFmpeg/tar.gz/239f2c733de417201d7ad3b3b8b0d9b63285b2b1) から取得できる。MSYS2 UCRT64 で `make`、`diffutils`、`mingw-w64-ucrt-x86_64-gcc`、`mingw-w64-ucrt-x86_64-nasm`、`mingw-w64-ucrt-x86_64-zlib` を入れ、展開した FFmpeg ソースのルートから `bash /path/to/ThunDecky/packaging/build-ffmpeg.sh` を実行する。

リポジトリのルートで、`$ffmpegBuild` に `ffmpeg.exe`、`ffprobe.exe` と `COPYING.LGPLv2.1` がある FFmpeg のビルド先を指定する。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m PyInstaller --workpath build --distpath dist packaging\ThunDecky.spec

$ffmpegBuild = Read-Host 'FFmpeg のビルド先'
$iscc = Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'
$appBuild = Join-Path $PWD 'dist\ThunDecky'
$output = Join-Path $PWD 'dist'
& $iscc '/DAppVersion=1.0.1' "/DAppBuild=$appBuild" "/DFFmpegBuild=$ffmpegBuild" "/O$output" packaging\ThunDecky.iss
```

同梱物のライセンスは [フォント](THIRD_PARTY_FONTS.md) と [ソフトウェア](THIRD_PARTY_SOFTWARE.md) を参照。
