"""Wide layout for the same transport, jacket reel and instrument controls."""
from datetime import datetime
from math import floor
from pathlib import Path

import pygame as pg

from thun_visual import (BG, BG_WELL, DIM, ERR_COL, INK, INK_HEADER, KEY, LINE_DARK,
                         MUTED, PAPER, SHADOW, SPOT, WEEK, _center, _diagonal_background,
                         _key_plate, _timestamp)


class FullscreenMixin:
    def layout_fullscreen(self):
        w, h = self.screen.get_size()
        self._fs_scale = min(2., h / 1080, w / 1450)
        u = self._unit
        split = self._fs_split = round(w * .505)
        right = w - split
        top = self._fs_top = max(208, u(184))
        bottom = self._fs_bottom = h - u(112)
        self._fs_list = pg.Rect(0, u(88), split, bottom - u(88))
        self._fs_count = 7 if self._fs_list.h >= 7 * 108 else 5
        self._fs_pitch = self._fs_list.h / self._fs_count
        self._fs_thumb_size = min(600, round(self._fs_pitch * .74))
        self._fs_rows = []
        self._fs_cover_x = u(99) + round(self._fs_pitch * .37)
        self.folder_button_rect = pg.Rect(0, 0, 46, 46)
        self.folder_button_rect.center = (u(48), self._fs_list.top // 2)
        for i, name in enumerate(('close', 'fullscreen', 'minimize')):
            setattr(self, name + '_button_rect', pg.Rect(w - 43 - i * 36, 6, 34, 26))
        for name, fraction in (('master', .61), ('track', .85)):
            x, y = split + round(right * fraction), top // 2 + 15
            setattr(self, name + '_knob_rect', pg.Rect(x - 56, y - 56, 112, 112))
            setattr(self, name + '_readout_rect', pg.Rect(x - 51, y + 57, 102, 24))

        margin = u(30)
        self._fs_title = pg.Rect(split + margin, bottom - u(134), right - 2 * margin, u(110))
        space = self._fs_title.top - top
        side = min(space - max(70, u(82)), round(right * .70))
        self.current_art_rect = pg.Rect(0, 0, side, side)
        self.current_art_rect.center = (split + right // 2, top + space // 2)
        self._fs_meter_width = min(round(side * .24), (right - side) // 2 - 34)
        cy = (bottom + h) // 2
        for name, x in (('play', margin + 22), ('loop', margin + 82), ('trash', w - margin - 22)):
            setattr(self, name + '_button_rect', pg.Rect(x - 22, cy - 22, 44, 44))
        start = self.loop_button_rect.right + u(166)
        end = self.trash_button_rect.left - u(166)
        self.seek_bar_rect = pg.Rect(start, cy - u(22), end - start, u(34))
        self._fs_title_key = None
        self._fs_base = self._fullscreen_plate()

    def _unit(self, pixels):
        return round(pixels * self._fs_scale)

    def _fullscreen_plate(self):
        base = pg.Surface(self.screen.get_size()).convert()
        w, h = base.get_size()
        split, top, bottom = self._fs_split, self._fs_top, self._fs_bottom
        u = self._unit
        base.fill(BG)
        # Reuse the compact face's dither and vertical film channel.
        pattern = pg.Surface((450, 600)).convert()
        _diagonal_background(pattern)
        well = pg.Rect(split, top, w - split, bottom - top)
        pg.transform.scale(pattern.subsurface((0, 0, 450, 568)), well.size, base.subsurface(well))
        art = self.current_art_rect
        rail = round(art.width * .4)
        base.fill(BG_WELL, (art.centerx - rail, top, rail * 2, well.h))
        for sign in (-1, 1):
            x = art.centerx + rail * sign
            base.fill(INK, (x, top, 2, well.h))
            base.fill((92, 78, 24), (x - sign * 4, top, 1, well.h))
            for y in range(top + 10, bottom, u(18)):
                base.fill((62, 58, 42), (x + sign * 4, y, 3, 2))
            for i in range(1, 4):
                gx = art.centerx + sign * (art.w // 2 + 19 + self._fs_meter_width * i // 3)
                base.fill((48, 47, 40), (gx, art.top, 1, art.h))

        base.fill(INK, (split - 3, 0, 3, bottom))
        base.fill(KEY, (split, 0, w - split, top))
        base.fill(INK, (split, top - 3, w - split, 3))
        self._fs_clock_x = split + round(well.w * .236)
        base.fill(INK, (split + round(well.w * .47), 27, 2, top - 54))
        for name in ('master', 'track'):
            x, y = self._knob_center(name)
            text = self._sd_label(20, name.upper(), INK, max_w=95)
            box = text.get_rect(center=(x, y - 69))
            base.blit(text, box)
            for a, b in ((x - 61, box.left - 6), (box.right + 6, x + 61)):
                base.fill(INK, (a, box.centery, b - a, 2))

        # Playlist and lower transport share the same inset, yellow line and hard shadow.
        base.fill(INK_HEADER, (0, 0, split - 3, self._fs_list.top))
        base.fill(KEY, (u(26), self._fs_list.top - 2, split - u(52), 2))
        channel = round(self._fs_pitch * .45)
        base.fill(BG_WELL, (self._fs_cover_x - channel, self._fs_list.top,
                            2 * channel, self._fs_list.height))
        for sign in (-1, 1):
            x = self._fs_cover_x + sign * channel
            base.fill(INK, (x, self._fs_list.top, 2, self._fs_list.h))
            base.fill((92, 78, 24), (x - sign * 4, self._fs_list.top, 1, self._fs_list.h))
        title = self._fs_title
        _key_plate(base, title.move(5, 5), SHADOW)
        _key_plate(base, title, INK, KEY)
        base.fill(INK_HEADER, (title.x + 3, title.y + 3, title.w - 16, u(34)))
        base.fill(LINE_DARK, (title.x + 10, title.y + u(37), title.w - 20, 1))
        base.fill(INK, (0, bottom, w, h - bottom))
        base.fill(KEY, (0, bottom, w, 3))
        return base

    def _draw_today(self, now):
        x, y = self._fs_clock_x, round(self._fs_top * .39)
        size = min(round(self._fs_top * .39), (x - self._fs_split) * 2 // 6)
        gap = max(4, size // 12)
        for i, digit in enumerate(now.strftime('%H%M')):
            key = ('clock', digit, size)
            glyph = self._v_text.get(key)
            if glyph is None:
                glyph = self._cache_text(key, pg.transform.scale(self._clock_digits[digit], (size, size)))
            dx = (i - 1.5) * (size + gap) + (-2 * gap if i < 2 else 2 * gap)
            _center(self.screen, glyph, (x + round(dx), y))
        for sign in (-1, 1):
            self.screen.fill(INK, (x - gap, y + sign * size // 5 - gap, gap * 2, gap * 2))
        y = round(self._fs_top * .78)
        day = self._sd_label(24, WEEK[now.weekday()], KEY)
        date = self._sd_label(28, now.strftime('%Y/%m/%d'), INK, max_w=size * 3)
        badge = pg.Rect(0, 0, day.get_width() + 20, 32)
        badge.midright = (x + (date.get_width() + badge.width + 15) // 2, y)
        self.screen.fill((132, 106, 4), badge.move(3, 3))
        self.screen.fill(INK, badge)
        _center(self.screen, day, badge.center)
        self.screen.blit(date, date.get_rect(midright=(badge.x - 15, y)))
        self._draw_volume_controls()

    def _track_text(self, path):
        title, artist = self.track_metadata.get(path, ('', ''))
        clean = ' '.join((title or Path(path).stem).replace('\0', '').split())
        return clean or 'Untitled', ' '.join(artist.replace('\0', '').split())

    def _list_label(self, text, size, color, width):
        """Truncate only at a glyph boundary, preserving the original font size."""
        key = ('list', text, size, color, width)
        if key in self._v_text:
            self._v_text.move_to_end(key)
            return self._v_text[key]
        font = self._pick_font(self._v_fonts[size], size, text)
        if font.size(text)[0] > width:
            lo, hi = 0, len(text)
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if font.size(text[:mid] + '...')[0] <= width:
                    lo = mid
                else:
                    hi = mid
            text = text[:lo].rstrip() + '...'
        return self._cache_text(key, font.render(text, True, color))

    def fullscreen_row_at(self, pos):
        return next((offset for box, offset in self._fs_rows if box.collidepoint(pos)), None)

    def _draw_playlist(self):
        u, split, area = self._unit, self._fs_split, self._fs_list
        n = len(self.playlist)
        cy = area.top // 2
        folder = Path(self.folder_path).name or 'ThunDecky'
        total = self._sd_label(24, f'{n:03} TRACKS', KEY, max_w=u(176))
        self.screen.blit(total, total.get_rect(midright=(split - u(32), cy)))
        name = self._list_label(folder, 36 if u(24) >= 30 else 24, PAPER, split - u(310))
        self.screen.blit(name, name.get_rect(midleft=(self.folder_button_rect.right + u(20), cy)))
        self._fs_rows.clear()
        if not n:
            self.screen.blit(self._empty_guide, self.folder_button_rect.move(0, u(40)).bottomleft)
            return
        delta = self.visual_offset if n > 1 else 0.
        nearest = floor(delta + .5)
        paths = []
        self.screen.set_clip(area)
        half = self._fs_count // 2
        for j in range(-half - 1, half + 2):
            if n <= self._fs_count and not (-(n // 2) <= j < n - n // 2):
                continue
            offset = nearest + j
            cy = area.centery + round((offset - delta) * self._fs_pitch)
            box = pg.Rect(u(22), 0, split - u(44), round(self._fs_pitch) - u(8))
            box.centery = cy
            if not area.colliderect(box):
                continue
            index = (self.current_index + offset) % n
            paths.append(self.playlist[index])
            self._fs_rows.append((box.clip(area), offset))
            self._draw_row(index, box, j == 0)
        self.screen.set_clip(None)
        self.prefetch_metadata(paths)

    def _draw_row(self, index, box, focus):
        u = self._unit
        path = self.playlist[index]
        title, artist = self._track_text(path)
        hot = box.collidepoint(self.mouse_pos) and self.pressed_control is None
        if focus:
            _key_plate(self.screen, box.move(4, 4), SHADOW)
            _key_plate(self.screen, box, INK, KEY, 3)
            self.screen.fill(KEY, (box.x + 6, box.y + 6, u(5), box.h - 12))
        elif hot:
            _key_plate(self.screen, box, INK_HEADER, DIM)
        x = self._fs_cover_x
        y = box.centery
        side = self._fs_thumb_size
        label = self._sd_label(24 if u(24) >= 30 else 20, f'{index + 1:03}',
                               KEY if focus else MUTED, max_w=u(40))
        _center(self.screen, label, (u(63), y))
        cover = self.get_small_art(index, side)
        self.screen.fill(INK, cover.get_rect(center=(x + 3, y + 3)).inflate(4, 4))
        _center(self.screen, cover, (x, y))
        if focus:
            pg.draw.rect(self.screen, KEY, cover.get_rect(center=(x, y)).inflate(6, 6), 2)

        start = x + side // 2 + u(26)
        end = box.right - u(21)
        width = end - start - u(128)
        size = 36 if u(24) >= 30 else 24
        text = self._list_label(title, size, KEY if focus else PAPER, width)
        line = self._list_label(artist or Path(path).suffix[1:].upper(),
                                24 if size == 36 else 18, PAPER if focus else MUTED, width)
        self.screen.blit(text, text.get_rect(midleft=(start, y - u(16))))
        self.screen.blit(line, line.get_rect(midleft=(start, y + u(18))))
        length = _timestamp(self.duration_cache.get(path) or None)
        timecode = self._sd_label(28 if size == 36 else 24, length, KEY if focus else MUTED,
                                  max_w=u(113))
        self.screen.blit(timecode, timecode.get_rect(midright=(end, y)))
        if not focus and not hot:
            self.screen.fill(LINE_DARK, (start, box.bottom + u(4), end - start, 1))

    def _draw_full_title(self, path, state, dt):
        rect, u = self._fs_title, self._unit
        title, artist = self._track_text(path) if path else ('ThunDecky', '')
        x, y = rect.x + u(20), rect.y + u(20)
        idx = self.current_index + 1 if path else 0
        for text, color in ((f'{idx:03}', KEY), ('/', SPOT), (f'{len(self.playlist):03}', MUTED)):
            label = self._sd_label(20, text, color)
            self.screen.blit(label, label.get_rect(midleft=(x, y)))
            x += label.get_width() + 7
        status = 'READY' if state == 'STOPPED' else state
        ink = ERR_COL if state == 'ERROR' else SPOT if state == 'PAUSED' else KEY
        label = self._sd_label(18, status, INK)
        badge = label.get_rect(midleft=(x + 15, y))
        self.screen.fill(ink, badge.inflate(16, 8))
        self.screen.blit(label, badge)
        caption = self.audio_error if state == 'ERROR' else artist
        if caption:
            line = self._list_label(caption, 20 if u(20) < 24 else 24,
                                    ERR_COL if state == 'ERROR' else PAPER,
                                    rect.right - badge.right - u(52))
            self.screen.blit(line, line.get_rect(midright=(rect.right - u(20), y)))
        if self._fs_title_key != (path, title):
            self._fs_title_key = (path, title)
            self._fs_scroll = 0.
            self._fs_glyphs = self._label(48 if u(36) >= 44 else 36, title, PAPER, max_h=u(52))
        glyphs = self._fs_glyphs
        width = rect.w - u(40)
        overflow = max(0, glyphs.get_width() - width)
        speed = u(46)
        if overflow and state != 'PAUSED':
            self._fs_scroll = (self._fs_scroll + dt) % (2.2 + overflow / speed)
        left = round(min(overflow, max(0., self._fs_scroll - 1.2) * speed))
        self.screen.blit(glyphs, (rect.x + u(20), rect.y + u(73) - glyphs.get_height() // 2),
                         (left, 0, width, glyphs.get_height()))

    def _draw_timeline(self, path, state, elapsed):
        bar, u = self.seek_bar_rect, self._unit
        duration = self.duration_cache.get(path) if path else None
        seconds = self.seek_preview_seconds if self.seeking else elapsed
        action = 'pause' if state in ('PLAYING', 'LOADING') else 'play'
        self._button('play', self._v_icons[action], not path)
        y = bar.centery
        cur = self._sd_label(28, _timestamp(seconds), PAPER, max_w=u(124))
        total = self._sd_label(28, _timestamp(duration or None), MUTED, max_w=u(124))
        self.screen.blit(cur, cur.get_rect(midright=(bar.x - u(20), y)))
        self.screen.blit(total, total.get_rect(midleft=(bar.right + u(20), y)))
        channel = pg.Rect(bar.x, y - u(5), bar.w, 2 * u(5))
        self.screen.fill(BG_WELL, channel)
        pg.draw.rect(self.screen, DIM, channel, 1)
        if not duration:
            return
        # Choose readable time intervals, including for hour-long recordings.
        minimum = duration * max(85, u(110)) / bar.width
        step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600)
                     if s >= minimum), 3600 * (1 + int(minimum // 3600)))
        for t in range(0, int(duration) + 1, step):
            tx = bar.x + round(bar.w * t / duration)
            self.screen.fill(DIM, (tx, channel.bottom + 3, 2, u(6)))
            _center(self.screen, self._sd_label(16, _timestamp(t), MUTED), (tx, y + u(27)))
        length = round(bar.w * max(0., min(1., seconds / duration)))
        self.screen.fill(KEY, (bar.x, channel.top + 1, length, channel.h - 2))
        hot = bar.collidepoint(self.mouse_pos) and self.pressed_control is None
        handle = pg.Rect(0, 0, u(11), u(27 if hot or self.seeking else 21))
        handle.center = (bar.x + length, y)
        self.screen.fill(SPOT, handle)
        self.screen.fill(PAPER, (handle.centerx - 1, handle.y + 3, 2, handle.h - 6))
        if hot or self.seeking:
            x = handle.centerx if self.seeking else self.mouse_pos[0]
            stamp = _timestamp(seconds if self.seeking else duration * (x - bar.x) / bar.w)
            _center(self.screen, self._sd_label(18, stamp, KEY), (x, y - u(23)))

    def draw_fullscreen(self, path, state, elapsed, dt, colors):
        self.screen.blit(self._fs_base, (0, 0))
        self._draw_today(datetime.now())
        self._draw_playlist()
        art = self.current_art_rect
        if path:
            plate, border = self._cover(self.current_index, art.w, True)
            self.screen.blit(plate, (art.x - border, art.y - border))
            self._register(art, border, 0)
            self._draw_levels(state, path, elapsed, dt, abs(self.visual_offset), colors,
                              art, self._fs_meter_width)
        else:
            _center(self.screen, self._get_placeholder_art(), art.center)
        self._draw_full_title(path, state, dt)
        self._draw_timeline(path, state, elapsed)
