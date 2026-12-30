"""ThunDecky transport: mixer channel controls live on the UI thread."""
import hashlib
import json
import math
import os
import queue
import subprocess
import tempfile
import threading
import time
import wave

import pygame
from tinytag import TinyTag, TinyTagException

from thun_paths import DATA_DIR, media_executable


def _source_key(path):
    st = os.stat(path)
    name = os.path.normcase(os.path.abspath(path))
    return hashlib.sha256(f"{name}\0{st.st_mtime_ns}\0{st.st_size}".encode()).hexdigest()


def _wave_info(path):
    """Read RIFF LIST/INFO as a fallback for legacy WAV tag encodings."""
    tags = {}
    try:
        with open(path, "rb") as file:
            file.seek(12)
            for _ in range(128):
                header = file.read(8)
                if len(header) != 8:
                    break
                size = int.from_bytes(header[4:], "little")
                if header[:4] != b"LIST" or size > 1024 * 1024:
                    file.seek(size + size % 2, os.SEEK_CUR)
                    continue
                info = file.read(size + size % 2)
                if info[:4] != b"INFO":
                    continue
                pos = 4
                while pos + 8 <= len(info):
                    name = info[pos:pos + 4]
                    length = int.from_bytes(info[pos + 4:pos + 8], "little")
                    pos += 8
                    if name in (b"INAM", b"IART") and pos + length <= len(info):
                        value = info[pos:pos + min(2048, length)].split(b"\0")[0]
                        try:
                            text = value.decode("utf-8")
                        except UnicodeDecodeError:
                            text = value.decode("cp932", errors="replace")
                        tags[name] = " ".join(text.split())[:512]
                    pos += length + length % 2
                break
    except OSError:
        pass
    return tags


def _metadata(path):
    if os.path.splitext(path)[1].lower() in (".mp3", ".flac", ".m4a"):
        try:
            tag = TinyTag.get(path)
            if tag.duration and math.isfinite(tag.duration) and tag.duration > 0:
                title = " ".join((tag.title or "").split())[:512]
                artist = " ".join((tag.artist or "").split())[:512]
                return tag.duration, title, artist
        except (OSError, ValueError, TinyTagException):
            pass
    try:
        result = subprocess.run(
            [media_executable("ffprobe"), "-v", "error", "-show_entries",
             "format=duration:format_tags", "-of", "json", path],
            capture_output=True, check=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        info = json.loads(result.stdout.decode("utf-8", "replace")).get("format", {})
        tags = {name.lower(): value for name, value in info.get("tags", {}).items()}
        title = " ".join(tags.get("title", "").split())[:512]
        artist = " ".join((tags.get("artist") or tags.get("author", "")).split())[:512]
        if os.path.splitext(path)[1].lower() == ".wav" and not (title and artist):
            riff = _wave_info(path)
            title = title or riff.get(b"INAM", "")
            artist = artist or riff.get(b"IART", "")
        raw_duration = info.get("duration")
        duration = float(raw_duration) if raw_duration not in (None, "", "N/A") else 0.0
        return duration if math.isfinite(duration) and duration > 0 else 0.0, title, artist
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0, "", ""


class _Latest:
    """One active job and one replaceable slot. No waiting under the lock."""
    def __init__(self, name, fn):
        self.fn = fn
        self.cv = threading.Condition()
        self.slot = None
        self.closed = False
        self.results = queue.SimpleQueue()
        self.thread = threading.Thread(name=name, target=self._run, daemon=True)
        self.thread.start()

    def submit(self, job):
        with self.cv:
            self.slot = job
            self.cv.notify()

    def close(self):
        with self.cv:
            self.slot = None
            self.closed = True
            self.cv.notify()
        self.thread.join()
        self.drain()

    def drain(self):
        results = []
        while True:
            try:
                results.append(self.results.get_nowait())
            except queue.Empty:
                return results

    def _run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.closed or self.slot is not None)
                if self.closed:
                    return
                job, self.slot = self.slot, None
            try:
                self.results.put((job, self.fn(*job)))
            except Exception:
                self.results.put((job, None))


