"""Bounded background presentation data; SDL surfaces stay on the UI thread."""
from collections import OrderedDict
from math import floor
import io
import json
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading

import numpy as np
import pygame
from PIL import Image, ImageOps, ImageStat
from tinytag import TinyTag, TinyTagException

from thun_paths import DATA_DIR, media_executable


def atomic_json(path, value, *, indent=None):
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".thundecky-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            json.dump(value, out, ensure_ascii=False, indent=indent)
        os.replace(temp, path)
    finally:
        try:
            os.unlink(temp)
        except FileNotFoundError:
            pass


class PresentationData:
    """Two bounded workers: artwork and spectrum, with stale-work isolation."""
    def init_presentation_data(self):
        self.art_cache = OrderedDict()
        self.small_art_cache = OrderedDict()
        self.art_generation = 0
        self._art_revision = {}
        self._art_pending = set()
        self._art_jobs = queue.Queue(16)
        self._art_results = queue.Queue(16)
        self._art_view = None
        self._present_stop = threading.Event()
        self._spectrum_jobs = queue.Queue(1)
        self._spectrum_active = None
        self._spectrum_wanted = None
        self._spectrum_lock = threading.Lock()
        self.spectrum_lock = self._spectrum_lock
        self.spectrum_cache = OrderedDict()
        self._threads = [
            threading.Thread(target=self._art_tasks, name="ThunDecky-art", daemon=True),
            threading.Thread(target=self._spectrum_tasks, name="ThunDecky-meter", daemon=True),
        ]
        for worker in self._threads:
            worker.start()

    @staticmethod
    def _keep(cache, key, payload, limit):
        cache[key] = payload
        cache.move_to_end(key)
        while len(cache) > limit:
            cache.popitem(last=False)
        return payload

    def schedule_art(self):
        """Only the UI thread schedules jobs. A size of zero denotes a full jacket."""
        current = self.current_index
        center = current + floor(self.visual_offset + .5)
        destination = current + self.move_direction if self.is_animating else current
        size = self._fs_thumb_size if self.fullscreen else 0
        radius = self._fs_count // 2 + 1 if self.fullscreen else 2
        view = (current, center, destination, size, radius, len(self.playlist))
        if view == self._art_view:
            return
        self._art_view = view

        # Discard work for rows scrolled past. Jobs already decoding or awaiting
        # presentation stay in _art_pending and are never submitted twice.
        while True:
            try:
                key, _ = self._art_jobs.get_nowait()
            except queue.Empty:
                break
            self._art_pending.discard(key)
        wanted = {}
        for index in (destination, current):
            wanted[self.playlist[index % len(self.playlist)]] = 0
        for distance in range(radius + 1):
            for index in (center + distance, center - distance):
                wanted.setdefault(self.playlist[index % len(self.playlist)], size)
        for path, side in wanted.items():
            if path in self.art_cache or (side and (path, side) in self.small_art_cache):
                continue
            key = (path, self.art_generation, self._art_revision.get(path, 0), side)
            if key not in self._art_pending:
                self._art_jobs.put_nowait((key, self.thumb_map.get(path)))
                self._art_pending.add(key)

    def get_art_data(self, index):
        theme = [(247, 201, 4)] * 9
        if not self.playlist:
            return self._get_placeholder_art(), theme
        path = self.playlist[index % len(self.playlist)]
        if path in self.art_cache:
            self.art_cache.move_to_end(path)
            return self.art_cache[path]
        if self.fullscreen:
            small = self.small_art_cache.get((path, self._fs_thumb_size))
            if small is not None:
                return small, theme
        return self._get_placeholder_art(), theme

    def poll_art(self):
        # Small thumbnails are already sized in the worker. Limit large uploads.
        large = 0
        for _ in range(10):
            try:
                key, raw = self._art_results.get_nowait()
            except queue.Empty:
                break
            self._art_pending.discard(key)
            path, generation, revision, side = key
            if generation != self.art_generation or revision != self._art_revision.get(path, 0):
                continue
            surf, colors = self._get_placeholder_art(), [(247, 201, 4)] * 9
            if raw is not None:
                data, size, mode, colors = raw
                try:
                    surf = pygame.image.frombytes(data, size, mode).convert()
                except pygame.error:
                    pass
            if side:
                if surf.get_width() != side:
                    surf = self._small_placeholder(side)
                self._keep(self.small_art_cache, (path, side), surf, 72)
            else:
                self._keep(self.art_cache, path, (surf, colors), 20)
                large += 1
                if large == 2:
                    break

    def _small_placeholder(self, size):
        key = (None, size)
        if key not in self.small_art_cache:
            small = pygame.transform.smoothscale(self._get_placeholder_art(), (size, size))
            self._keep(self.small_art_cache, key, small, 72)
        return self.small_art_cache[key]

    def get_small_art(self, index, size):
        size = max(1, min(600, int(size)))
        if not self.playlist:
            return None
        path = self.playlist[index % len(self.playlist)]
        key = (path, size)
        if key in self.small_art_cache:
            self.small_art_cache.move_to_end(key)
            return self.small_art_cache[key]
        if path not in self.art_cache:
            return self._small_placeholder(size)
        surface, _ = self.art_cache[path]
        small = surface if surface.get_size() == (size, size) else pygame.transform.smoothscale(surface, (size, size))
        return self._keep(self.small_art_cache, key, small, 72)

    def invalidate_art_caches(self, file_path=None):
        self._art_view = None
        if file_path is None:
            self.art_generation += 1
            self._art_revision.clear()
            self.art_cache.clear()
            self.small_art_cache.clear()
            for pending in (self._art_jobs, self._art_results):
                while True:
                    try:
                        pending.get_nowait()
                    except queue.Empty:
                        break
            self._art_pending.clear()
        else:
            self._art_revision[file_path] = self._art_revision.get(file_path, 0) + 1
            self.art_cache.pop(file_path, None)
            for key in list(self.small_art_cache):
                if key[0] == file_path:
                    self.small_art_cache.pop(key)
        clear = getattr(self, "invalidate_visual_cache", None)
        if clear:
            clear(file_path)

    def _art_tasks(self):
        while not self._present_stop.is_set():
            try:
                key, thumb = self._art_jobs.get(timeout=.15)
            except queue.Empty:
                continue
            path, generation, revision, side = key
            if generation != self.art_generation:
                continue
            result = self._read_cover(path, thumb, side)
            while not self._present_stop.is_set() and generation == self.art_generation:
                try:
                    self._art_results.put((key, result), timeout=.1)
                    break
                except queue.Full:
                    continue

    def _read_cover(self, path, custom, thumbnail_size=0):
        limit = thumbnail_size or 896

        def fit(source):
            # JPEG can downsample while decoding. Keep the original center crop.
            source.draft("RGB", (limit, limit))
            side = thumbnail_size or min(limit, *source.size)
            if thumbnail_size and min(source.size) >= side * 4:
                source = source.reduce(min(source.size) // (side * 2))
            return ImageOps.fit(source.convert("RGB"), (side, side), Image.Resampling.LANCZOS)

        ext = Path(path).suffix.lower()
        image = None
        try:
            if custom:
                try:
                    with Image.open(DATA_DIR / custom) as original:
                        image = fit(original)
                except (OSError, ValueError):
                    pass
            if image is None:
                payload = None
                if ext == ".gif":
                    with Image.open(path) as original:
                        image = fit(original)
                elif ext in (".mp3", ".flac", ".m4a"):
                    try:
                        embedded = TinyTag.get(path, image=True, duration=False).images.any
                        if embedded is None:
                            return None
                        with Image.open(io.BytesIO(embedded.data)) as original:
                            image = fit(original)
                    except (TinyTagException, OSError, ValueError):
                        pass
                if image is None and ext in (".mp3", ".flac", ".m4a", ".mp4"):
                    offsets = (["-ss", "1"], []) if ext == ".mp4" else ([],)
                    for offset in offsets:
                        result = subprocess.run(
                            [media_executable("ffmpeg"), "-nostdin", "-loglevel", "error",
                             "-threads", "2", "-filter_threads", "1", *offset,
                             "-i", path, "-map", "0:v:0", "-frames:v", "1", "-vf",
                             f"scale={limit}:{limit}:force_original_aspect_ratio=decrease",
                             "-c:v", "png", "-compression_level", "1", "-threads", "1",
                             "-f", "image2pipe", "pipe:1"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        if result.returncode == 0 and result.stdout:
                            payload = result.stdout
                            break
                if payload:
                    with Image.open(io.BytesIO(payload)) as original:
                        image = fit(original)
            if image is None:
                return None
            if thumbnail_size:
                return image.tobytes(), image.size, image.mode, None
            colors = []
            sample = image.resize((250, 250), Image.Resampling.LANCZOS)
            for x, y in ((0, 0), (125, 0), (249, 0), (249, 125), (249, 249), (125, 249), (0, 249), (0, 125)):
                region = sample.crop((max(0,x-10),max(0,y-10),min(250,x+10),min(250,y+10)))
                colors.append(tuple(map(int, ImageStat.Stat(region).mean[:3])))
            colors.append(self.extract_dominant_color(sample))
            return image.tobytes(), image.size, image.mode, colors
        except Exception:
            return None

    def analyze_spectrum(self, path):
        with self._spectrum_lock:
            self._spectrum_wanted = path
            if path in self.spectrum_cache or path == self._spectrum_active or self._present_stop.is_set():
                return
            try:
                self._spectrum_jobs.get_nowait()
            except queue.Empty:
                pass
            try:
                self._spectrum_jobs.put_nowait(path)
            except queue.Full:
                pass

    def _spectrum_tasks(self):
        while not self._present_stop.is_set():
            try:
                path = self._spectrum_jobs.get(timeout=.15)
            except queue.Empty:
                continue
            with self._spectrum_lock:
                if path in self.spectrum_cache or path != self._spectrum_wanted:
                    continue
                self._spectrum_active = path
            try:
                payload = self._read_spectrum(path)
                if payload is not None:
                    with self._spectrum_lock:
                        if self._spectrum_wanted == path:
                            self._keep(self.spectrum_cache, path, payload, 8)
            except Exception:
                pass
            finally:
                with self._spectrum_lock:
                    self._spectrum_active = None

    def _read_spectrum(self, path):
        sr, win, bands = 22050, 2048, 24
        fps, hop = 30, sr // 30
        # Stream downsampled mono PCM; do not allocate a full decoded album for meters.
        command = [media_executable("ffmpeg"), "-nostdin", "-v", "error", "-i", path,
                   "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "pipe:1"]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._spectrum_process = process
        freqs = np.fft.rfftfreq(win, 1 / sr)
        edges = np.searchsorted(freqs, np.geomspace(45, sr / 2, bands + 1))
        # Normalize s16le PCM (-32768..32767) into [-1.0, 1.0] and apply coherent window gain.
        hanning = np.hanning(win)
        weights = (hanning / 32768.0).astype(np.float32)
        fft_scale = float(2.0 / hanning.sum())
        remaining = np.empty(0, dtype=np.int16)
        rows = []
        try:
            while not self._present_stop.is_set() and self._spectrum_wanted == path:
                pcm = process.stdout.read(hop * 2 * 64)
                if not pcm:
                    break
                samples = np.frombuffer(pcm[:len(pcm)//2*2], dtype="<i2")
                remaining = np.concatenate((remaining, samples))
                count = max(0, (len(remaining) - win) // hop + 1)
                # A whole-window FFT is vectorized, but each block remains small.
                if count:
                    windows = np.lib.stride_tricks.sliding_window_view(remaining, win)[::hop][:count]
                    spec = np.abs(np.fft.rfft(windows.astype(np.float32) * weights, axis=1)) * fft_scale
                    block = np.zeros((count, bands), dtype=np.float32)
                    n_bins = spec.shape[1]
                    for b in range(bands):
                        l = int(edges[b])
                        h = int(edges[b + 1])
                        if h <= l:
                            h = min(n_bins, l + 1)
                        if h > l:
                            seg = spec[:, l:h]
                            block[:, b] = 0.55 * seg.mean(axis=1) + 0.45 * seg.max(axis=1)
                    rows.append(block)
                    remaining = remaining[count*hop:]
            if self._present_stop.is_set() or self._spectrum_wanted != path:
                return None
            if not rows:
                return None
            return (self.balance_visualizer_spectrum(np.concatenate(rows)), fps)
        finally:
            if process.poll() is None:
                process.kill()
            try:
                process.wait(timeout=1)
            finally:
                process.stdout.close()
                self._spectrum_process = None

    def shutdown_presentation_data(self):
        self._present_stop.set()
        child = getattr(self, "_spectrum_process", None)
        if child and child.poll() is None:
            try:
                child.kill()
            except OSError:
                pass
        for worker in self._threads:
            worker.join(.25)
