"""Elapsed-time transport controls. Only the main thread can commit a selection."""
import math
import time

import pygame

from thun_visual import PANEL_RECT, PANEL_X, SWIPE_SPACING


_LIMITS = {"master": (0., 25.), "track": (1., 200.)}
_WHEEL = {"master": .05, "track": .5}
_DOUBLE_CLICK_SEC = 0.40
_NUM_KEYMAP = {
    pygame.K_0: "0", pygame.K_1: "1", pygame.K_2: "2", pygame.K_3: "3", pygame.K_4: "4",
    pygame.K_5: "5", pygame.K_6: "6", pygame.K_7: "7", pygame.K_8: "8", pygame.K_9: "9",
    pygame.K_KP0: "0", pygame.K_KP1: "1", pygame.K_KP2: "2", pygame.K_KP3: "3", pygame.K_KP4: "4",
    pygame.K_KP5: "5", pygame.K_KP6: "6", pygame.K_KP7: "7", pygame.K_KP8: "8", pygame.K_KP9: "9",
    pygame.K_PERIOD: ".", pygame.K_KP_PERIOD: ".",
}
_FULLWIDTH_MAP = str.maketrans("０１２３４５６７８９．", "0123456789.")
_BUTTONS = ("close", "minimize", "fullscreen", "folder", "play", "loop", "trash")
_WINDOW_EVENTS = (pygame.WINDOWSIZECHANGED, pygame.WINDOWRESIZED,
                  pygame.WINDOWMAXIMIZED, pygame.WINDOWRESTORED, pygame.WINDOWDISPLAYCHANGED,
                  pygame.VIDEORESIZE)
_WINDOW_LEAVE = getattr(pygame, "WINDOWLEAVE", -1)


