"""ThunDecky compact player and shared instrument controls."""
from collections import OrderedDict
from datetime import datetime
from math import cos, sin, radians, exp, floor, pi
from pathlib import Path
import os
import time

import numpy as np
import pygame as pg

from thun_paths import ASSETS

BG = (38, 38, 38)
BG_WELL = (31, 31, 30)
INK = (18, 18, 18)
INK_HEADER = (27, 27, 26)
KEY = (247, 201, 4)
SPOT = (224, 147, 51)
PAPER = (243, 240, 230)
MUTED = (158, 156, 146)
DIM = (86, 84, 76)
LINE_DARK = (54, 54, 50)
SHADOW = (6, 6, 6)
ERR_COL = (232, 82, 62)

PANEL_X = 450
PANEL_RECT = pg.Rect(18, 400, 414, 124)
MASTER_CENTER, TRACK_CENTER = (525, 312), (525, 492)
KNOB_RADIUS = 56
ART_CENTER, ART_SIZE, SWIPE_SPACING = (225, 244), 250, 230
WEEK = ('MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN')


def _center(dest, src, pos):
    dest.blit(src, src.get_rect(center=pos))


def _polar(c, r, a):
    return (round(c[0] + r * cos(a)), round(c[1] + r * sin(a)))


def _lerp_color(a, b, t):
    t = max(0.0, min(1.0, t))
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def _lift_color(rgb, min_luma=72.0):
    r, g, b = rgb[:3]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if luma >= min_luma:
        return (int(r), int(g), int(b))
    # Preserve hue/chroma while ensuring dark cover edges never sink into #262626.
    if luma < 8.0:
        return (int(min_luma), int(min_luma * 0.96), int(min_luma * 0.88))
    scale = min(3.2, min_luma / max(1.0, luma))
    nr, ng, nb = min(255, round(r * scale)), min(255, round(g * scale)), min(255, round(b * scale))
    nluma = 0.2126 * nr + 0.7152 * ng + 0.0722 * nb
    if nluma < min_luma:
        blend = (min_luma - nluma) / max(1.0, 255.0 - nluma)
        nr = round(nr + (255 - nr) * blend)
        ng = round(ng + (255 - ng) * blend)
        nb = round(nb + (255 - nb) * blend)
    return (nr, ng, nb)


def _timestamp(seconds):
    if seconds is None:
        return '--:--'
    m, s = divmod(max(0, int(seconds)), 60)
    return f'{m//60}:{m%60:02}:{s:02}' if m >= 60 else f'{m}:{s:02}'


def _make_gradient_frame(colors, size):
    """8-point jacket-extracted gradient frame (TL, TM, TR, RM, BR, BM, BL, LM)."""
    if not colors:
        colors = [KEY] * 8
    elif len(colors) < 8:
        colors = list(colors) + [colors[0]] * (8 - len(colors))
    pts = [_lift_color(c, 66.0) for c in colors[:8]]
    tl, tm, tr, rm, br, bm, bl, lm = pts
    center = tuple(round(sum(ch) / 8) for ch in zip(*pts))
    base = pg.Surface((3, 3))
    base.set_at((0, 0), tl)
    base.set_at((1, 0), tm)
    base.set_at((2, 0), tr)
    base.set_at((0, 1), lm)
    base.set_at((1, 1), center)
    base.set_at((2, 1), rm)
    base.set_at((0, 2), bl)
    base.set_at((1, 2), bm)
    base.set_at((2, 2), br)
    return pg.transform.smoothscale(base, (size, size))


def _icon(name, color):
    """Icons rendered at five times their display size."""
    surf = pg.Surface((160, 160), pg.SRCALPHA)
    S = 5.0  # 32px logical grid -> 160px supersample canvas

    def stroke(points, ink=color, width=13):
        pts = [(round(S * x), round(S * y)) for x, y in points]
        if len(pts) >= 2:
            pg.draw.lines(surf, ink, False, pts, width)
        r = width // 2 + 1
        for p in pts:
            pg.draw.circle(surf, ink, p, r)

    if name == 'folder':
        pts = [(4.0, 25.0), (4.0, 7.0), (13.0, 7.0), (15.8, 10.2),
               (28.0, 10.2), (28.0, 25.0), (4.0, 25.0)]
        pg.draw.polygon(surf, (*color[:3], 42), [(round(S * x), round(S * y)) for x, y in pts])
        stroke(pts, width=12)
        stroke([(4.5, 13.8), (27.5, 13.8)], width=10)
    elif name == 'close':
        stroke([(8.5, 8.5), (23.5, 23.5)], width=14)
        stroke([(8.5, 23.5), (23.5, 8.5)], width=14)
    elif name == 'play':
        pg.draw.polygon(surf, color, [(48, 28), (134, 80), (48, 132)])
    elif name == 'pause':
        pg.draw.rect(surf, color, (40, 30, 28, 100))
        pg.draw.rect(surf, color, (92, 30, 28, 100))
    return pg.transform.smoothscale(surf, (32, 32))


def _ring(disabled):
    """4x supersampled industrial rotary dial plate with precision ticks and groove."""
    surf = pg.Surface((448, 448), pg.SRCALPHA)
    cx, cy = 224, 224
    tick_ink = (146, 126, 48) if disabled else INK
    tick_minor = (165, 142, 54) if disabled else (52, 44, 8)
    for i in range(37):
        a = radians(135.0 + i * 7.5)
        major = (i % 6 == 0)
        end_stop = (i == 0 or i == 36)
        r_in = 186 if major else 198
        r_out = 220 if end_stop else (216 if major else 212)
        w = 14 if end_stop else (11 if major else 6)
        pg.draw.line(surf, tick_ink if major else tick_minor,
                     _polar((cx, cy), r_in, a), _polar((cx, cy), r_out, a), w)
    # Recessed black channel ring for the active amber progress arc (keeps high contrast on yellow)
    groove_pts = [_polar((cx, cy), 169, radians(135.0 + i * 2.5)) for i in range(109)]
    groove_col = (158, 136, 52) if disabled else INK
    pg.draw.lines(surf, groove_col, False, groove_pts, 20)
    for end_pt in (groove_pts[0], groove_pts[-1]):
        pg.draw.circle(surf, groove_col, end_pt, 10)
    if not disabled:
        track_pts = [_polar((cx, cy), 169, radians(135.0 + i * 3.0)) for i in range(91)]
        pg.draw.lines(surf, (56, 54, 48), False, track_pts, 8)
    # Hard Neo-Brutalist offset shadow behind the rotary knob cap
    if not disabled:
        pg.draw.circle(surf, (132, 106, 4, 155), (cx + 12, cy + 12), 148)
    # Machined matte-black rotary cap with subtle concentric step
    cap_outer = (148, 128, 52) if disabled else INK
    cap_bevel = (166, 144, 62) if disabled else (46, 46, 42)
    cap_face = (156, 135, 56) if disabled else (28, 28, 27)
    pg.draw.circle(surf, cap_outer, (cx, cy), 148)
    pg.draw.circle(surf, cap_bevel, (cx, cy), 130, 5)
    pg.draw.circle(surf, cap_face, (cx, cy), 124)
    return pg.transform.smoothscale(surf, (112, 112))