class FineMusicChannel:
    """pygame.mixer.music 互換の再生ラッパー（高分解能音量版）。

    mixer.music の音量は SDL 内部で 0〜128 の整数に切り捨てられるため、
    「全体音量(最大0.25)×曲音量」のような小さなゲインは数段階しか表現できず、
    小音量域で急に調整が効かなくなる／無音に落ちる問題があった。
    ⚠️ Sound音量×Channel音量の二段掛けも SDL 内部で
    (chunk*channel)/128 と整数1個に畳み込まれるため解決にならない（実測済み）。
    そこで細かい側は「パンニング(Mix_SetPanning=Channel.set_volume(l,r))」を使う。
    パンは音量整数とは別レイヤーでサンプル値自体を 0〜255 段階で減衰させるため潰れず、
    Sound音量(0〜128) × パン(0〜255) ＝ 実質約32640段階の分解能になる。
    """

    def __init__(self, channel_id=0):
        self._channel = pygame.mixer.Channel(channel_id)
        self._sound = None        # 現在ロード中の曲（全体をデコード済み）
        self._play_obj = None     # 実際に再生中のSound（シーク時は途中からのスライス）
        self._gain = 1.0
        self._paused = False
        self._play_start = None   # time.monotonic 基準の再生開始時刻
        self._pause_started = None
        self._paused_total = 0.0

    # --- mixer.music 互換API ---
    def set_endevent(self, event_type=None):
        if event_type is None:
            self._channel.set_endevent()
        else:
            self._channel.set_endevent(event_type)

    def load_from_sound(self, sound):
        # デコード済みSoundを差し替える（music.load と同様、現在の再生は止まる）
        self.stop()
        self._sound = sound
        self._play_obj = None

    def unload(self):
        self.stop()
        self._sound = None
        self._play_obj = None

    def play(self, start=0):
        if self._sound is None:
            raise RuntimeError("No decoded sound")
        snd = self._sound
        if start and start > 0:
            snd = self._slice_from(start)
        self._play_obj = snd
        self._apply_stage_volume()
        self._channel.play(snd)
        # パンニング（チャンネルエフェクト）は停止時に解除されることがあるため再生後にも適用する
        self._apply_stage_volume()
        self._play_start = time.monotonic()
        self._paused_total = 0.0
        self._pause_started = None
        self._paused = False

    def _slice_from(self, start_sec):
        freq, size, channels = pygame.mixer.get_init()
        stride = (abs(size) // 8) * channels
        # Retain one frame, not 200 ms. Never fall back to the beginning on error.
        with memoryview(self._sound).cast("B") as raw:
            offset = min(len(raw) // stride - 1, round(start_sec * freq))
            if offset <= 0:
                return self._sound
            return pygame.mixer.Sound(buffer=raw[offset * stride:])

    def stop(self):
        self.set_endevent()
        self._channel.stop()
        self._play_obj = None
        self._paused = False
        self._play_start = None
        self._pause_started = None

    def pause(self):
        if not self._paused:
            self._channel.pause()
            self._paused = True
            self._pause_started = time.monotonic()

    def unpause(self):
        if self._paused:
            self._channel.unpause()
            self._paused = False
            if self._pause_started is not None:
                self._paused_total += time.monotonic() - self._pause_started
                self._pause_started = None

    def fadeout(self, ms):
        self._channel.fadeout(ms)

    def get_busy(self):
        # music.get_busy と同じく「一時停止中はFalse」
        return bool(self._channel.get_busy()) and not self._paused

    def get_pos(self):
        # music.get_pos と同じく「再生開始からのms（開始オフセットは含まない）」。停止中は-1
        if self._play_start is None or not self._channel.get_busy():
            return -1
        now = self._pause_started if self._pause_started is not None else time.monotonic()
        elapsed = now - self._play_start - self._paused_total
        return int(max(0.0, elapsed) * 1000)

    def set_volume(self, gain):
        self._gain = max(0.0, min(float(gain), 1.0))
        self._apply_stage_volume()

    def _apply_stage_volume(self):
        # 目標ゲインを (chunk/128)*(pan/255) に分解する。
        # chunk は最小（=panが最大）になるよう選ぶと相対誤差が最小＆サンプル精度も最良。
        target = self._gain * 128.0 * 255.0
        if target <= 0.0:
            chunk_steps, pan_steps = 0, 0
        else:
            chunk_steps = min(128, max(1, int(math.ceil(target / 255.0 - 1e-9))))
            pan_steps = min(255, max(1, int(round(target / chunk_steps))))
        # pygame内部の (Uint8)(v*255)/(int)(v*128) の切り捨てで1段ずれないよう +0.5 を足して渡す
        chunk_vol = min(1.0, (chunk_steps + 0.5) / 128.0)
        pan_vol = min(1.0, (pan_steps + 0.5) / 255.0)
        if chunk_steps <= 0:
            chunk_vol = 0.0
        if pan_steps <= 0:
            pan_vol = 0.0
        if self._play_obj is not None:
            self._play_obj.set_volume(chunk_vol)
        if self._sound is not None and self._sound is not self._play_obj:
            self._sound.set_volume(chunk_vol)
        try:
            # 2引数版=Mix_SetPanning（サンプル値を0〜255で減衰。音量整数に畳み込まれない）
            self._channel.set_volume(pan_vol, pan_vol)
        except Exception:
            # パンニング不可の環境（モノラル出力等）は従来の128段階にフォールバック
            self._channel.set_volume(min(1.0, self._gain / max(chunk_vol, 1e-9)))


class AudioMixin:
    def init_audio(self):
        self.audio_request_id = 0
        self._closed_audio = False
        self._awaiting_end = None
        self._can_resume = False
        self._temp_session = None
        self._pending_seek = None
        self.loaded_path = None
        self.last_seek_pos = 0.0
        self._state("STOPPED")
        self.duration_cache = {}
        self.track_metadata = {}
        self._meta_epoch = 0
        self._meta_requested = None
        self._decoder = _Latest("Thun-decode", self._decode)
        self._reader = _Latest("Thun-tags", lambda epoch, path: _metadata(path))

    def _state(self, state, error=""):
        self.playback_state = state
        self.is_playing = state == "PLAYING"
        self.is_paused = state == "PAUSED"
        self.play_intent = state in ("PLAYING", "LOADING")
        self.audio_error = error

    def _audio_path(self):
        if self.playlist:
            return self.playlist[self.current_index % len(self.playlist)]
        return None

    def get_duration(self, path):
        if not self._closed_audio and path and path not in self.track_metadata:
            if self._meta_requested != path:
                self._meta_requested = path
                self._reader.submit((self._meta_epoch, path))
        return self.duration_cache.get(path, 0.0)

    def prefetch_metadata(self, paths):
        """Use idle tag-reader slots only. A new selection always takes priority."""
        if self._meta_requested is None and not self._closed_audio:
            for path in paths:
                if path not in self.track_metadata:
                    self.get_duration(path)
                    break

    def prepare_audio_file(self, file_path):
        """Run in decoder thread. Use FFmpeg directly so
        short files aren't padded, missing audio fails and cancellation is safe."""
        ext = os.path.splitext(file_path)[1].lower()
        if ext in (".wav", ".ogg"):
            return file_path
        if ext in (".mp3", ".flac") and _metadata(file_path)[0] > 3:
            return file_path

        key = _source_key(file_path)
        if self._temp_session is None:
            cache = DATA_DIR / "temp_audio_cache"
            cache.mkdir(exist_ok=True)
            self._temp_session = tempfile.TemporaryDirectory(dir=cache, ignore_cleanup_errors=True)
        folder = self._temp_session.name
        target = os.path.join(folder, key + ".wav")
        if os.path.isfile(target):
            return target
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".wav", delete=False) as tmp:
            partial = tmp.name
        try:
            cmd = [media_executable("ffmpeg"), "-nostdin", "-loglevel", "error",
                   "-xerror", "-y", "-i", os.path.abspath(file_path), "-map", "0:a:0",
                   "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", partial]
            with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
                while True:
                    try:
                        if proc.wait(timeout=0.05) != 0:
                            return None
                        break
                    except subprocess.TimeoutExpired:
                        if self._closed_audio or (
                            threading.current_thread() is self._decoder.thread and
                            self._decoding_id != self.audio_request_id
                        ):
                            proc.kill()
                            return None
            with wave.open(partial, "rb") as wav:
                if wav.getnframes() <= 0:
                    return None
            if key != _source_key(file_path):
                return None
            os.replace(partial, target)
            return target
        finally:
            try:
                os.unlink(partial)
            except FileNotFoundError:
                pass

    def _decode(self, token, path):
        if token != self.audio_request_id:
            return None
        self._decoding_id = token
        prepared = self.prepare_audio_file(path)
        if not prepared or token != self.audio_request_id:
            return None
        sound = pygame.mixer.Sound(prepared)
        return sound if sound.get_length() > 0 and token == self.audio_request_id else None

    def _disarm(self):
        self._awaiting_end = None
        self.music.set_endevent()
        self._can_resume = False

    def stop_audio_playback(self, unload=False, cancel_pending=True):
        # Compatibility argument retained. Every stop invalidates queued work.
        self.audio_request_id += 1
        self._decoder.submit(None)
        self._disarm()
        if unload:
            self.music.unload()
            self.loaded_path = None
            self._meta_epoch += 1
            self._meta_requested = None
            self.track_metadata.clear()
            self.duration_cache.clear()
            self._reader.submit(None)
        else:
            self.music.stop()
        self._pending_seek = None
        self.last_seek_pos = 0.0
        self._state("STOPPED")

    def _change_index(self, index):
        if self.current_index == index:
            return
        if hasattr(self, "finish_track_adjustment"):
            self.finish_track_adjustment()
        self.current_index = index
        self.title_scroll_x = self.title_scroll_y = 0
        self.save_state()

    def select_audio_track(self, index, autoplay=None):
        if self._closed_audio or not self.playlist:
            return
        index %= len(self.playlist)
        if self.current_index == index:
            return
        should_play = self.play_intent if autoplay is None else autoplay
        if should_play:
            self.start_audio(index)
        else:
            self.stop_audio_playback()
            self._change_index(index)
            self.music.unload()
            self.loaded_path = None
            self.apply_effective_volume()

    def start_audio(self, index, fade=False, start_pos=0):
        if self._closed_audio or not self.playlist:
            return
        self.stop_audio_playback()
        self._change_index(index % len(self.playlist))
        path = self._audio_path()
        self.last_seek_pos = self._pending_seek = max(0.0, float(start_pos))
        if path == self.loaded_path:
            self._play_loaded()
        else:
            self.music.unload()
            self.loaded_path = None
            self._state("LOADING")
            self._decoder.submit((self.audio_request_id, path))

    def _position(self, seconds):
        duration = self.get_duration(self._audio_path())
        freq = pygame.mixer.get_init()[0]
        frames = max(1, round(duration * freq))
        return min(frames - 1, max(0, round(seconds * freq))) / freq

    def _failed(self):
        self.stop_audio_playback()
        self.music.unload()
        self.loaded_path = None
        self._state("ERROR", "再生できません")

    def _arm(self):
        self.music.set_endevent(self.MUSIC_END)
        self._awaiting_end = (self.audio_request_id, self.loaded_path)
        self._state("PLAYING")

    def _play_loaded(self):
        try:
            self._disarm()
            self.apply_effective_volume()
            self.last_seek_pos = self._position(self._pending_seek or 0.0)
            self.music.play(start=self.last_seek_pos)
            self._pending_seek = None
            self._arm()
            if self.loaded_path and hasattr(self, "analyze_spectrum"):
                self.analyze_spectrum(self.loaded_path)
        except Exception:
            self._failed()

    def get_playback_position(self):
        position = self.last_seek_pos
        if self.is_playing or self._can_resume:
            ms = self.music.get_pos()
            if ms < 0:
                return self.get_duration(self._audio_path()) or position
            position += ms / 1000.0
        return min(position, self.get_duration(self._audio_path()) or position)

    def toggle_play(self):
        if self._closed_audio or not self.playlist:
            return
        if self.playback_state == "LOADING":
            self.stop_audio_playback()
        elif self.is_playing:
            self._disarm()
            self.music.pause()
            self._can_resume = self.music.get_pos() >= 0
            if not self._can_resume:
                self.last_seek_pos = 0.0
            self._state("PAUSED")
        elif self.is_paused and self._can_resume:
            self.music.unpause()
            self._arm()
        else:
            self.start_audio(self.current_index, start_pos=self.last_seek_pos)

    def seek_audio(self, seconds):
        if self._closed_audio or not self.get_duration(self._audio_path()):
            return
        pos = self._position(seconds)
        if self.is_playing:
            self.start_audio(self.current_index, start_pos=pos)
        else:
            if self.is_paused and self._can_resume:
                self._disarm()
                self.music.stop()
            self._pending_seek = self.last_seek_pos = pos

    def handle_music_end(self):
        # MUSIC_END is a hint only: an event may predate a seek or replacement.
        if not self.is_playing or self._awaiting_end != (self.audio_request_id, self._audio_path()):
            return
        if self.music.get_busy() or any(getattr(self, name, False)
                                        for name in ("swiping", "is_animating", "seeking")):
            return
        self._awaiting_end = None
        step = 0 if self.loop_one else 1
        should_slide = (
            step != 0
            and len(self.playlist) > 1
            and getattr(self, "mode", "PLAYER") == "PLAYER"
            and hasattr(self, "begin_auto_advance_anim")
        )
        self.start_audio(self.current_index + step)
        if should_slide:
            self.begin_auto_advance_anim(step)

    def poll_audio(self):
        if self._closed_audio:
            return
        for (epoch, path), info in self._reader.drain():
            if epoch == self._meta_epoch:
                if self._meta_requested == path:
                    self._meta_requested = None
                duration, title, artist = info or (0.0, "", "")
                self.track_metadata[path] = title, artist
                if duration and path != self.loaded_path:
                    self.duration_cache[path] = duration
        self.get_duration(self._audio_path())
        for (token, path), sound in self._decoder.drain():
            if (token != self.audio_request_id or path != self._audio_path()
                    or self.playback_state != "LOADING"):
                continue
            if sound is None:
                self._failed()
                continue
            try:
                self.music.load_from_sound(sound)
                # SDL get_length() returns a float32, which can be off by
                # several samples on hour-long tracks. Count exact PCM frames.
                with memoryview(sound) as pcm:
                    self.duration_cache[path] = len(pcm) / pygame.mixer.get_init()[0]
                self.loaded_path = path
            except Exception:
                self._failed()
                continue
            self._play_loaded()
        self.handle_music_end()

    def shutdown_audio(self):
        if self._closed_audio:
            return
        self._closed_audio = True
        self.stop_audio_playback(unload=True)
        self._decoder.close()
        self._reader.close()
        if self._temp_session:
            self._temp_session.cleanup()
            self._temp_session = None