class InteractionMixin:
    def init_interaction(self):
        self.frame_dt = 0.
        self._frame_start = time.monotonic()
        self._volume_due = {}
        self._wheel_remainder = {"master": 0., "track": 0., "songs": 0.}
        self._held = set()
        self._repeat_in = .5
        self.pressed_control = self.dragging_knob = None
        self._adjust_path = None
        self._knob_last_deg = None
        self._knob_deadzone_clamp = None
        self.editing_knob = None
        self._edit_text = ""
        self._edit_replace_all = False
        self._edit_path = None
        self._edit_cursor_t = 0.
        self._last_readout_click = (None, 0.)
        self.mouse_pos = (-1, -1)
        self.seeking = self.swiping = False
        self.seek_preview_seconds = self.seek_drag_ratio = 0.
        self._reset_motion()

    @property
    def is_seeking(self):
        return self.seeking

    def _path(self):
        return self.playlist[self.current_index] if self.playlist else None

    def _reset_motion(self):
        self.visual_offset = self.anim_target_offset = self.offset_velocity = 0.
        self.is_animating = False
        self.move_direction = 0
        self.anim_timer = 0.
        self._anim_stiffness = 42.

    def begin_auto_advance_anim(self, step=1):
        """Animate from the just-finished cover into the newly started track."""
        if not step or len(self.playlist) <= 1:
            return
        self.visual_offset = -float(step)
        self.anim_target_offset = 0.
        self.offset_velocity = 0.
        self.move_direction = 0
        self.is_animating = True
        self.anim_timer = 0.
        self._anim_stiffness = 26.

    def reset_carousel(self):
        """Call before changing the playlist; never commit an old destination."""
        self._cancel_input()
        self.finish_track_adjustment()
        self._reset_motion()

    def request_track_change(self, step):
        if self.playlist and step and not (self.swiping or self.seeking):
            target = self.anim_target_offset + int(step)
            self._begin_offset_anim(target, target)

    def trigger_animation(self, direction):
        self.request_track_change(1 if direction == "next" else -1)

    def _begin_offset_anim(self, target_offset, change_track_step=0,
                           play_after=None, duration=None):
        # Preserve the velocity, not a snapshot of play_intent: Space can
        # still pause or resume playback at any point during a slide.
        self.anim_target_offset = float(target_offset)
        self.move_direction = int(change_track_step)
        self.is_animating = True
        self.anim_timer = 0.
        self._anim_stiffness = 42.

    def _spring(self, dt):
        # Exact critically damped solution at any Hz. Manual slides (~200 ms,
        # w=42) stay snappy while natural end auto-advance uses a softer w=26.
        w = getattr(self, "_anim_stiffness", 42.)
        x = self.visual_offset - self.anim_target_offset
        v = self.offset_velocity
        b = v + w * x
        decay = math.exp(-w * dt)
        self.visual_offset = self.anim_target_offset + (x + b * dt) * decay
        self.offset_velocity = (v - w * b * dt) * decay
        self.anim_timer += dt
        if (abs(self.visual_offset - self.anim_target_offset) < .002
                and abs(self.offset_velocity) < .1 and self.anim_timer >= .10):
            self.visual_offset = self.anim_target_offset
            self.offset_velocity = 0.
            if not self._held:
                self.finish_animation()

    def finish_animation(self):
        step = self.move_direction
        self._reset_motion()
        if self.playlist:
            index = (self.current_index + step) % len(self.playlist)
            if index != self.current_index:
                self.finish_track_adjustment()
                self.select_audio_track(index, autoplay=self.play_intent)

    def _drag_swipe(self, pos):
        dx = pos[0] - self.swipe_start_pos[0]
        dy = pos[1] - self.swipe_start_pos[1]
        if not self.swipe_moved and max(abs(dx), abs(dy)) <= 8:
            return
        self.swipe_moved = True
        now = time.monotonic()
        value = self._swipe_origin + dy / (-self._fs_pitch if self.fullscreen else SWIPE_SPACING)
        if value != self.visual_offset:
            elapsed = max(1 / 240, now - self._swipe_time)
            speed = (value - self.visual_offset) / elapsed
            self.offset_velocity = max(-9., min(9., speed))
            self._swipe_time = now
            self.visual_offset = value

    def _release_swipe(self, pos):
        self._drag_swipe(pos)
        self.swiping = False
        if self.swipe_moved:
            offset = self.visual_offset
            steps = 0 if abs(offset) < .30 else max(1, int(abs(offset) + .5))
            if offset < 0:
                steps = -steps
            # A stationary pointer has no release momentum.
            self.offset_velocity *= math.exp(-35 * (time.monotonic() - self._swipe_time))
            self._begin_offset_anim(steps, steps)
        elif self.fullscreen and isinstance(self._tap, int):
            if self._tap == self.fullscreen_row_at(pos):
                if self._tap == 0 and not self.is_animating:
                    self.toggle_play()
                else:
                    self._begin_offset_anim(self._tap, self._tap)
        elif self.is_animating:
            return
        elif self._tap == "edit" and self.current_art_rect.collidepoint(pos):
            self._held.clear()
            self.start_crop_mode()
        elif self._tap in ("next", "prev"):
            self.trigger_animation(self._tap)

    def _save_adjustment(self, knob):
        if self._volume_due.pop(knob, None) is not None:
            if knob == "track":
                self.save_track_volume_map()
            else:
                self.save_state()

    def finish_track_adjustment(self):
        if self.dragging_knob == "track":
            self.pressed_control = self.dragging_knob = None
            self._knob_last_deg = None
            self._knob_deadzone_clamp = None
        if self.editing_knob == "track":
            self._cancel_knob_edit()
        self._save_adjustment("track")
        self._adjust_path = None
        self._wheel_remainder["track"] = 0.

    def _begin_knob_edit(self, knob):
        if knob == "track" and not self.playlist:
            return
        self._held.clear()
        self.editing_knob = knob
        self._last_readout_click = (None, 0.)
        val = self._knob_value(knob)
        self._edit_text = f"{val:.2f}" if knob == "master" else f"{val:.1f}"
        self._edit_replace_all = True
        self._edit_path = self._path() if knob == "track" else None
        self._edit_cursor_t = time.monotonic()

    def _cancel_knob_edit(self):
        self.editing_knob = None
        self._edit_text = ""
        self._edit_replace_all = False
        self._edit_path = None

    def _commit_knob_edit(self):
        knob = self.editing_knob
        if not knob:
            return
        text = self._edit_text.strip()
        edit_path = self._edit_path
        self._cancel_knob_edit()
        if not text or text == ".":
            return
        try:
            parsed = float(text)
        except ValueError:
            return
        if not math.isfinite(parsed):
            return
        lo, hi = _LIMITS[knob]
        clamped = max(lo, min(hi, parsed))
        if knob == "track":
            if not edit_path or edit_path != self._path():
                return
            self.track_volume_map[edit_path] = self.clamp_track_percent(clamped)
            self.apply_effective_volume()
            self.save_track_volume_map()
        else:
            self.set_master_volume_value(clamped)
            self.save_state()

    def _edit_key_down(self, event):
        key = event.key
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._commit_knob_edit()
            return
        if key == pygame.K_ESCAPE:
            self._cancel_knob_edit()
            return
        if key in (pygame.K_BACKSPACE, pygame.K_DELETE):
            if self._edit_replace_all:
                self._edit_text = ""
                self._edit_replace_all = False
            else:
                self._edit_text = self._edit_text[:-1]
            self._edit_cursor_t = time.monotonic()
            return
        ch = _NUM_KEYMAP.get(key)
        if ch is None:
            uni = getattr(event, "unicode", "") or ""
            uni = uni.translate(_FULLWIDTH_MAP)
            if len(uni) == 1 and uni in "0123456789.":
                ch = uni
        if ch is None:
            return
        if self._edit_replace_all:
            self._edit_text = "0." if ch == "." else ch
            self._edit_replace_all = False
        else:
            if ch == "." and "." in self._edit_text:
                return
            if len(self._edit_text) >= 6:
                return
            self._edit_text = ("0." if ch == "." and not self._edit_text else self._edit_text + ch)
        self._edit_cursor_t = time.monotonic()

    def _knob_value(self, knob):
        if knob == "track":
            return self.get_track_volume_percent()
        return self.get_master_volume_value()

    def _change_volume(self, knob, value):
        if knob == "track":
            if not self._adjust_path or self._adjust_path != self._path():
                self.finish_track_adjustment()
                return
            self.track_volume_map[self._adjust_path] = self.clamp_track_percent(value)
            self.apply_effective_volume()
        else:
            self.set_master_volume_value(value)
        self._volume_due[knob] = .30

    def _knob_center(self, knob):
        return getattr(self, knob + "_knob_rect").center

    def _start_knob_drag(self, knob, pos):
        self.dragging_knob = self.pressed_control = knob
        self._knob_ratio = self.value_to_slider_ratio(self._knob_value(knob), *_LIMITS[knob])
        self._knob_last_deg = None
        self._knob_deadzone_clamp = None
        if knob == "track":
            self._adjust_path = self._path()
        cx, cy = self._knob_center(knob)
        dx, dy = pos[0] - cx, pos[1] - cy
        if math.hypot(dx, dy) < 7.0:
            return
        deg = math.degrees(math.atan2(dy, dx)) % 360.0
        rel = (deg - 135.0) % 360.0
        self._knob_last_deg = deg
        if rel <= 270.0:
            self._knob_ratio = rel / 270.0
        else:
            # Bottom dead-zone (45..135 deg): snap to nearest endpoint (min on left, max on right).
            self._knob_ratio = 0.0 if rel >= 315.0 else 1.0
            self._knob_deadzone_clamp = self._knob_ratio
        self._change_volume(knob, self.slider_ratio_to_value(self._knob_ratio, *_LIMITS[knob]))

    def _drag_knob(self, pos):
        knob = self.dragging_knob
        if not knob:
            return
        cx, cy = self._knob_center(knob)
        dx, dy = pos[0] - cx, pos[1] - cy
        if math.hypot(dx, dy) < 5.0:
            return
        deg = math.degrees(math.atan2(dy, dx)) % 360.0
        rel = (deg - 135.0) % 360.0
        prev_deg = self._knob_last_deg
        step = 0.0 if prev_deg is None else (((deg - prev_deg + 180.0) % 360.0) - 180.0)
        self._knob_last_deg = deg

        if pygame.key.get_mods() & pygame.KMOD_SHIFT:
            self._knob_deadzone_clamp = None
            self._knob_ratio = min(1.0, max(0.0, self._knob_ratio + (step / 270.0) * 0.2))
        elif rel > 270.0:
            if self._knob_deadzone_clamp is None:
                self._knob_deadzone_clamp = 1.0 if self._knob_ratio >= 0.5 else 0.0
            self._knob_ratio = self._knob_deadzone_clamp
        else:
            target = rel / 270.0
            if self._knob_deadzone_clamp is not None:
                # Release hardware-style end-stop only once the pointer returns to that side.
                if (self._knob_deadzone_clamp >= 0.5 and target >= 0.5) or (
                        self._knob_deadzone_clamp < 0.5 and target <= 0.5):
                    self._knob_deadzone_clamp = None
                    self._knob_ratio = target
                else:
                    self._knob_ratio = self._knob_deadzone_clamp
            elif self._knob_ratio > 0.75 and target < 0.25 and step > 0.0:
                self._knob_deadzone_clamp = 1.0
                self._knob_ratio = 1.0
            elif self._knob_ratio < 0.25 and target > 0.75 and step < 0.0:
                self._knob_deadzone_clamp = 0.0
                self._knob_ratio = 0.0
            else:
                self._knob_ratio = target

        self._change_volume(knob, self.slider_ratio_to_value(self._knob_ratio, *_LIMITS[knob]))

    def _wheel(self, event):
        if self.pressed_control or self.editing_knob:
            return
        # pygame 2 also emits button 4/5 for the SAME gesture. Only consume
        # MOUSEWHEEL and prefer its high resolution value over its integer.
        amount = getattr(event, "precise_y", event.y)
        if not amount or not math.isfinite(amount):
            return
        pos = getattr(event, "pos", None) or self._pointer(pygame.mouse.get_pos())
        target = self.knob_at(pos) or "songs"
        if target == "track":
            if not self.playlist:
                return
            self._adjust_path = self._path()
        total = round(self._wheel_remainder[target] + amount, 7)
        ticks = math.trunc(total)
        self._wheel_remainder[target] = total - ticks
        if ticks:
            if target == "songs":
                self.request_track_change(-ticks if self.fullscreen else ticks)
            else:
                self._change_volume(target, self._knob_value(target) + ticks * _WHEEL[target])

    def _preview_seek(self, x):
        rect = self._seek_bounds
        self.seek_drag_ratio = max(0., min(1., (x - rect.left) / max(1, rect.width)))
        self.seek_preview_seconds = self.seek_drag_ratio * self._seek_duration

    def _press(self, pos):
        if self.pressed_control:
            return
        readout = self.readout_at(pos) if hasattr(self, "readout_at") else None
        if self.editing_knob:
            if readout == self.editing_knob:
                self._edit_replace_all = False
                self._edit_cursor_t = time.monotonic()
                return
            self._commit_knob_edit()
            return
        if readout:
            if readout == "track" and not self.playlist:
                return
            now = time.monotonic()
            prev_target, prev_time = self._last_readout_click
            if prev_target == readout and (now - prev_time) <= _DOUBLE_CLICK_SEC:
                self._begin_knob_edit(readout)
            else:
                self._last_readout_click = (readout, now)
            return
        self._last_readout_click = (None, 0.)
        for name in _BUTTONS:
            if getattr(self, name + "_button_rect").collidepoint(pos):
                self.pressed_control = name
                self._button_path = self._path()
                return
        knob = self.knob_at(pos)
        if knob:
            if knob == "track" and not self.playlist:
                return
            self._start_knob_drag(knob, pos)
            return
        if self.seek_bar_rect.collidepoint(pos):
            if self.playlist and not self.is_animating:
                self._seek_path = self._path()
                self._seek_duration = self.get_duration(self._seek_path)
                if self._seek_duration and self._seek_duration > 0:
                    self.seeking = True
                    self.pressed_control = "seek"
                    self._seek_bounds = self.seek_bar_rect.copy()
                    self._preview_seek(pos[0])
            return
        if not self.fullscreen and PANEL_RECT.collidepoint(pos):
            return

        tap = None
        if self.playlist:
            if self.current_art_rect.collidepoint(pos):
                tap = "edit"
            elif self.fullscreen:
                tap = self.fullscreen_row_at(pos)
            elif self.next_box_rect.collidepoint(pos):
                tap = "next"
            elif self.prev_box_rect.collidepoint(pos):
                tap = "prev"
        if self.fullscreen and tap is None:
            return
        if not self.fullscreen and pos[0] >= PANEL_X:
            if pos[1] < 224:
                self.pressed_control = "window"
                self.begin_window_drag()
        elif not self.fullscreen and pos[1] < 90 and not tap:
            self.pressed_control = "window"
            self.begin_window_drag()
        elif self.playlist:
            self.pressed_control = "swipe"
            self._tap = tap
            self.swiping = True
            self.swipe_moved = False
            self.swipe_start_pos = pos
            self._swipe_origin = self.visual_offset
            self._swipe_time = time.monotonic()

    def _release(self, pos):
        control = self.pressed_control
        self.pressed_control = None
        self.window_dragging = False
        if self.dragging_knob:
            self._drag_knob(pos)
            self.dragging_knob = None
            self._knob_last_deg = None
            self._knob_deadzone_clamp = None
            self._save_adjustment(control)
        elif self.seeking:
            self.seeking = False
            if self._seek_path == self._path():
                self._preview_seek(pos[0])
                self.seek_audio(self.seek_preview_seconds)
        elif self.swiping:
            self._release_swipe(pos)
        elif control in _BUTTONS and getattr(self, control + "_button_rect").collidepoint(pos):
            if control == "close":
                self.running = False
            elif control == "minimize":
                pygame.display.iconify()
            elif control == "fullscreen":
                self.toggle_fullscreen()
            elif control == "play":
                self.toggle_play()
            elif control == "loop":
                self.loop_one = not self.loop_one
                self.save_state()
            elif control == "folder":
                self._held.clear()
                self.load_folder()
            elif (control == "trash" and self.playlist and not self.is_animating
                  and self._button_path == self._path()):
                self._held.clear()
                self.delete_current_file()

    def _cancel_input(self):
        self._held.clear()
        self.window_dragging = self.crop_dragging = self.seeking = False
        if self.swiping:
            self.swiping = False
            self.offset_velocity = 0.
            self._begin_offset_anim(self.anim_target_offset, self.move_direction)
        if self.dragging_knob:
            self._save_adjustment(self.dragging_knob)
        if self.editing_knob:
            self._cancel_knob_edit()
        self.pressed_control = self.dragging_knob = None
        self._knob_last_deg = None
        self._knob_deadzone_clamp = None
        self._last_readout_click = (None, 0.)
        self.mouse_pos = (-1, -1)
        for key in self._wheel_remainder:
            self._wheel_remainder[key] = 0.

    def _crop_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RETURN:
                self.save_cropped_image()
            elif event.key == pygame.K_ESCAPE:
                self.close_crop_mode()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.crop_dragging = True
            self.crop_drag_start = event.pos
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.crop_dragging = False
        elif event.type == pygame.MOUSEMOTION and self.crop_dragging:
            for axis in (0, 1):
                self.crop_offset[axis] += event.pos[axis] - self.crop_drag_start[axis]
            self.crop_drag_start = event.pos
        elif event.type == pygame.MOUSEWHEEL:
            amount = min(12, max(-12, getattr(event, "precise_y", event.y)))
            # Zoom around the centre of the cutout, not the image origin.
            prev = self.crop_scale
            base = 250. / min(self.crop_image_raw.size)
            self.crop_scale = max(.1 * base, min(16 * base, prev * 1.1 ** amount))
            for axis in (0, 1):
                center = 300  # Crop preview always uses the compact 600px canvas.
                self.crop_offset[axis] = center + (self.crop_offset[axis] - center) * self.crop_scale / prev

    def _key_down(self, key):
        if key == pygame.K_SPACE:
            self.toggle_play()
        elif key in (pygame.K_UP, pygame.K_DOWN):
            if key not in self._held and self.playlist and not (self.swiping or self.seeking):
                self._held.add(key)
                self._repeat_in = .5
                self.request_track_change(self._arrow_step(key))
        elif key in (pygame.K_LEFT, pygame.K_RIGHT) and self.dragging_knob != "master":
            delta = .25 if key == pygame.K_RIGHT else -.25
            self._change_volume("master", self.get_master_volume_value() + delta)

    def _arrow_step(self, key):
        # The compact reel puts the next cover above. The list reads top to bottom.
        return 1 if (key == pygame.K_DOWN) == self.fullscreen else -1

    def _pointer(self, pos):
        if self.fullscreen and self.screen is not pygame.display.get_surface():
            w, h = pygame.display.get_window_size()
            return (pos[0] * self.screen.get_width() // max(1, w),
                    pos[1] * self.screen.get_height() // max(1, h))
        return pos

    def handle_event(self, event):
        if self.fullscreen and hasattr(event, "pos"):
            event.pos = self._pointer(event.pos)
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type in _WINDOW_EVENTS:
            if self.fullscreen and event.type in (pygame.WINDOWDISPLAYCHANGED, pygame.WINDOWRESTORED):
                bounds = self._monitor_bounds()
                if (bounds.size != pygame.display.get_window_size()
                        or (self.hwnd and bounds.topleft != self._get_window_pos())):
                    self._cancel_input()
                    self._set_player_window(bounds, True)
            else:
                self._enforce_window_size()
        elif event.type == pygame.WINDOWFOCUSLOST:
            self._cancel_input()
        elif event.type == _WINDOW_LEAVE:
            self.mouse_pos = (-1, -1)
        elif event.type == pygame.KEYUP:
            self._held.discard(event.key)
        elif self.mode == "CROP":
            self._crop_event(event)
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_F11 or (event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
                                             and getattr(event, "mod", 0) & pygame.KMOD_ALT):
                if not getattr(event, "repeat", False):
                    self.toggle_fullscreen()
            elif self.editing_knob:
                self._edit_key_down(event)
            elif event.key == pygame.K_ESCAPE and self.fullscreen:
                self.toggle_fullscreen()
            else:
                self._key_down(event.key)
        elif event.type == pygame.MOUSEWHEEL:
            self._wheel(event)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.mouse_pos = event.pos
            self._press(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.mouse_pos = event.pos
            self._release(event.pos)
        elif event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            if self.dragging_knob:
                self._drag_knob(event.pos)
            elif self.window_dragging:
                self.update_window_drag()
            elif self.seeking:
                self._preview_seek(event.pos[0])
            elif self.swiping:
                self._drag_swipe(event.pos)
        # Defer MUSIC_END to poll_audio(), AFTER all input for this frame.
        # A seek/selection in the same event batch must take precedence.

    def update(self, dt=None):
        now = time.monotonic()
        if dt is None:
            dt = min(.05, now - self._frame_start)
        self._frame_start = now
        self.frame_dt = dt = max(0., dt)
        for knob in tuple(self._volume_due):
            if knob != self.dragging_knob:
                self._volume_due[knob] -= dt
                if self._volume_due[knob] <= 1e-9:
                    self._save_adjustment(knob)
        if len(self._held) == 1 and not (self.swiping or self.seeking):
            self._repeat_in -= dt
            if self._repeat_in <= 1e-9:
                ticks = 1 + int((1e-9 - self._repeat_in) / .25)
                self.request_track_change(ticks * self._arrow_step(next(iter(self._held))))
                self._repeat_in += .25 * ticks
        if self.is_animating and not self.swiping:
            self._spring(dt)
        self.poll_audio()
        self.poll_art()
        if self.playlist and self.mode == "PLAYER":
            self.schedule_art()

    def run(self):
        self._frame_start = time.monotonic()
        next_redraw = 0.
        try:
            while self.running:
                self._enforce_window_size()
                events = pygame.event.get()
                for event in events:
                    self.handle_event(event)
                    if not self.running:
                        break
                if not self.running:
                    break
                self.update()
                if self.mode == "CROP":
                    self.draw_crop_mode()
                    next_redraw = 0.
                elif events or self._frame_start >= next_redraw:
                    self.draw_player()
                    # Poll input at 60 Hz, but do not copy an idle WQHD frame 60 times/s.
                    next_redraw = self._frame_start + 1 if self._fullscreen_idle() else 0.
                self.clock.tick(60)
        finally:
            try:
                self.save_state()
                self.save_thumb_map()
                self.save_track_volume_map()
            finally:
                try:
                    self.shutdown_audio()
                finally:
                    self.shutdown_presentation_data()
                    pygame.quit()

    def _fullscreen_idle(self):
        if not self.fullscreen or self.play_intent or self.is_animating or self.swiping:
            return False
        if self._art_pending or self._meta_requested or self.editing_knob or self.pressed_control:
            return False
        if self._v_loop != float(self.loop_one) or any(self._v_peak) or any(self._v_meter):
            return False
        return self.is_paused or self._fs_glyphs.get_width() <= self._fs_title.w - self._unit(40)
