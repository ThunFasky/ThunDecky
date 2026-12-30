import os
import sys
import time
import datetime
import pygame
import io
import threading
import math
import numpy as np
import json
import hashlib
import random
import ctypes
import ctypes.wintypes
from tkinter import filedialog, messagebox, Tk

from PIL import Image, ImageOps

from thun_audio import AudioMixin, FineMusicChannel
from thun_interaction import InteractionMixin
from thun_fullscreen import FullscreenMixin
from thun_paths import ASSETS, DATA_DIR
from thun_visual import SPOT, VisualMixin
from thun_support import PresentationData, atomic_json

# --- 設定・定数 ---
APP_NAME = "ThunDecky"

SCREEN_SIZE = (600, 600)
BG_COLOR = (40, 40, 40)
SHADOW_COLOR = (20, 20, 20)  # 影の色
MAIN_COLOR = (247, 201, 4)
TEXT_COLOR = MAIN_COLOR
PANEL_FILL = (18, 18, 18)
PANEL_FILL_2 = (26, 26, 26)
SUB_LINE_COLOR = (95, 95, 95)
FAINT_ACCENT = (105, 84, 0)
STATE_FILE = DATA_DIR / "player_state.json"

THUMB_MAP_FILE = DATA_DIR / "thumb_map.json"
THUMB_DATA_DIR = DATA_DIR / "saved_thumbnails"
TRACK_VOLUME_MAP_FILE = DATA_DIR / "track_volume_map.json"

FONT_FILE_UI = "x14y20pxScoreDozer.ttf"
FONT_FILE_TITLE = "PixelMplus12-Bold.ttf"

ART_SIZE = 250
SIDE_ART_SIZE = 180
FRAME_GAP = 5
FRAME_WIDTH = 8
TRACK_VOL_X = 52
TRACK_VOL_TOP = 150
TRACK_VOL_BOTTOM = 355
MASTER_VOL_TOP = 405
MASTER_VOL_BOTTOM = 575
VOLUME_PERCENT_BASE = 100.0       # 100%基準の分母（実効ゲイン換算用）
VOLUME_MIN_PERCENT = 1
VOLUME_DEFAULT_PERCENT = 100      # 曲ごと音量の初期値（%）
VOLUME_MAX_PERCENT = 200          # 曲ごと音量の上限（%）
TRACK_VOLUME_STEP = 0.1          # 曲ごと音量の最小刻み（%）
MASTER_VOLUME_MIN = 0.0
MASTER_VOLUME_DEFAULT = 10.0      # 全体音量の初期値
MASTER_VOLUME_MAX = 25.0
MASTER_VOLUME_STEP = 0.25        # ←→キーでの増減刻み
MASTER_VOLUME_DRAG_STEP = 0.05   # ドラッグ時の最小刻み
VOLUME_SLIDER_CURVE = 2.0        # スライダー位置→値のカーブ（1=従来の直線。大きいほど下側=小音量域が細かくなる）
TRACK_VOLUME_WHEEL_STEP = 0.5    # 曲音量バー上でのホイール微調整の刻み（%）
MASTER_VOLUME_WHEEL_STEP = 0.05  # 全体音量バー上でのホイール微調整の刻み

# --- レイアウト（2カラム） ---
PANEL_X = 450                       # 右オレンジパネルの左端
LEFT_W = PANEL_X                    # 左ダーク領域の幅
ART_CENTER = (230, 255)            # 中央アートの中心
V_SPACING = 230                     # 縦カルーセルの曲間隔

# --- アプリ全体のオレンジ枠（ボーダーレス用） ---
BORDER_WIDTH = 3

ANIM_DURATION = 0.4
WHEEL_ANIM_DURATION = 0.22   # ホイール曲送りのアニメ時間（短め=キビキビ動く）
EASE_EXP = 4

# --- 操作感度 ---
ACTION_COOLDOWN = 0.25
SCROLL_INTERVAL = 0.25
HOLD_DELAY      = 0.5
AUDIO_LOAD_DELAY = 0.4

SHADOW_OFFSET = 4

# --- スワイプ操作（縦） ---
SWIPE_SPACING        = 230   # スワイプ追従感度（カルーセル間隔と同じ）
SWIPE_THRESHOLD      = 0.3   # 中央からこの割合を超えて離すと曲送り確定
CLICK_MOVE_TOLERANCE = 8     # この移動量未満ならクリック扱い（スワイプ無効）

# --- オーディオビジュアライザー（中央ジャケット左右） ---
VIS_NUM_BARS      = 24    # 片側のバー本数（上下に隙間なく積む）
VIS_MAX_LEN       = 58    # バーが外側へ伸びる最大長(px)
VIS_GAP_FROM_ART  = 16    # ジャケット枠外側からバー開始までの余白(px)
VIS_ANALYSIS_FPS  = 30    # スペクトル解析のフレームレート
VIS_SAMPLE_RATE   = 22050 # 解析用ダウンサンプルレート
VIS_FFT_WIN       = 2048  # FFT窓サイズ
VIS_ATTACK        = 0.55  # バーが伸びる時の追従係数（速い）
VIS_DECAY         = 0.18  # バーが縮む時の追従係数（遅い）