def _diagonal_background(base):
    """Render the PixelEdition cut pattern once under the original instrument frame."""
    pitch = 3
    ix, iy = np.indices((PANEL_X // pitch, base.get_height() // pitch))
    x, y = ix * pitch, iy * pitch
    distance = y + x * .66
    upper = (distance - 235) / 116
    lower = (distance - 481) / 162
    band = np.where(upper < 1, upper, np.where((x > PANEL_X // 2) & (lower < 1), lower, 0))
    fade = np.maximum(0, 1 - np.minimum(x, PANEL_X - x) / 126) ** .8
    value = np.clip(band, 0, 1) * fade
    meters = (y >= 123) & (y < 372) & (x >= 18) & (x < 432)
    value[meters] = np.minimum(value[meters], .58)

    swatches = [(28,28,28), _lerp_color(BG, KEY, .13),
                _lerp_color(BG, KEY, .24), _lerp_color(BG, SPOT, .43)]
    colors = np.array([BG, *swatches[1:], _lerp_color(BG, SPOT, .69),
                       _lerp_color(BG, KEY, .81)], dtype=np.uint8)
    bayer = np.array([[0,8,2,10], [12,4,14,6], [3,11,1,9], [15,7,13,5]])
    threshold = (bayer[iy % 4, ix % 4] + .5) / 16
    levels = np.floor(value * (len(colors) - 1) + threshold).astype(int)
    plate = base.subsurface((0, 0, PANEL_X, base.get_height()))
    pg.transform.scale(pg.surfarray.make_surface(colors[levels]), plate.get_size(), plate)
    for i, color in enumerate(swatches):
        plate.fill(color, (78 + 11 * i, 577, 9, 9))


def _key_plate(surface, rect, fill, border=None, thickness=2):
    """Match the transport panel's 45-degree cut, including the hard shadow."""
    def outline(box, cut):
        x, y = box.left, box.top
        r, b = box.right - 1, box.bottom - 1
        return [(x, y), (r - cut, y), (r, y + cut), (r, b), (x, b)]

    pg.draw.polygon(surface, border or fill, outline(rect, 10))
    if border is not None:
        inner = rect.inflate(-2 * thickness, -2 * thickness)
        pg.draw.polygon(surface, fill, outline(inner, 10 - round(.586 * thickness)))


def _repeat_face(size, active, hovered=False):
    """Single open octagonal arrow on a 44px key, with no centre glyph."""
    scale = 8
    face = pg.Surface((44 * scale, 44 * scale))
    face.fill(KEY if active else INK)
    fg = (0, 0, 0) if active else KEY if hovered else (191, 189, 178)
    band = [(37, 17), (37, 29), (29, 37), (15, 37), (7, 29), (7, 15), (15, 7), (23, 7),
            (23, 13), (18, 13), (13, 18), (13, 26), (18, 31), (26, 31), (31, 26), (31, 17)]
    tip = [(22, 4), (31, 10), (22, 16)]
    for points in (band, tip):
        pg.draw.polygon(face, fg, [(x * scale, y * scale) for x, y in points])
    key = pg.Surface(size, pg.SRCALPHA)
    border = None if active else KEY if hovered else (112, 110, 102)
    _key_plate(key, key.get_rect(), KEY if active else INK, border, thickness=3)
    glyph = pg.transform.smoothscale(face, size)
    glyph.set_colorkey(KEY if active else INK)
    key.blit(glyph, (0, 0))
    return key


class VisualMixin:
    def init_visual(self):
        self.minimize_button_rect = pg.Rect(508, 6, 26, 22)
        self.fullscreen_button_rect = pg.Rect(536, 6, 26, 22)
        self.close_button_rect = pg.Rect(564, 6, 26, 22)
        self.loop_button_rect = pg.Rect(18, 538, 44, 44)
        self.trash_button_rect = pg.Rect(388, 538, 44, 44)
        self.play_button_rect = pg.Rect(34, 469, 44, 44)
        self.seek_bar_rect = pg.Rect(94, 479, 200, 24)
        self.master_knob_rect = pg.Rect(469, 256, 112, 112)
        self.track_knob_rect = pg.Rect(469, 436, 112, 112)
        self.master_readout_rect = pg.Rect(474, 369, 102, 24)
        self.track_readout_rect = pg.Rect(474, 549, 102, 24)
        self.current_art_rect = pg.Rect(100, 119, 250, 250)
        self.next_box_rect = pg.Rect(134, 0, 182, 104)
        self.prev_box_rect = pg.Rect(134, 526, 182, 48)

        self._v_art = OrderedDict()
        self._v_text = OrderedDict()
        self._v_arc_cache = {}
        self._v_title_key = None
        self._v_clock_key = None
        self._v_tick = time.monotonic()
        self._v_loop = float(self.loop_one)
        self._v_offset = 0.0
        self._v_direction = 1
        self._v_meter = [0.0] * 24
        self._v_peak = [0.0] * 24
        self._v_meter_path = None
        self._v_rings = [_ring(False), _ring(True)]
        self._v_icons = {
            'play': _icon('play', INK),
            'pause': _icon('pause', INK),
            'folder': _icon('folder', KEY),
            'folder_hover': _icon('folder', SPOT),
            'close_dark': pg.transform.smoothscale(_icon('close', INK), (16, 16)),
            'close_light': pg.transform.smoothscale(_icon('close', KEY), (16, 16)),
        }
        self._v_folder_icon = self.load_ui_image(os.path.join('UI', 'FolderUI.png'), 44)
        if self._v_folder_icon is None:
            self._v_folder_icon = pg.transform.smoothscale(self._v_icons['folder'], (44, 44))
        # Align visible ink, excluding transparent padding and faint antialiasing.
        bounds = self._v_folder_icon.get_bounding_rect(min_alpha=128)
        self.folder_button_rect = self._v_folder_icon.get_rect(
            topleft=(self.loop_button_rect.left - bounds.x,
                     self.screen.get_height() - self.loop_button_rect.bottom - bounds.y)
        ).inflate(2, 2)
        size = self.loop_button_rect.size
        self._repeat_off = _repeat_face(size, False)
        self._repeat_hover = _repeat_face(size, False, True)
        self._repeat_on = _repeat_face(size, True)

        here = ASSETS / 'fonts'
        sd_path = str(here / 'x14y20pxScoreDozer.ttf')
        pm_path = str(here / 'PixelMplus12-Bold.ttf')
        gm_path = str(here / 'Galmuri14.ttf')
        tektur = str(here / 'Tektur-ExtraBold.ttf')
        self._no_image_font = self.load_custom_font(tektur, 36, is_ui=True)
        clock_font = self.load_custom_font(sd_path, 80, is_ui=True)
        self._clock_digits = {}
        for digit in '0123456789':
            raw = clock_font.render(digit, False, INK).convert_alpha()
            ink = raw.get_bounding_rect()
            glyph = raw.subsurface(ink).copy() if ink.width and ink.height else raw
            self._clock_digits[digit] = pg.transform.smoothscale(glyph, (50, 50))

        # PixelMplus12-Bold (titles + compatibility)
        self._v_fonts = {}
        for size in (16, 18, 20, 22, 24, 36, 48):
            self._v_fonts[size] = self.load_custom_font(pm_path, size, is_ui=False)
        # ScoreDozer (bold industrial display numerals & headings)
        self._v_sd = {}
        for size in (14, 16, 18, 20, 24, 28, 32, 40, 60):
            self._v_sd[size] = self.load_custom_font(sd_path, size, is_ui=True)
        # Galmuri14 (crisp fine caption typography + fallback for rare title glyphs)
        self._v_fine = {}
        for size in (14, 16, 20, 24):
            self._v_fine[size] = self.load_custom_font(gm_path, size, is_ui=False)
        self._v_sys_fallback = {}
        self._v_notdef = {}
        for size, font in self._v_fonts.items():
            try:
                m = font.metrics('\uE000')
                nd_m = m[0] if m else None
                nd_b = pg.image.tobytes(font.render('\uE000', False, (255, 255, 255)), 'RGBA')
                self._v_notdef[size] = (nd_m, nd_b)
            except Exception:
                self._v_notdef[size] = (None, None)

        self._v_title_fade_l, self._v_title_fade_r = self._make_edge_fades(14, 34)
        self._v_base = self._static_plate()
        self._v_panel = self._transport_plate()
        self._empty_guide = self._make_empty_guide()

    def _make_empty_guide(self):
        """Empty playlist label with a slim two-tone edge."""
        guide = pg.Surface((272, 66), pg.SRCALPHA)
        guide.fill(INK)
        pg.draw.polygon(guide, (0, 0, 0, 0), [(253, 0), (271, 0), (271, 18)])
        guide.fill(KEY, (0, 0, 6, 66))
        guide.fill(SPOT, (6, 0, 3, 66))
        guide.fill((85, 81, 61), (21, 9, 219, 1))
        guide.fill((85, 81, 61), (21, 56, 202, 1))
        for x in (230, 238, 246, 254):
            pg.draw.polygon(guide, KEY, [(x, 59), (x+4, 53), (x+7, 53), (x+3, 59)])
        prefix = self._label(20, '左上から', PAPER)
        action = self._label(20, 'ファイルを開く', KEY)
        _center(guide, prefix, (68, 33))
        _center(guide, action, (180, 33))
        return guide

    @staticmethod
    def _make_edge_fades(width, height):
        left = pg.Surface((width, height), pg.SRCALPHA)
        right = pg.Surface((width, height), pg.SRCALPHA)
        for x in range(width):
            a_l = round(255 * (1.0 - x / max(1, width - 1)) ** 1.5)
            a_r = round(255 * (x / max(1, width - 1)) ** 1.5)
            pg.draw.line(left, (*INK, a_l), (x, 0), (x, height - 1))
            pg.draw.line(right, (*INK, a_r), (x, 0), (x, height - 1))
        return left, right

    def invalidate_visual_cache(self, path=None):
        for k in list(getattr(self, '_v_art', ())):
            if path is None or k[0] == path:
                del self._v_art[k]

    def readout_at(self, pos):
        if self.master_readout_rect.collidepoint(pos):
            return 'master'
        if self.track_readout_rect.collidepoint(pos):
            return 'track'
        return None

    def knob_at(self, pos):
        if self.readout_at(pos) is not None:
            return None
        for name in ('master', 'track'):
            x, y = self._knob_center(name)
            if (x - pos[0]) ** 2 + (y - pos[1]) ** 2 <= KNOB_RADIUS ** 2:
                return name
        return None

    def _cache_text(self, key, surf):
        if surf.get_width() * surf.get_height() > 36000:
            return surf
        self._v_text[key] = surf
        if len(self._v_text) > 192:
            self._v_text.popitem(last=False)
        return surf

    def _has_missing_glyph(self, font, size, text):
        try:
            metrics = font.metrics(text)
            if not metrics:
                return False
            if any(m is None for m in metrics):
                return True
            nd_m, nd_b = self._v_notdef.get(size, (None, None))
            if nd_m is not None and nd_b is not None:
                for ch, m in zip(text, metrics):
                    if m == nd_m and not ch.isspace():
                        if pg.image.tobytes(font.render(ch, False, (255, 255, 255)), 'RGBA') == nd_b:
                            return True
        except Exception:
            return False
        return False

    def _pick_font(self, primary, size, text):
        """Return primary font unless text contains missing/.notdef glyphs."""
        if not text or not self._has_missing_glyph(primary, size, text):
            return primary
        alt = self._v_fine.get(size)
        if alt is not None:
            try:
                m_nd = alt.metrics('\uE000')
                nd_m = m_nd[0] if m_nd else None
                metrics = alt.metrics(text)
                if metrics and all(m is not None and m != nd_m for m in metrics):
                    return alt
            except Exception:
                pass
        fb = self._v_sys_fallback.get(size)
        if fb is None:
            try:
                fb = pg.font.SysFont('Meiryo UI', max(12, size - 2), bold=True)
            except Exception:
                fb = primary
            self._v_sys_fallback[size] = fb
        return fb

    def _label(self, size, text, color=INK, max_w=0, max_h=0):
        k = ('pm', size, text, color, max_w, max_h)
        if k in self._v_text:
            self._v_text.move_to_end(k)
            return self._v_text[k]
        font = self._pick_font(self._v_fonts[size], size, text)
        w, h = font.size(text)
        fit = min(1.0, max_w / max(w, 1) if max_w else 1.0, max_h / max(h, 1) if max_h else 1.0)
        surf = font.render(text, True, color)
        if fit < 1.0:
            surf = pg.transform.smoothscale(surf, (max(1, int(w * fit)), max(1, int(h * fit))))
        return self._cache_text(k, surf)

    def _sd_label(self, size, text, color=INK, max_w=0, max_h=0, aa=None):
        """Render ScoreDozer display typography cropped to tight ink bounds for exact grid alignment."""
        if aa is None:
            aa = size not in (20, 40, 60)
        k = ('sd', size, text, color, max_w, max_h, aa)
        if k in self._v_text:
            self._v_text.move_to_end(k)
            return self._v_text[k]
        font = self._v_sd[size]
        raw = font.render(text, aa, color)
        ink = raw.get_bounding_rect()
        if ink.width and ink.height:
            surf = raw.subsurface(ink).copy()
        else:
            surf = raw
        w, h = surf.get_size()
        fit = min(1.0, max_w / max(w, 1) if max_w else 1.0, max_h / max(h, 1) if max_h else 1.0)
        if fit < 1.0:
            if surf.get_bitsize() < 24:
                surf = surf.convert_alpha()
            surf = pg.transform.smoothscale(surf, (max(1, int(w * fit)), max(1, int(h * fit))))
        return self._cache_text(k, surf)

    def _fine_label(self, size, text, color=MUTED, max_w=0, max_h=0):
        k = ('gm', size, text, color, max_w, max_h)
        if k in self._v_text:
            self._v_text.move_to_end(k)
            return self._v_text[k]
        font = self._v_fine[size]
        w, h = font.size(text)
        fit = min(1.0, max_w / max(w, 1) if max_w else 1.0, max_h / max(h, 1) if max_h else 1.0)
        surf = font.render(text, True, color)
        if fit < 1.0:
            surf = pg.transform.smoothscale(surf, (max(1, int(w * fit)), max(1, int(h * fit))))
        return self._cache_text(k, surf)

    def _static_plate(self):
        base = pg.Surface((600, 600)).convert()
        base.fill(BG)

        _diagonal_background(base)
        self._empty_background = base.subsurface((0, 0, PANEL_X - 2, base.get_height())).copy()

        # Architectural vertical carousel channel (modernized evolution of the classic yellow rail)
        ch_l, ch_r = 123, 327
        base.fill(BG_WELL, (ch_l, 0, ch_r - ch_l, 600))
        # Subtle recessed vertical shadows & muted industrial guide rails
        pg.draw.line(base, INK, (ch_l - 1, 0), (ch_l - 1, 600), 2)
        pg.draw.line(base, INK, (ch_r + 1, 0), (ch_r + 1, 600), 2)
        pg.draw.line(base, (92, 78, 24), (ch_l + 3, 0), (ch_l + 3, 600), 1)
        pg.draw.line(base, (92, 78, 24), (ch_r - 3, 0), (ch_r - 3, 600), 1)
        # Mechanical sprocket/film tick notches along the outer rail edges
        for y in range(12, 594, 18):
            base.fill((62, 58, 42), (ch_l - 5, y, 3, 2))
            base.fill((62, 58, 42), (ch_r + 3, y, 3, 2))

        # Subtle studio meter scale guides behind left/right visualizer wings
        for gx in (20, 40, 60, 390, 410, 430):
            pg.draw.line(base, (46, 46, 42), (gx, 121), (gx, 367), 1)
        for by in (119, 369):
            pg.draw.line(base, (58, 56, 48), (20, by), (82, by), 1)
            pg.draw.line(base, (58, 56, 48), (368, by), (430, by), 1)

        # Right solid yellow instrument panel + hard ink spine separator
        base.fill(KEY, (PANEL_X, 0, 150, 600))
        base.fill(INK, (PANEL_X - 2, 0, 2, 600))

        # Rotary knob headings flanked by fine industrial engraved lines
        for label, cy in (('MASTER', 234), ('TRACK', 418)):
            surf = self._sd_label(20, label, INK, max_w=100)
            rect = surf.get_rect(center=(525, cy))
            base.blit(surf, rect)
            if rect.left - 468 >= 6:
                pg.draw.line(base, INK, (462, cy), (rect.left - 6, cy), 2)
                pg.draw.line(base, INK, (rect.right + 6, cy), (588, cy), 2)

        return base

    @staticmethod
    def _transport_plate():
        w, h = PANEL_RECT.size
        plate = pg.Surface((w + 4, h + 4), pg.SRCALPHA)
        cut = 14
        corners = [(0, 0), (w - cut, 0), (w, cut), (w, h), (0, h)]
        pg.draw.polygon(plate, SHADOW, [(x + 4, y + 4) for x, y in corners])
        pg.draw.polygon(plate, INK, corners)
        # Subtle recessed top metadata header strip
        hdr = [(2, 2), (w - cut - 1, 2), (w - 2, cut + 1), (w - 2, 27), (2, 27)]
        pg.draw.polygon(plate, INK_HEADER, hdr)
        pg.draw.line(plate, LINE_DARK, (10, 27), (w - 10, 27), 1)
        pg.draw.polygon(plate, KEY, corners, 2)
        return plate

    def _cover(self, index, size, focus):
        path = self.playlist[index]
        src, colors = self.get_art_data(index)
        edge_cols = tuple(colors[:8]) if colors and len(colors) >= 8 else (KEY,) * 8
        key = (path, size, focus, edge_cols)
        old = self._v_art.get(key)
        if old and old[0] is src:
            self._v_art.move_to_end(key)
            return old[1], old[2]

        # Frame geometry: outer 1px ink crisp edge -> jacket-extracted gradient bezel -> dark mat -> art
        pad = 4 if focus else 3
        bezel = 8 if focus else 5
        edge = 1
        border = edge + bezel + pad
        frame_w = size + border * 2
        shadow_off = 5 if focus else 3

        plate = pg.Surface((frame_w + shadow_off, frame_w + shadow_off), pg.SRCALPHA)
        pg.draw.rect(plate, (*SHADOW, 225 if focus else 175),
                     (shadow_off, shadow_off, frame_w, frame_w))
        pg.draw.rect(plate, INK, (0, 0, frame_w, frame_w))

        grad_size = frame_w - edge * 2
        grad = _make_gradient_frame(edge_cols, grad_size)
        if not focus:
            grad.fill((176, 176, 176), special_flags=pg.BLEND_RGB_MULT)
        plate.blit(grad, (edge, edge))

        # Industrial corner micro-notches on the focused cover frame
        if focus:
            for cx, cy in ((edge, edge), (frame_w - edge - 3, edge),
                           (edge, frame_w - edge - 3), (frame_w - edge - 3, frame_w - edge - 3)):
                plate.fill(INK, (cx, cy, 3, 3))

        inner_pos = edge + bezel
        inner_size = size + pad * 2
        pg.draw.rect(plate, INK, (inner_pos, inner_pos, inner_size, inner_size))

        if src is not None:
            scaled = src if src.get_size() == (size, size) else pg.transform.smoothscale(src, (size, size))
            plate.blit(scaled, (border, border))
            if not focus:
                dimmer = pg.Surface((size, size), pg.SRCALPHA)
                dimmer.fill((0, 0, 0, 82))
                plate.blit(dimmer, (border, border))

        self._v_art[key] = (src, plate, border)
        # A fullscreen plate can be several MiB. Keep only nearby large covers.
        if len(self._v_art) > (5 if self.fullscreen else 32):
            self._v_art.popitem(last=False)
        return plate, border

    def _register(self, rect, border, shift):
        """Pixel-exact symmetric 13x13 (3px thick) square cross registration marks."""
        arm = 6  # total span = 2*arm + 1 = 13px (odd -> exact center symmetry)
        thick = 3
        half_t = thick // 2  # 1px each side of center

        def draw_cross(cx, cy, color):
            self.screen.fill(color, (cx - arm, cy - half_t, arm * 2 + 1, thick))
            self.screen.fill(color, (cx - half_t, cy - arm, thick, arm * 2 + 1))

        for sx, sy in ((-1, -1), (1, 1)):
            cx = (rect.left - border - 8) if sx < 0 else (rect.right + border + 8)
            cy = (rect.top - border - 8) if sy < 0 else (rect.bottom + border + 8)
            draw_cross(cx + 2, cy + 2, SHADOW)
            if shift:
                draw_cross(cx, cy + shift, SPOT)
            draw_cross(cx, cy, KEY)

    def _draw_reel(self):
        n = len(self.playlist)
        delta = getattr(self, 'visual_offset', 0.0) if n > 1 else 0.0
        nearest = floor(delta + 0.5)
        if delta != self._v_offset:
            self._v_direction = 1 if delta > self._v_offset else -1
        self._v_offset = delta
        shift = self._v_direction * round(6 * abs(delta - nearest))
        shift = max(-3, min(3, shift))

        self.current_art_rect = pg.Rect(0, 0, 0, 0)
        self.prev_box_rect = pg.Rect(0, 0, 0, 0)
        self.next_box_rect = pg.Rect(0, 0, 0, 0)

        if not n:
            self.screen.blit(self._empty_background, (0, 0))
            self.screen.blit(self._empty_guide, self.folder_button_rect.move(6, 6).bottomright)
            return 0.0

        order = (nearest - 2, nearest + 2, nearest + 1, nearest - 1, nearest) if n > 1 else (0,)
        for k in order:
            d = delta - k
            weight = max(0.0, 1.0 - abs(d))
            size = 180 + 2 * round(35 * weight * weight * (3 - 2 * weight))
            rect = pg.Rect(0, 0, size, size)
            rect.center = (ART_CENTER[0], round(ART_CENTER[1] + SWIPE_SPACING * d))
            if rect.bottom < -16 or rect.top > 616:
                continue
            idx = (self.current_index + k) % n if n else 0
            focus = (k == nearest)
            plate, border = self._cover(idx, size, focus)
            self.screen.blit(plate, (rect.left - border, rect.top - border))
            if focus:
                self._register(rect, border, shift)
            if n:
                if k == 0:
                    self.current_art_rect = rect.clip((0, 0, PANEL_X, PANEL_RECT.top))
                elif k == 1:
                    self.next_box_rect = rect.clip((0, 0, PANEL_X, PANEL_RECT.top))
                elif k == -1:
                    self.prev_box_rect = rect.clip((0, PANEL_RECT.bottom + 2, PANEL_X, 600 - PANEL_RECT.bottom - 2))

        return abs(delta - nearest)

    def _draw_levels(self, state, path, elapsed, dt, slide_dist, colors, art=None, max_len=61):
        """Jacket-edge-extracted gradient stereo spectrum bars with peak-hold chips."""
        if path != self._v_meter_path:
            self._v_meter_path = path
            if not path:
                self._v_meter = [0.0] * 24
                self._v_peak = [0.0] * 24
            else:
                self._v_peak = list(self._v_meter)

        if not path:
            return
        row = None
        if state == 'PLAYING':
            with self.spectrum_lock:
                data = self.spectrum_cache.get(path)
            if data is not None:
                spectrum, fps = data
                i = int(elapsed * fps)
                if 0 <= i < len(spectrum):
                    row = spectrum[i]
        scale = self.get_visualizer_volume_scale() if row is not None else 0.0
        # Smoothly attenuate visualizer while sliding instead of snapping off abruptly
        slide_att = max(0.25, 1.0 - min(1.0, slide_dist * 1.4))
        scale *= slide_att

        rise = 1.0 - exp(-dt * 58.0)
        fall = 1.0 - exp(-dt * 13.0)
        peak_fall = 1.0 - exp(-dt * (4.5 if row is not None else 14.0))

        if colors and len(colors) >= 8:
            tl, _, tr, rm, br, _, bl, lm = [_lift_color(c, 78.0) for c in colors[:8]]
        else:
            tl = lm = bl = KEY
            tr = rm = br = KEY

        art = art or pg.Rect(100, 119, 250, 250)
        left_anchor, right_anchor = art.left - 19, art.right + 19
        pitch = (art.height - 10) / len(self._v_meter)
        bar_h = max(2, round(pitch * .7))

        for i, level in enumerate(self._v_meter):
            target = min(1.0, max(0.0, float(row[i]) * scale)) if row is not None and i < len(row) else 0.0
            level += (target - level) * (rise if target > level else fall)
            if level < 0.004:
                level = 0.0
            self._v_meter[i] = level

            peak = self._v_peak[i]
            if not path:
                peak = 0.0
            elif level >= peak:
                peak = level
            else:
                peak = max(level, peak - (peak - level) * peak_fall - (0.06 if row is not None else 0.35) * dt)
                if peak < 0.02:
                    peak = 0.0
            self._v_peak[i] = peak

            t = i / 23.0
            if t <= 0.5:
                col_l = _lerp_color(tl, lm, t * 2.0)
                col_r = _lerp_color(tr, rm, t * 2.0)
            else:
                col_l = _lerp_color(lm, bl, (t - 0.5) * 2.0)
                col_r = _lerp_color(rm, br, (t - 0.5) * 2.0)

            y = art.top + 5 + round(pitch * i)
            # Resting baseline anchor ticks
            self.screen.fill((72, 70, 62), (left_anchor, y, 2, bar_h))
            self.screen.fill((72, 70, 62), (right_anchor - 2, y, 2, bar_h))

            length = round(max_len * level)
            if length > 0:
                # Subtle hard offset shadow
                self.screen.fill(SHADOW, (left_anchor - length + 2, y + 2, length, bar_h))
                self.screen.fill(SHADOW, (right_anchor + 2, y + 2, length, bar_h))
                # Gradient-extracted bars
                self.screen.fill(col_l, (left_anchor - length, y, length, bar_h))
                self.screen.fill(col_r, (right_anchor, y, length, bar_h))

            peak_len = round(max_len * peak)
            if peak_len >= 5 and peak_len > length + 2 and (length > 0 or peak > 0.08):
                tip_l = _lerp_color(col_l, PAPER, 0.35)
                tip_r = _lerp_color(col_r, PAPER, 0.35)
                self.screen.fill(tip_l, (left_anchor - peak_len, y, 3, bar_h))
                self.screen.fill(tip_r, (right_anchor + peak_len - 3, y, 3, bar_h))

    def _knob_arc(self, ratio):
        """Cached 2x supersampled smooth amber progress arc for the rotary dial groove."""
        step = round(max(0.0, min(1.0, ratio)) * 120)
        if step <= 0:
            return None
        cached = self._v_arc_cache.get(step)
        if cached is not None:
            return cached
        surf = pg.Surface((224, 224), pg.SRCALPHA)
        frac = step / 120.0
        n = max(4, round(frac * 72))
        pts = [_polar((112, 112), 84.5, radians(135.0 + 270.0 * frac * (s / n))) for s in range(n + 1)]
        pg.draw.lines(surf, SPOT, False, pts, 7)
        pg.draw.circle(surf, SPOT, pts[0], 3)
        pg.draw.circle(surf, SPOT, pts[-1], 3)
        out = pg.transform.smoothscale(surf, (112, 112))
        if len(self._v_arc_cache) > 128:
            self._v_arc_cache.clear()
        self._v_arc_cache[step] = out
        return out

    def _draw_dial(self, name, center, value, lo, hi, number, disabled=False):
        active = not disabled and getattr(self, 'dragging_knob', None) == name
        editing = not disabled and getattr(self, 'editing_knob', None) == name
        mouse = getattr(self, 'mouse_pos', (-1, -1))
        hovered = (not disabled and not active and getattr(self, 'pressed_control', None) is None
                   and self.knob_at(mouse) == name)
        _center(self.screen, self._v_rings[disabled], center)

        if not disabled:
            ratio = self.value_to_slider_ratio(value, lo, hi)
            arc = self._knob_arc(ratio)
            if arc is not None:
                _center(self.screen, arc, center)
            # Pointer needle (exact angle matches regression needle check at r=24px)
            a = radians(135.0 + 270.0 * ratio)
            pg.draw.line(self.screen, SPOT, _polar(center, 6, a), _polar(center, 34, a), 5)
            pg.draw.circle(self.screen, SPOT, _polar(center, 33, a), 2)
            # Center pivot & interactive ring feedback
            if active:
                pg.draw.circle(self.screen, PAPER, center, 36, 2)
            elif hovered:
                pg.draw.circle(self.screen, (112, 110, 102), center, 36, 1)
            pg.draw.circle(self.screen, SPOT if active else PAPER, center, 5)
            pg.draw.circle(self.screen, INK, center, 2)

        box = self.master_readout_rect if name == 'master' else self.track_readout_rect
        readout_hover = (not disabled and not active and not editing
                         and getattr(self, 'pressed_control', None) is None
                         and box.collidepoint(mouse))
        if editing:
            raw_text = getattr(self, '_edit_text', '')
            out_of_range = False
            if raw_text and raw_text != '.':
                try:
                    val_num = float(raw_text)
                    out_of_range = (val_num < lo or val_num > hi)
                except ValueError:
                    out_of_range = True
            self.screen.fill((132, 106, 4), box.move(2, 2))
            self.screen.fill(INK, box)
            pg.draw.rect(self.screen, ERR_COL if out_of_range else SPOT, box, 2)
            disp = raw_text
            if getattr(self, '_edit_replace_all', False) and disp:
                surf = self._sd_label(20, disp, INK, max_w=90, max_h=18)
                hi_r = surf.get_rect(center=box.center).inflate(6, 4)
                self.screen.fill(SPOT, hi_r)
                self.screen.blit(surf, surf.get_rect(center=box.center))
            else:
                if disp:
                    surf = self._sd_label(20, disp, PAPER, max_w=86, max_h=18)
                    tr = surf.get_rect(center=box.center)
                    self.screen.blit(surf, tr)
                    cx = min(box.right - 6, tr.right + 3)
                else:
                    cx = box.centerx
                blink = int((time.monotonic() - getattr(self, '_edit_cursor_t', 0.0)) * 2.0) % 2 == 0
                if blink:
                    self.screen.fill(KEY, (cx, box.top + 4, 2, box.height - 8))
            return

        if active:
            self.screen.fill((132, 106, 4), box.move(2, 2))
            self.screen.fill(INK, box)
            pg.draw.rect(self.screen, SPOT, box, 1)
        elif readout_hover:
            pg.draw.rect(self.screen, (124, 100, 8), box, 1)
        color = SPOT if active else ((122, 104, 38) if disabled else INK)
        _center(self.screen, self._sd_label(20, number, color, max_w=92, max_h=20), box.center)

    def _clock_square(self, hh, mm):
        """Tight 104x104 2x2 square monolith clock (50x50 cells, 4px vertical & horizontal gap)."""
        surf = pg.Surface((104, 104), pg.SRCALPHA)
        for row, pair in enumerate((hh, mm)):
            for col, digit in enumerate(pair):
                surf.blit(self._clock_digits[digit], (col * 54, row * 54))
        return surf

    def draw_right_panel(self, now=None):
        now = now or datetime.now()
        key = (f'{now.hour:02}:{now.minute:02}', f'{now.month:02}/{now.day:02}',
               str(now.year), WEEK[now.weekday()])
        if self._v_clock_key != key:
            self._v_clock_key = key
            hh, mm = key[0].split(':')
            full_date = f'{key[2]}/{key[1]}'
            self._v_clock = (
                self._clock_square(hh, mm),
                self._sd_label(18, full_date, INK, max_w=126, max_h=18),
                self._sd_label(18, key[3], KEY, max_w=56, max_h=16),
            )
        face, full_date_surf, day_surf = self._v_clock
        self.screen.blit(face, face.get_rect(midtop=(525, 32)))
        _center(self.screen, full_date_surf, (525, 154))

        # Centered inverted Neo-Brutalist black weekday pill right below YYYY/MM/DD
        badge = pg.Rect(491, 172, 68, 24)
        self.screen.fill((132, 106, 4), badge.move(2, 2))
        self.screen.fill(INK, badge)
        _center(self.screen, day_surf, badge.center)

        self._draw_volume_controls()

    def _draw_volume_controls(self):
        master = self.get_master_volume_value()
        track = self.get_track_volume_percent() if self.playlist else 0
        self._draw_dial('master', self._knob_center('master'), master, 0, 25, f'{master:05.2f}')
        self._draw_dial('track', self._knob_center('track'), track, 1, 200,
                        f'{track:.1f}%' if self.playlist else '--.-%', not self.playlist)

    def _draw_window_marks(self):
        pressed = getattr(self, 'pressed_control', None)
        mouse = getattr(self, 'mouse_pos', (-1, -1))
        for name in ('minimize', 'fullscreen', 'close'):
            rect = getattr(self, name + '_button_rect')
            is_down = pressed == name
            is_hover = pressed is None and rect.collidepoint(mouse)
            if is_down:
                self.screen.fill(INK, rect.move(0, 1))
            elif is_hover:
                pg.draw.rect(self.screen, INK, rect, 1)
            cx, cy = rect.centerx, rect.centery + (1 if is_down else 0)
            if name == 'minimize':
                self.screen.fill(KEY if is_down else INK, (cx - 6, cy, 12, 2))
            elif name == 'fullscreen':
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        a, b = (2, 7) if self.fullscreen else (7, 2)
                        pg.draw.lines(self.screen, KEY if is_down else INK, False,
                                      [(cx + sx*b, cy + sy*a), (cx + sx*a, cy + sy*a),
                                       (cx + sx*a, cy + sy*b)], 2)
            else:
                mark = self._v_icons['close_light'] if is_down else self._v_icons['close_dark']
                _center(self.screen, mark, (cx, cy))

    def _draw_repeat(self, dt):
        hit = self.loop_button_rect
        held = getattr(self, 'pressed_control', None)
        face = hit.move(2, 2) if held == 'loop' else hit
        hot = held == 'loop' or (held is None and hit.collidepoint(self.mouse_pos))
        _key_plate(self.screen, hit.move(3, 3), SHADOW)
        # Reveal the black glyph together with the yellow face, including on reversal.
        delta = dt / .12 if self.loop_one else -dt / .12
        self._v_loop = min(1.0, max(0.0, self._v_loop + delta))
        t = self._v_loop
        height = round(hit.h * t * t * (3 - 2 * t))
        if height < hit.h:
            self.screen.blit(self._repeat_hover if hot else self._repeat_off, face)
        if height:
            area = pg.Rect(0, hit.h - height, hit.w, height)
            self.screen.blit(self._repeat_on, (face.x, face.bottom - height), area)

    def _button(self, name, icon, disabled=False):
        hit = getattr(self, name + '_button_rect')
        pressed = not disabled and getattr(self, 'pressed_control', None) == name
        hovered = (not disabled and not pressed and getattr(self, 'pressed_control', None) is None
                   and hit.collidepoint(getattr(self, 'mouse_pos', (-1, -1))))
        face = hit.move(2, 2) if pressed else hit
        is_primary = (name == 'play')
        if disabled:
            fill = (62, 62, 58)
            border = (42, 42, 38)
        elif is_primary:
            fill = KEY
            border = SPOT if (pressed or hovered) else INK
        else:
            fill = INK
            if name == 'trash':
                border = SPOT if (pressed or hovered) else (112, 110, 102)
            else:  # folder
                border = SPOT if (pressed or hovered) else KEY

        if name == 'trash':
            _key_plate(self.screen, hit.move(3, 3), SHADOW)
            _key_plate(self.screen, face, fill, border)
        else:
            self.screen.fill(SHADOW, hit.move(3, 3))
            self.screen.fill(fill, face)
            pg.draw.rect(self.screen, border, face, 2)

        # Tactile top highlight accent on hover for the primary transport switch
        if is_primary and hovered and not disabled:
            self.screen.fill(SPOT, (face.left + 2, face.top + 2, face.width - 4, 3))

        _center(self.screen, icon, face.center)

    def _title_line(self, path, state, dt):
        title, artist = getattr(self, 'track_metadata', {}).get(path, ('', ''))
        title = title or (Path(path).stem if path else 'ThunDecky')
        title = ' '.join(title[:1024].replace('\0', '').split()) or 'Untitled'
        if self._v_title_key != (path, title):
            self._v_title_key = (path, title)
            self.cur_title = title
            self.cur_title_surf = self._label(24, title, PAPER, max_h=32)
            self._v_marquee = 0.0

        count = len(self.playlist)
        index = self.current_index + 1 if count else 0
        hy = PANEL_RECT.top + 14

        # Print-production typography header: bold yellow index / muted total
        idx_surf = self._sd_label(16, f'{index:03}', KEY)
        slash_surf = self._sd_label(16, '/', SPOT)
        tot_surf = self._sd_label(16, f'{count:03}', MUTED)
        x = PANEL_RECT.left + 16
        self.screen.blit(idx_surf, idx_surf.get_rect(midleft=(x, hy)))
        x += idx_surf.get_width() + 5
        self.screen.blit(slash_surf, slash_surf.get_rect(midleft=(x, hy)))
        x += slash_surf.get_width() + 5
        self.screen.blit(tot_surf, tot_surf.get_rect(midleft=(x, hy)))
        x += tot_surf.get_width() + 12

        # Sharp status pill with distinct shape/color cues
        status_text = 'READY' if state == 'STOPPED' else state
        if state == 'PLAYING':
            st_surf = self._sd_label(14, status_text, INK)
            tag = pg.Rect(x, hy - 9, st_surf.get_width() + 14, 18)
            self.screen.fill(KEY, tag)
            self.screen.fill(SPOT, (tag.left, tag.top, 4, tag.height))
            self.screen.blit(st_surf, st_surf.get_rect(center=(tag.centerx + 2, tag.centery)))
        elif state == 'PAUSED':
            st_surf = self._sd_label(14, status_text, SPOT)
            tag = pg.Rect(x, hy - 9, st_surf.get_width() + 12, 18)
            self.screen.fill(INK, tag)
            pg.draw.rect(self.screen, SPOT, tag, 1)
            self.screen.blit(st_surf, st_surf.get_rect(center=tag.center))
        elif state == 'ERROR':
            st_surf = self._sd_label(14, status_text, INK)
            tag = pg.Rect(x, hy - 9, st_surf.get_width() + 12, 18)
            self.screen.fill(ERR_COL, tag)
            self.screen.blit(st_surf, st_surf.get_rect(center=tag.center))
        else:  # READY / LOADING
            fg = PAPER if state == 'LOADING' else MUTED
            st_surf = self._sd_label(14, status_text, fg)
            tag = pg.Rect(x, hy - 9, st_surf.get_width() + 12, 18)
            self.screen.fill(INK, tag)
            pg.draw.rect(self.screen, SPOT if state == 'LOADING' else DIM, tag, 1)
            self.screen.blit(st_surf, st_surf.get_rect(center=tag.center))

        # Fine artist / error caption right-aligned in the header band
        byline = self.audio_error if state == 'ERROR' else artist
        if byline:
            byline = ' '.join(byline[:128].replace('\0', '').split())
            avail = PANEL_RECT.right - 22 - (tag.right + 12)
            if byline and avail >= 32 and self._v_fine[14].size(byline)[0] <= avail:
                cap = self._fine_label(14, byline, ERR_COL if state == 'ERROR' else MUTED, max_h=18)
                self.screen.blit(cap, cap.get_rect(midright=(PANEL_RECT.right - 22, hy)))

        # Title line (minimum 34px vertical clearance, clean crisp white, zero shadow)
        line = pg.Rect(PANEL_RECT.left + 16, PANEL_RECT.top + 31, PANEL_RECT.width - 32, 34)
        overflow = max(0, self.cur_title_surf.get_width() - line.w)
        if overflow and state != 'PAUSED':
            self._v_marquee = (self._v_marquee + dt) % (2.2 + overflow / 30.0)
        self.title_scroll_x = round(min(overflow, max(0.0, self._v_marquee - 1.2) * 30.0))
        glyphs = self.cur_title_surf
        self.screen.blit(
            glyphs,
            (line.left, line.centery - glyphs.get_height() // 2),
            (self.title_scroll_x, 0, line.w, line.h),
        )
        # Soft dark edge fades only while actually overflowing on that edge
        if overflow:
            if self.title_scroll_x > 2:
                self.screen.blit(self._v_title_fade_l, (line.left, line.top))
            if self.title_scroll_x < overflow - 2:
                self.screen.blit(self._v_title_fade_r, (line.right - 14, line.top))

    def _draw_transport(self, path, state, elapsed, dt, colors):
        self.screen.blit(self._v_panel, PANEL_RECT.topleft)

        # Left edge live color stripe cleanly inset inside the yellow border
        if state == 'PLAYING':
            dom = _lift_color(colors[8], 88.0) if colors and len(colors) >= 9 else KEY
        elif state == 'PAUSED':
            dom = SPOT
        elif state == 'ERROR':
            dom = ERR_COL
        elif state == 'LOADING':
            dom = KEY
        else:
            dom = (58, 58, 52)
        self.screen.fill(dom, (PANEL_RECT.left + 5, PANEL_RECT.top + 5, 4, PANEL_RECT.height - 10))

        self._title_line(path, state, dt)
        action = 'pause' if state in ('PLAYING', 'LOADING') else 'play'
        self._button('play', self._v_icons[action], not path)

        # Fixed-width two-tone timecode (current PAPER / slash SPOT / total MUTED)
        duration = self.duration_cache.get(path) if path else None
        seeking = getattr(self, 'is_seeking', False)
        seconds = self.seek_preview_seconds if seeking else elapsed
        total_str = _timestamp(duration or None)
        cur_str = _timestamp(seconds)

        f_tc = self._v_sd[16]
        sample = '8' * max(len(cur_str), len(total_str)) + ' / ' + '8' * len(total_str)
        cur_s = self._sd_label(16, cur_str, PAPER)
        sl_s = self._sd_label(16, '/', SPOT)
        tot_s = self._sd_label(16, total_str, MUTED)
        actual_w = cur_s.get_width() + sl_s.get_width() + tot_s.get_width() + 10
        reserved_w = min(210, max(f_tc.size(sample)[0], actual_w))

        right_edge = PANEL_RECT.right - 16
        cy = self.play_button_rect.centery
        tot_r = tot_s.get_rect(midright=(right_edge, cy))
        sl_r = sl_s.get_rect(midright=(tot_r.left - 5, cy))
        cur_r = cur_s.get_rect(midright=(sl_r.left - 5, cy))
        self.screen.blit(cur_s, cur_r)
        self.screen.blit(sl_s, sl_r)
        self.screen.blit(tot_s, tot_r)

        # Seek bar width adapts cleanly to reserved timecode field
        self.seek_bar_rect.x = self.play_button_rect.right + 16
        self.seek_bar_rect.centery = cy
        self.seek_bar_rect.height = 24
        self.seek_bar_rect.width = max(40, right_edge - reserved_w - 14 - self.seek_bar_rect.x)
        bar = self.seek_bar_rect
        y = bar.centery

        # Engraved seek channel + precision scale ticks
        pg.draw.rect(self.screen, (32, 32, 30), (bar.x, y - 4, bar.width, 8))
        pg.draw.rect(self.screen, (68, 68, 62) if duration else (46, 46, 42),
                     (bar.x, y - 4, bar.width, 8), 1)
        for seg in range(1, 8):
            tx = bar.x + round(bar.width * seg / 8.0)
            self.screen.fill((66, 64, 58), (tx, y + 6, 1, 3))

        if duration:
            ratio = min(1.0, max(0.0, seconds / duration))
            length = round(bar.width * ratio)
            if length > 0:
                self.screen.fill(KEY, (bar.x + 1, y - 3, max(0, length - 1), 6))
            hovered = (not seeking and getattr(self, 'pressed_control', None) is None
                       and bar.collidepoint(getattr(self, 'mouse_pos', (-1, -1))))
            hw = 10 if seeking else (9 if hovered else 8)
            hh = 24 if seeking else (20 if hovered else 18)
            hx = bar.x + length - hw // 2
            hy = y - hh // 2
            self.screen.fill(INK, (hx - 1, hy - 1, hw + 2, hh + 2))
            self.screen.fill(SPOT, (hx, hy, hw, hh))
            # Industrial center reference slit on the playhead cap
            self.screen.fill(PAPER, (bar.x + length - 1, hy + 3, 2, hh - 6))

    def draw_player(self):
        now = time.monotonic()
        dt = min(0.05, max(0.0, getattr(self, 'frame_dt', now - self._v_tick)))
        self._v_tick = now
        path = self.playlist[self.current_index] if self.playlist else None
        state = self.playback_state if path else 'STOPPED'
        elapsed = self.get_playback_position() if path else 0.0

        colors = self.get_art_data(self.current_index)[1] if path else None

        if self.fullscreen:
            self.draw_fullscreen(path, state, elapsed, dt, colors)
        else:
            self.screen.blit(self._v_base, (0, 0))
            slide_dist = self._draw_reel()
            self._draw_levels(state, path, elapsed, dt, slide_dist, colors)
            self._draw_transport(path, state, elapsed, dt, colors)
            self.draw_right_panel()

        # Classic direct FolderUI.png (no square box) + unified lower utility buttons + window marks
        mouse = getattr(self, 'mouse_pos', (-1, -1))
        pressed = getattr(self, 'pressed_control', None)
        f_off = 1 if pressed == 'folder' else 0
        fx, fy = self.folder_button_rect.center
        _center(self.screen, self._v_folder_icon, (fx, fy + f_off))
        t_hi = bool(path) and (pressed == 'trash' or (pressed is None and self.trash_button_rect.collidepoint(mouse)))
        delete_color = SPOT if t_hi else (PAPER if path else MUTED)
        self._button('trash', self._sd_label(16, 'DEL', delete_color, max_w=34), not path)
        self._draw_repeat(dt)
        self._draw_window_marks()

        # Unified signal-yellow outer border matching the right panel seamlessly
        pg.draw.rect(self.screen, KEY, self.screen.get_rect(), 3)
        self._present()