def resource_path(relative_path):
    relative = relative_path.replace("\\", "/")
    if relative.startswith("UI/"):
        return str(ASSETS / "ui" / relative[3:])
    return str(ASSETS / "fonts" / relative)


# --- ウィンドウ崩壊（黒帯）対策 ---------------------------------------------
WINDOW_LOG_FILE = DATA_DIR / "window_guard.log"


def log_window_event(msg):
    """ウィンドウ異常を検知/修復した時だけ追記する。再発時の原因特定用。"""
    try:
        with open(WINDOW_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except Exception:
        pass


def setup_windows_dpi():
    """set_mode より前に必ず呼ぶこと。

    プロセスを Per-Monitor-V2 DPI aware に固定する。
    宣言しないと EXE 化時（マニフェスト無し）は DPI 仮想化され、
      * OS がウィンドウを勝手に拡大する
      * GetClientRect が論理座標（=常に600x600）を返して監視が素通りする
    の二重苦で、600x600 の描画面との差分がそのまま黒帯になる。
    python.exe 直起動は元から PerMonitorV2 なので、EXE と挙動を揃える意味もある。
    """
    if sys.platform != "win32":
        return
    # SDL は video サブシステム初期化時にこの hint を読む。set_mode 後では効かない
    os.environ.setdefault("SDL_WINDOWS_DPI_AWARENESS", "permonitorv2")
    os.environ.setdefault("SDL_WINDOWS_DPI_SCALING", "0")

    user32 = ctypes.windll.user32
    # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4 (Win10 1703+)
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_ssize_t]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_bool
        if user32.SetProcessDpiAwarenessContext(-4):
            return
    except Exception:
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE = 2 (Win8.1+)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# --- 幾何学模様クラス（60°固定・塗りつぶし四角＆FUIドット群） ---
class SketchMusicPlayer(AudioMixin, InteractionMixin, FullscreenMixin, VisualMixin, PresentationData):
    def __init__(self):
        # Windowsのタスクバーで独自アイコン/グループとして扱わせる（exeアイコンの反映を確実に）
        if sys.platform == "win32":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
            except Exception:
                pass

        # DPI awareness は必ずウィンドウ生成前に確定させる（黒帯の根本対策）
        setup_windows_dpi()

        pygame.init()
        # 実行中のウィンドウ/タスクバーアイコン（set_mode より前に設定するのが推奨）
        try:
            icon_surf = pygame.image.load(resource_path(os.path.join("UI", "ThunDuckyAppIcon.png")))
            pygame.display.set_icon(icon_surf)
        except Exception as e:
            print(f"App icon load error: {e}")

        # タイトルバー（上部のバー）を消す → ボーダーレスウィンドウ
        self.screen = pygame.display.set_mode(SCREEN_SIZE, pygame.DOUBLEBUF | pygame.NOFRAME)
        self.fullscreen = False
        pygame.display.set_caption(APP_NAME)
        self.clock = pygame.time.Clock()
        self.running = True

        # --- ボーダーレス時のウィンドウ移動用（Windows） ---
        self.is_windows = sys.platform == "win32"
        self.hwnd = None
        if self.is_windows:
            try:
                self.hwnd = pygame.display.get_wm_info()["window"]
            except Exception:
                self.hwnd = None
        self.window_dragging = False
        self.win_drag_cursor_start = (0, 0)
        self.win_drag_win_start = (0, 0)
        # OS操作（Win+↑の最大化・スナップ等）でウィンドウが600x600以外にされると、
        # SDLの描画領域(600x600)の外に過去フレームの残骸や黒領域が表示されて崩壊する。
        # → 最大化/リサイズをスタイルから禁止＋定期監視でサイズを強制復元する
        self._next_window_repair = 0.0
        if self.hwnd:
            self._lock_window_style()

        THUMB_DATA_DIR.mkdir(parents=True, exist_ok=True)

        self.font_time = self.load_custom_font(resource_path(FONT_FILE_UI), 72, is_ui=True)
        self.font_date = self.load_custom_font(resource_path(FONT_FILE_UI), 22, is_ui=True)
        self.font_ui   = self.load_custom_font(resource_path(FONT_FILE_UI), 22, is_ui=True)
        self.font_small = self.load_custom_font(resource_path(FONT_FILE_UI), 16, is_ui=True)
        self.font_title = self.load_custom_font(resource_path(FONT_FILE_TITLE), 24, is_ui=False)
        self.font_vtitle = self.load_custom_font(resource_path(FONT_FILE_TITLE), 22, is_ui=False)

        self.playlist = []
        self.original_playlist = []
        self.current_index = 0
        self.is_playing = False
        self.is_paused = False
        self.volume = MASTER_VOLUME_DEFAULT / VOLUME_PERCENT_BASE
        self.loop_one = False

        self.art_cache = {}
        self.small_art_cache = {}
        self.duration_cache = {}
        # ジャケットの非同期デコード用（重い展開はワーカースレッド、サーフェス化のみメイン）
        self.art_pending = set()
        self.art_raw = {}
        self.art_lock = threading.Lock()
        self.art_generation = 0
        self._art_placeholder = None
        self.thumb_map = {}
        self.load_thumb_map()
        self.track_volume_map = {}
        self.load_track_volume_map()

        # --- ビジュアライザー用スペクトルデータ ---
        self.spectrum_cache = {}             # path -> (np.ndarray[frames, VIS_NUM_BARS], fps)
        self.spectrum_pending = set()        # 解析中のpath
        self.spectrum_lock = threading.Lock()
        self.vis_levels = np.zeros(VIS_NUM_BARS, dtype=float)  # 表示用に平滑化したバー高さ

        self.anim_timer = 0.0
        self.anim_duration = ANIM_DURATION
        self.visual_offset = 0.0
        self.move_direction = 0
        self.is_animating = False
        self.title_scroll_y = 0.0
        self.title_scroll_x = 0.0
        self.cur_title = "NO MUSIC"
        # スライドアニメは開始オフセット→目標オフセットを補間する
        self.anim_start_offset = 0.0
        self.anim_target_offset = 0.0
        self.play_after_animation = False

        # --- スワイプ操作の状態（縦） ---
        self.swiping = False
        self.swipe_start_pos = (0, 0)
        self.swipe_moved = False
        self.resume_after_scroll = False

        self.seeking = False
        self.seek_drag_ratio = 0.0
        self.last_seek_pos = 0
        self.track_volume_dragging = False

        self.mode = "PLAYER"
        self.crop_image_raw = None
        self.crop_scale = 1.0
        self.crop_offset = [0, 0]
        self.crop_dragging = False
        self.crop_drag_start = (0, 0)

        self.last_action_time = 0.0
        self.audio_lock = threading.Lock()
        self.audio_request_id = 0

        self.press_start_time = None
        self.next_scroll_time = 0.0
        self.audio_load_deadline = 0.0
        self.pending_audio_load = False

        self.trash_button_rect = pygame.Rect(0, 0, 0, 0)
        self.close_button_rect = pygame.Rect(0, 0, 0, 0)
        self.loop_button_rect = pygame.Rect(0, 0, 0, 0)
        self.vol_bar_rect = pygame.Rect(0, 0, 0, 0)
        self.next_box_rect = pygame.Rect(0, 0, 0, 0)
        self.prev_box_rect = pygame.Rect(0, 0, 0, 0)
        self.folder_button_rect = pygame.Rect(0, 0, 0, 0)
        self.play_button_rect = pygame.Rect(0, 0, 0, 0)
        self.seek_bar_rect = pygame.Rect(0, 0, 0, 0)
        self.vol_button_rect = pygame.Rect(0, 0, 0, 0)
        self.track_vol_bar_rect = pygame.Rect(0, 0, 0, 0)

        # 幾何学模様は左ダーク領域内だけで動かす
        self.bg_surface = pygame.Surface(SCREEN_SIZE, pygame.SRCALPHA)

        self.root = Tk()
        self.root.withdraw()

        pygame.mixer.init(frequency=44100)
        pygame.mixer.set_reserved(1)  # 音楽再生専用チャンネル（0番）を確保
        self.MUSIC_END = pygame.USEREVENT + 1
        self.music = FineMusicChannel(0)
        self.init_presentation_data()
        self.init_audio()
        self.init_interaction()
        self.folder_path = ""
        self._crop_target_path = None
        self._crop_preview_key = self._crop_preview = self._crop_mask = self._crop_help = None
        self.load_state()
        self.init_visual()
        self._compact_rects = {k: v.copy() for k, v in vars(self).items()
                               if k.endswith('_rect') and isinstance(v, pygame.Rect)}

    def _monitor_bounds(self):
        """Physical bounds of the monitor containing most of the player."""
        if self.hwnd:
            class MonitorInfo(ctypes.Structure):
                _fields_ = [('size', ctypes.wintypes.DWORD), ('monitor', ctypes.wintypes.RECT),
                            ('work', ctypes.wintypes.RECT), ('flags', ctypes.wintypes.DWORD)]

            user = ctypes.windll.user32
            user.MonitorFromWindow.restype = ctypes.wintypes.HANDLE
            handle = user.MonitorFromWindow(ctypes.wintypes.HWND(self.hwnd), 2)
            info = MonitorInfo()
            info.size = ctypes.sizeof(info)
            if handle and user.GetMonitorInfoW(ctypes.wintypes.HANDLE(handle), ctypes.byref(info)):
                r = info.monitor
                return pygame.Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)
        return pygame.Rect((0, 0), pygame.display.get_desktop_sizes()[0])

    def _set_player_window(self, bounds, fullscreen):
        display = pygame.display.set_mode(bounds.size, pygame.DOUBLEBUF | pygame.NOFRAME)
        self.hwnd = pygame.display.get_wm_info().get("window") if self.is_windows else None
        if self.hwnd:
            self._lock_window_style()
            self._move_window(*bounds.topleft)
        self.screen = display
        self.fullscreen = fullscreen
        if fullscreen:
            # Keep the physical output and the mouse transform paired on small desktops.
            scale = max(1., 1120 / bounds.w, 800 / bounds.h)
            if scale > 1:
                self.screen = pygame.Surface((round(bounds.w * scale), round(bounds.h * scale))).convert()
            self.layout_fullscreen()
        else:
            self._fs_base = None
            for name, rect in self._compact_rects.items():
                setattr(self, name, rect.copy())
        self._v_art.clear()
        self._next_window_repair = 0.

    def toggle_fullscreen(self):
        self._cancel_input()
        if self.is_animating:
            self.finish_animation()
        if not self.fullscreen:
            pos = self._get_window_pos() if self.hwnd else (0, 0)
            self._windowed_bounds = pygame.Rect(pos, SCREEN_SIZE)
            self._compact_rects['seek_bar_rect'] = self.seek_bar_rect.copy()
            try:
                self._set_player_window(self._monitor_bounds(), True)
                return
            except (pygame.error, MemoryError) as exc:
                log_window_event(f"fullscreen failed: {exc!r}")
        self._set_player_window(self._windowed_bounds, False)

    def _present(self):
        output = pygame.display.get_surface()
        if self.screen is not output:
            pygame.transform.smoothscale(self.screen, output.get_size(), output)
        pygame.display.flip()

    # --- ボーダーレスウィンドウの移動（Windows用） ---
    def _get_cursor_screen_pos(self):
        pt = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def _get_window_pos(self):
        rect = ctypes.wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        return rect.left, rect.top

    def _move_window(self, x, y):
        SWP_NOSIZE = 0x0001
        SWP_NOZORDER = 0x0004
        ctypes.windll.user32.SetWindowPos(
            self.hwnd, 0, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOZORDER)

    def _lock_window_style(self):
        # 最大化ボタン相当（Win+↑）とリサイズ枠をウィンドウスタイルから除去。
        # ボーダーレスでもSDLウィンドウはOSの最大化/スナップ操作を受け付けてしまうため。
        # SetWindowLongW だけではキャッシュされた枠情報が残るので SWP_FRAMECHANGED で確定させる。
        GWL_STYLE = -16
        WS_MAXIMIZEBOX = 0x00010000
        WS_THICKFRAME = 0x00040000
        try:
            user32 = ctypes.windll.user32
            style = user32.GetWindowLongW(self.hwnd, GWL_STYLE)
            new_style = style & ~(WS_MAXIMIZEBOX | WS_THICKFRAME)
            if new_style == style:
                return
            user32.SetWindowLongW(self.hwnd, GWL_STYLE, new_style)
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            SWP_NOZORDER = 0x0004
            SWP_FRAMECHANGED = 0x0020
            user32.SetWindowPos(self.hwnd, 0, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED)
        except Exception:
            pass

    def _win_rects(self):
        """(クライアント領域, 外形) を物理ピクセルで返す。取得失敗時は None。"""
        try:
            user32 = ctypes.windll.user32
            cr = ctypes.wintypes.RECT()
            wr = ctypes.wintypes.RECT()
            user32.GetClientRect(self.hwnd, ctypes.byref(cr))
            user32.GetWindowRect(self.hwnd, ctypes.byref(wr))
            return ((cr.right - cr.left, cr.bottom - cr.top),
                    (wr.right - wr.left, wr.bottom - wr.top))
        except Exception:
            return None

    def _enforce_window_size(self):
        """OS操作/DPI変更でウィンドウが 600x600 から外れたら強制復元する。

        黒帯の直接原因は「OSウィンドウ > SDLの描画Surface」のズレ。
        ウィンドウを戻すだけでなく、SDL側のサイズと Surface のサイズも必ず突き合わせる。
        """
        if self.fullscreen or not (self.is_windows and self.hwnd):
            return
        # Prevent the size guard from restoring an intentionally minimized window.
        if ctypes.windll.user32.IsIconic(self.hwnd):
            return
        # 修復が空振りし続けた場合に set_mode / ログ書き込みを連打しないためのスロットル
        now = time.time()
        if now < self._next_window_repair:
            return
        try:
            user32 = ctypes.windll.user32

            # 1) 最大化されていたら戻す
            if user32.IsZoomed(self.hwnd):
                user32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
                log_window_event("maximized -> restored")

            # 2) OSウィンドウのサイズを物理ピクセルで検証（DPI aware 前提）
            rects = self._win_rects()
            if rects is not None:
                client, outer = rects
                # NOFRAMEウィンドウは外形=クライアント領域なのでどちらも600x600のはず
                if client != SCREEN_SIZE or outer != SCREEN_SIZE:
                    SWP_NOMOVE = 0x0002
                    SWP_NOZORDER = 0x0004
                    SWP_FRAMECHANGED = 0x0020
                    user32.SetWindowPos(self.hwnd, 0, 0, 0,
                                        SCREEN_SIZE[0], SCREEN_SIZE[1],
                                        SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED)
                    log_window_event(
                        f"window resized by OS: client={client} outer={outer} "
                        f"dpi={self._window_dpi()} -> forced {SCREEN_SIZE}")
                    self._lock_window_style()
                    self._next_window_repair = now + 0.5

            # 3) SDL側のズレを修復（ここが黒帯の実体）
            #    ウィンドウを戻してもSDLの内部サイズ/Surfaceが古いままだと黒が残る
            win_size = pygame.display.get_window_size()
            surf = pygame.display.get_surface()
            surf_size = surf.get_size() if surf is not None else (0, 0)
            if win_size != SCREEN_SIZE or surf_size != SCREEN_SIZE:
                log_window_event(
                    f"SDL desync: window={win_size} surface={surf_size} -> set_mode")
                self.screen = pygame.display.set_mode(
                    SCREEN_SIZE, pygame.DOUBLEBUF | pygame.NOFRAME)
                try:
                    self.hwnd = pygame.display.get_wm_info()["window"]
                except Exception:
                    pass
                self._lock_window_style()
                self._next_window_repair = now + 0.5
        except Exception as e:
            log_window_event(f"enforce error: {e!r}")
            self._next_window_repair = now + 1.0

    def _window_dpi(self):
        try:
            return ctypes.windll.user32.GetDpiForWindow(self.hwnd)
        except Exception:
            return -1

    def begin_window_drag(self):
        if not (self.is_windows and self.hwnd):
            return
        try:
            self.window_dragging = True
            self.win_drag_cursor_start = self._get_cursor_screen_pos()
            self.win_drag_win_start = self._get_window_pos()
        except Exception:
            self.window_dragging = False

    def update_window_drag(self):
        if not self.window_dragging:
            return
        try:
            cx, cy = self._get_cursor_screen_pos()
            dx = cx - self.win_drag_cursor_start[0]
            dy = cy - self.win_drag_cursor_start[1]
            self._move_window(self.win_drag_win_start[0] + dx,
                              self.win_drag_win_start[1] + dy)
        except Exception:
            pass

    def set_volume_safe(self, vol):
        # 0.0〜1.0 にクランプするだけ。デッドゾーンは設けず端まで滑らかに下げる
        self.volume = self.normalize_master_volume(vol)
        self.apply_effective_volume()

    def set_master_volume_value(self, value):
        self.volume = self.master_volume_to_value(value) / VOLUME_PERCENT_BASE
        self.apply_effective_volume()

    def clamp_track_percent(self, percent):
        # 曲ごと音量を TRACK_VOLUME_STEP 刻み・範囲内に丸める。
        # 整数値は int のまま保存して track_volume_map.json の旧形式と揃える
        try:
            p = float(percent)
        except (TypeError, ValueError):
            p = VOLUME_DEFAULT_PERCENT
        p = round(round(p / TRACK_VOLUME_STEP) * TRACK_VOLUME_STEP, 1)
        p = max(VOLUME_MIN_PERCENT, min(p, VOLUME_MAX_PERCENT))
        return int(p) if p == int(p) else p

    def volume_to_percent(self, value):
        # 保存データ読み込み用。旧形式（0〜1の割合float）だけ%へ換算する
        try:
            raw = float(value)
        except (TypeError, ValueError):
            raw = VOLUME_DEFAULT_PERCENT
        if 0.0 < raw < 1.0:
            raw *= 100.0
        return self.clamp_track_percent(raw)

    def master_volume_to_value(self, value):
        try:
            raw = float(value)
        except (TypeError, ValueError):
            raw = MASTER_VOLUME_DEFAULT
        raw = max(MASTER_VOLUME_MIN, min(raw, MASTER_VOLUME_MAX))
        steps = round((raw - MASTER_VOLUME_MIN) / MASTER_VOLUME_DRAG_STEP)
        return round(MASTER_VOLUME_MIN + steps * MASTER_VOLUME_DRAG_STEP, 2)

    def normalize_master_volume(self, value):
        return self.master_volume_to_value(value) / VOLUME_PERCENT_BASE

    def get_master_volume_value(self):
        return self.master_volume_to_value(self.volume * VOLUME_PERCENT_BASE)

    # --- スライダー位置⇔値の変換（下側=小音量域ほど細かく動かせるカーブ） ---
    def slider_ratio_to_value(self, ratio, vmin, vmax):
        # ratio: 0=下端, 1=上端
        r = max(0.0, min(float(ratio), 1.0))
        return vmin + (vmax - vmin) * (r ** VOLUME_SLIDER_CURVE)

    def value_to_slider_ratio(self, value, vmin, vmax):
        if vmax <= vmin:
            return 0.0
        t = max(0.0, min((float(value) - vmin) / (vmax - vmin), 1.0))
        return t ** (1.0 / VOLUME_SLIDER_CURVE)

    def get_track_volume_percent(self, index=None):
        if not self.playlist:
            return VOLUME_DEFAULT_PERCENT
        if index is None:
            index = self.current_index
        path = self.playlist[index % len(self.playlist)]
        return self.clamp_track_percent(self.track_volume_map.get(path, VOLUME_DEFAULT_PERCENT))

    def get_track_volume(self, index=None):
        if not self.playlist:
            return 1.0
        return self.get_track_volume_percent(index) / VOLUME_PERCENT_BASE

    def get_visualizer_volume_scale(self):
        # ミュート時は完全無反応(0)とし、常用する小〜中音量域でも波形が潰れず
        # 音量変化が自然に伝わる知覚スケールへマップする。
        master_val = self.get_master_volume_value()
        if master_val <= MASTER_VOLUME_MIN:
            return 0.0
        m_pos = self.value_to_slider_ratio(master_val, MASTER_VOLUME_MIN, MASTER_VOLUME_MAX)
        t_pos = self.value_to_slider_ratio(
            self.get_track_volume_percent(), VOLUME_MIN_PERCENT, VOLUME_MAX_PERCENT)
        m_scale = 0.56 + 0.44 * (m_pos ** 0.75)
        t_scale = 0.65 + 0.35 * t_pos
        return max(0.0, min(m_scale * t_scale, 1.0))

    def set_current_track_volume(self, vol):
        if not self.playlist:
            return
        path = self.playlist[self.current_index % len(self.playlist)]
        self.track_volume_map[path] = self.clamp_track_percent(vol)
        self.apply_effective_volume()

    def apply_effective_volume(self):
        track_volume = self.get_track_volume() if self.playlist else 1.0
        self.music.set_volume(max(0.0, min(self.volume * track_volume, 1.0)))

    def can_perform_action(self):
        now = time.time()
        if now - self.last_action_time > ACTION_COOLDOWN:
            self.last_action_time = now
            return True
        return False

    def load_thumb_map(self):
        if os.path.exists(THUMB_MAP_FILE):
            try:
                with open(THUMB_MAP_FILE, 'r', encoding='utf-8') as f:
                    self.thumb_map = json.load(f)
            except:
                self.thumb_map = {}


    def save_thumb_map(self):
        try:
            atomic_json(THUMB_MAP_FILE, self.thumb_map, indent=2)
        except OSError as exc:
            print(f"Cannot save jacket map: {exc}")

    def load_track_volume_map(self):
        if os.path.exists(TRACK_VOLUME_MAP_FILE):
            try:
                with open(TRACK_VOLUME_MAP_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self.track_volume_map = {
                    path: self.volume_to_percent(vol)
                    for path, vol in data.items()
                }
            except:
                self.track_volume_map = {}


    def save_track_volume_map(self):
        try:
            atomic_json(TRACK_VOLUME_MAP_FILE, self.track_volume_map, indent=2)
        except OSError as exc:
            print(f"Cannot save track volumes: {exc}")

    def load_ui_image(self, relative_path, size):
        # UIフォルダのPNGを読み込み、指定サイズの正方形に縮小（失敗時はNone）
        try:
            img = pygame.image.load(resource_path(relative_path)).convert_alpha()
            return pygame.transform.smoothscale(img, (size, size))
        except Exception as e:
            print(f"UI image load error ({relative_path}): {e}")
            return None

    def load_custom_font(self, filename, size, is_ui=True):
        try:
            return pygame.font.Font(filename, size)
        except:
            if not is_ui:
                try: return pygame.font.SysFont("Meiryo UI", size, bold=True)
                except: return pygame.font.SysFont(None, size)
            return pygame.font.SysFont(None, size)


    def load_state(self):
        try:
            with open(STATE_FILE, encoding="utf-8") as file:
                state = json.load(file)
            self.loop_one = bool(state.get("loop_one", False))
            self.set_volume_safe(state.get("volume", MASTER_VOLUME_DEFAULT))
            folder = state.get("folder", "")
            if folder and os.path.isdir(folder):
                self.load_folder_path(folder)
                if self.playlist:
                    try:
                        current = int(state.get("index", 0)) % len(self.playlist)
                    except (TypeError, ValueError, OverflowError):
                        current = 0
                    self.load_song_data_only(current)
                self.apply_effective_volume()
        except FileNotFoundError:
            self.apply_effective_volume()
        except (OSError, TypeError, ValueError, AttributeError) as exc:
            print(f"Cannot read player state: {exc}")
            self.apply_effective_volume()


    def save_state(self):
        paths = self.original_playlist
        selected = self.playlist[self.current_index % len(self.playlist)] if self.playlist else None
        try:
            index = paths.index(selected)
        except ValueError:
            index = 0
        state = {"folder": self.folder_path, "index": index,
                 "volume": self.get_master_volume_value(), "loop_one": self.loop_one}
        try:
            atomic_json(STATE_FILE, state)
        except OSError as exc:
            print(f"Cannot save player state: {exc}")

    @staticmethod
    def extract_dominant_color(image):
        """ジャケット全体で最も多く使われている代表色を返す。"""
        try:
            sample = image.convert("RGBA")
            sample.thumbnail((64, 64), Image.LANCZOS)
            opaque_pixels = [
                (r, g, b) for r, g, b, a in sample.getdata()
                if a >= 64
            ]
            if not opaque_pixels:
                return MAIN_COLOR

            # 近い色をまとめてから、使用ピクセル数が最大の色を選ぶ。
            strip = Image.new("RGB", (len(opaque_pixels), 1))
            strip.putdata(opaque_pixels)
            quantized = strip.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
            palette = quantized.getpalette()
            ranked = []
            for count, palette_index in quantized.getcolors() or []:
                offset = palette_index * 3
                color = tuple(palette[offset:offset + 3])
                luma = 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]
                ranked.append((count, color, luma))
            if not ranked:
                return MAIN_COLOR

            # 真っ黒・真っ白に近い背景は、他に有効な色がある場合のみ候補から外す。
            visible = [entry for entry in ranked if 24.0 <= entry[2] <= 245.0]
            _, color, luma = max(visible or ranked, key=lambda entry: entry[0])

            # 暗いジャケットでもバーが背景へ埋もれないよう、色相を保って最低輝度を確保する。
            if luma < 64.0:
                blend = (64.0 - luma) / max(1.0, 255.0 - luma)
                color = tuple(int(round(c + (255 - c) * blend)) for c in color)
            return color
        except Exception:
            return MAIN_COLOR

    @staticmethod
    def balance_visualizer_spectrum(values):
        """周波数帯ごとの感度を整えつつ、ビートやメロディの抑揚がくっきり出る波形に整形する。"""
        out = np.log1p(np.maximum(values, 0.0) * 110.0).astype(np.float32, copy=False)
        if out.size == 0:
            return out

        global_peak = float(np.percentile(out, 99.0))
        if global_peak <= 1e-9:
            return np.zeros_like(out, dtype=np.float32)

        # 帯域別ピークと全体ピークをブレンドし、無音帯域の過剰増幅を抑制する。
        band_peaks = np.percentile(out, 96.0, axis=0)
        band_peaks = np.maximum(band_peaks, global_peak * 0.14)
        norm = np.clip((out / band_peaks) * 0.65 + (out / global_peak) * 0.35, 0.0, 1.0)

        # 高音圧の曲でも全帯域が壁にならず波打つよう、定常フロアを控えめに引いて抑揚を強調する。
        band_floor = np.minimum(np.percentile(norm, 15.0, axis=0) * 0.45, 0.32)
        stretched = np.clip((norm - band_floor) / np.maximum(0.30, 1.0 - band_floor), 0.0, 1.0)
        return np.power(stretched, 1.25).astype(np.float32, copy=False)

    def _get_placeholder_art(self):
        if self._art_placeholder is None:
            art = pygame.Surface((ART_SIZE, ART_SIZE))
            # Hard-edged diagonal bands on a 3px grid, continuous behind the type.
            grid = (ART_SIZE - 10) // 3
            x, y = np.indices((grid, grid))
            phase = (3*y + 2*x + 45) % 132
            band = np.clip((phase - 63) / 69, 0, 1)
            edge = np.minimum.reduce([x, y, grid-1-x, grid-1-y])
            strength = .88 * band * np.clip(1 - edge / 24, 0, 1)
            bayer = np.array([[0,8,2,10], [12,4,14,6], [3,11,1,9], [15,7,13,5]])
            threshold = (bayer[y % 4, x % 4] + .5) / 16
            level = np.floor(strength * 4 + threshold) / 5
            rgb = np.array(PANEL_FILL) + level[..., None] * (np.array(SPOT) - PANEL_FILL)
            grain = pygame.surfarray.make_surface(rgb.astype(np.uint8))
            art.blit(pygame.transform.scale(grain, (grid * 3, grid * 3)), (5, 5))
            pygame.draw.rect(art, MAIN_COLOR, art.get_rect(), 5)
            # Clip both strokes to one square so all four tips have right angles.
            cx = ART_SIZE // 2
            cross = art.subsurface((cx - 54, 48, 108, 108))
            for y in range(108):
                for x in (y, 107 - y):
                    left, right = max(0, x - 14), min(108, x + 15)
                    cross.fill(MAIN_COLOR, (left, y, right - left, 1))
            ni_font = getattr(self, "_no_image_font", None) or self.font_ui
            label = ni_font.render("No Image", True, MAIN_COLOR)
            bounds = label.get_bounding_rect()
            pos = (cx - bounds.width // 2, 191 - bounds.height // 2)
            outline = ni_font.render("No Image", True, PANEL_FILL)
            for dx, dy in ((-1,0), (1,0), (0,-1), (0,1)):
                art.blit(outline, (pos[0]+dx, pos[1]+dy), bounds)
            art.blit(label, pos, bounds)
            self._art_placeholder = art
        return self._art_placeholder


    def load_folder_path(self, folder_path):
        extensions = ('.mp3', '.mp4', '.flac', '.wav', '.ogg', '.m4a', '.wma', '.aac', '.gif')
        # Scan before mutation: inaccessible shares don't clear the current playlist.
        with os.scandir(folder_path) as entries:
            candidates = [os.path.abspath(entry.path).replace(chr(92), "/")
                          for entry in entries if entry.name.lower().endswith(extensions)
                          and entry.is_file()]
        self.reset_carousel()
        self.stop_audio_playback(unload=True)
        self.close_crop_mode()
        self.folder_path = os.path.abspath(folder_path).replace(chr(92), "/")
        self.original_playlist = candidates
        self.playlist = list(candidates)
        self.current_index = 0
        self.last_seek_pos = 0
        self.invalidate_art_caches()
        if self.playlist:
            self.load_song_data_only(0)


    def load_folder(self):
        folder = filedialog.askdirectory(parent=self.root)
        if not folder:
            return
        try:
            self.load_folder_path(folder)
        except OSError as exc:
            messagebox.showerror("フォルダーを開けません", str(exc), parent=self.root)
            return
        self.save_state()


    def delete_current_file(self):
        if not self.playlist:
            return
        original_index = self.current_index % len(self.playlist)
        target = self.playlist[original_index]
        if not messagebox.askyesno("曲を削除しますか？",
                f"「{os.path.basename(target)}」をディスクから削除します。元に戻せません。",
                parent=self.root, default=messagebox.NO, icon=messagebox.WARNING):
            return
        if not self.playlist or target not in self.playlist:
            return
        autoplay = self.play_intent
        resume_pos = self.get_playback_position()
        self.reset_carousel()
        self.stop_audio_playback(unload=True)
        try:
            os.remove(target)
        except OSError as exc:
            messagebox.showerror("削除できません", str(exc), parent=self.root)
            if autoplay:
                self.start_audio(original_index, start_pos=resume_pos)
            else:
                self.last_seek_pos = resume_pos
            return
        self.playlist.remove(target)
        if target in self.original_playlist:
            self.original_playlist.remove(target)
        self.track_volume_map.pop(target, None)
        self.save_track_volume_map()
        self.invalidate_art_caches(target)
        self.duration_cache.pop(target, None)
        self.current_index = original_index % len(self.playlist) if self.playlist else 0
        self.last_seek_pos = 0
        if self.playlist and autoplay:
            self.start_audio(self.current_index)
        self.save_state()

    def load_song_data_only(self, index):
        self.current_index = index
        self.last_seek_pos = 0


    def start_crop_mode(self):
        if not self.playlist:
            return
        target = self.playlist[self.current_index % len(self.playlist)]
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("Images", "*.jpg *.jpeg *.png")])
        if not path:
            return
        try:
            with Image.open(path) as original:
                image = ImageOps.exif_transpose(original).convert("RGB")
            width, height = image.size
            self.crop_image_raw = image
            self._crop_target_path = target
            self.crop_scale = ART_SIZE / min(width, height)
            self.crop_offset = [SCREEN_SIZE[0] / 2 - width * self.crop_scale / 2,
                                SCREEN_SIZE[1] / 2 - height * self.crop_scale / 2]
            self._crop_preview_key = self._crop_preview = None
            self.mode = "CROP"
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            messagebox.showerror("画像を開けません", str(exc), parent=self.root)

    def close_crop_mode(self):
        self.mode = "PLAYER"
        self.crop_dragging = False
        self._crop_target_path = None
        self.crop_image_raw = self._crop_preview = self._crop_preview_key = None


    def save_cropped_image(self):
        target = self._crop_target_path
        if not target or self.crop_image_raw is None:
            self.close_crop_mode()
            return
        cx, cy = SCREEN_SIZE[0] // 2, SCREEN_SIZE[1] // 2
        half = ART_SIZE // 2
        coords = ((cx-half-self.crop_offset[0])/self.crop_scale,
                  (cy-half-self.crop_offset[1])/self.crop_scale,
                  (cx+half-self.crop_offset[0])/self.crop_scale,
                  (cy+half-self.crop_offset[1])/self.crop_scale)
        try:
            # Sample the original directly into 500²; don't allocate a large off-canvas crop.
            crop = self.crop_image_raw.transform((500,500), Image.Transform.EXTENT, coords,
                                                  Image.Resampling.BICUBIC, fillcolor=(0,0,0))
            name = hashlib.md5(target.encode("utf-8")).hexdigest() + ".jpg"
            output = os.path.join(THUMB_DATA_DIR, name)
            import tempfile
            fd, temp = tempfile.mkstemp(dir=THUMB_DATA_DIR, suffix=".tmp")
            os.close(fd)
            try:
                crop.save(temp, format="JPEG", quality=90)
                os.replace(temp, output)
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
            self.thumb_map[target] = str((THUMB_DATA_DIR / name).relative_to(DATA_DIR))
            self.save_thumb_map()
            self.invalidate_art_caches(target)
        except (OSError, ValueError) as exc:
            messagebox.showerror("ジャケットを保存できません", str(exc), parent=self.root)
        self.close_crop_mode()


    def draw_crop_mode(self):
        if self.crop_image_raw is None:
            self.close_crop_mode()
            return
        width,height = SCREEN_SIZE
        scale = max(.00001, self.crop_scale)
        x,y = self.crop_offset
        key = (scale, round(x,2), round(y,2))
        if key != self._crop_preview_key:
            canvas = self.crop_image_raw.transform(SCREEN_SIZE, Image.Transform.EXTENT,
                (-x/scale, -y/scale, (width-x)/scale, (height-y)/scale),
                Image.Resampling.BILINEAR, fillcolor=BG_COLOR)
            self._crop_preview = pygame.image.frombytes(canvas.tobytes(), SCREEN_SIZE, "RGB").convert()
            self._crop_preview_key = key
        origin = self._crop_preview.get_rect(center=self.screen.get_rect().center).topleft
        self.screen.fill(PANEL_FILL)
        self.screen.blit(self._crop_preview, origin)
        box = pygame.Rect((width-ART_SIZE)//2,(height-ART_SIZE)//2,ART_SIZE,ART_SIZE)
        if self._crop_mask is None:
            self._crop_mask = pygame.Surface(SCREEN_SIZE, pygame.SRCALPHA)
            self._crop_mask.fill((0, 0, 0, 165))
            self._crop_mask.fill((0, 0, 0, 0), box)
            self._crop_help = self.font_small.render("DRAG / SCROLL  |  ENTER: SAVE   ESC: CANCEL", True, (243, 240, 230))
        self.screen.blit(self._crop_mask, origin)
        pygame.draw.rect(self.screen, MAIN_COLOR, box.move(origin), 2)
        help_r = self._crop_help.get_rect(midtop=(width // 2, 46)).move(origin)
        self.screen.fill(PANEL_FILL, help_r.inflate(20, 10))
        pygame.draw.rect(self.screen, MAIN_COLOR, help_r.inflate(20, 10), 1)
        self.screen.blit(self._crop_help, help_r)
        pygame.draw.rect(self.screen, MAIN_COLOR, (*origin, width, height), BORDER_WIDTH)
        self._present()

if __name__ == "__main__":
    SketchMusicPlayer().run()
