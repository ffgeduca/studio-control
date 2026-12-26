# SPDX-License-Identifier: GPL-3.0-or-later
"""Ventana auxiliar «Studio Control — Guion» con modos Escaleta y Prompter."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import obs_ws_client as obsws

VALID_MODES = ("notes", "prompter")

NOTES_FONT_MIN = 12
NOTES_FONT_MAX = 32
NOTES_FONT_DEFAULT = 16

PROMPTER_FONT_MIN = 14
PROMPTER_FONT_MAX = 40
PROMPTER_FONT_DEFAULT = 24

MIN_SPEED_PX_S = 10
MAX_SPEED_PX_S = 140
SPEED_STEP_PX_S = 5
DEFAULT_SPEED_PX_S = 35

MIN_BG_OPACITY = 0.55
MAX_BG_OPACITY = 1.0
OPACITY_STEP = 0.05
DEFAULT_BG_OPACITY = 0.82

SCROLL_FPS_MS = 33  # ~30 fps
SAVE_DEBOUNCE_MS = 1000
TAG_DEBOUNCE_MS = 120

HEADING_RE = re.compile(r"^\s*(#{1,2})(?!#)\s*\S")


def prompter_config_path() -> Path:
    """Devuelve la ruta XDG esperada para prompter.json."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base / "studio-control" / "prompter.json"


def _clamp_int(value: Any, min_val: int, max_val: int, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(min_val, min(max_val, parsed))


def clamp_notes_font(value: Any) -> int:
    """Acota el tamaño de fuente de Escaleta en [12, 32] pt."""
    return _clamp_int(value, NOTES_FONT_MIN, NOTES_FONT_MAX, NOTES_FONT_DEFAULT)


def clamp_prompter_font(value: Any) -> int:
    """Acota el tamaño de fuente de Prompter en [14, 40] pt."""
    return _clamp_int(value, PROMPTER_FONT_MIN, PROMPTER_FONT_MAX, PROMPTER_FONT_DEFAULT)


def clamp_speed(value: Any) -> int:
    """Acota la velocidad de scroll en [10, 140] px/s."""
    return _clamp_int(value, MIN_SPEED_PX_S, MAX_SPEED_PX_S, DEFAULT_SPEED_PX_S)


def clamp_opacity(value: Any) -> float:
    """Acota la opacidad de fondo en [0.55, 1.0] con dos decimales."""
    if isinstance(value, bool):
        return DEFAULT_BG_OPACITY
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return DEFAULT_BG_OPACITY
    if parsed != parsed:  # NaN
        return DEFAULT_BG_OPACITY
    clamped = max(MIN_BG_OPACITY, min(MAX_BG_OPACITY, parsed))
    return round(clamped, 2)


def heading_level(line: str) -> int:
    """Devuelve 1 para '#', 2 para '##' o 0 si no es encabezado de sección."""
    match = HEADING_RE.match(line)
    if not match:
        return 0
    return len(match.group(1))


def find_section_lines(text: str) -> list[int]:
    """Devuelve los índices de línea (0-based) de encabezados '#' y '##'."""
    if not text:
        return []
    return [idx for idx, line in enumerate(text.splitlines()) if heading_level(line) > 0]


def find_target_section_line(
    section_lines: list[int],
    current_line: int,
    direction: int,
) -> int | None:
    """Devuelve la línea de sección anterior o siguiente respecto a current_line."""
    if not section_lines or direction == 0:
        return None
    if direction > 0:
        for line_idx in section_lines:
            if line_idx > current_line:
                return line_idx
        return None
    for line_idx in reversed(section_lines):
        if line_idx < current_line:
            return line_idx
    return None


@dataclass
class PrompterState:
    """Estado persistido de la ventana «Studio Control — Guion»."""

    active_mode: str = "notes"
    notes_text: str = ""
    prompter_text: str = ""
    notes_font_size: int = NOTES_FONT_DEFAULT
    prompter_font_size: int = PROMPTER_FONT_DEFAULT
    speed_px_s: int = DEFAULT_SPEED_PX_S
    bg_opacity: float = DEFAULT_BG_OPACITY
    auto_scroll_on_rec: bool = False
    read_only: bool = False

    def to_dict(self) -> dict[str, Any]:
        mode = self.active_mode if self.active_mode in VALID_MODES else "notes"
        return {
            "active_mode": mode,
            "notes_text": str(self.notes_text),
            "prompter_text": str(self.prompter_text),
            "notes_font_size": clamp_notes_font(self.notes_font_size),
            "prompter_font_size": clamp_prompter_font(self.prompter_font_size),
            "speed_px_s": clamp_speed(self.speed_px_s),
            "bg_opacity": clamp_opacity(self.bg_opacity),
            "auto_scroll_on_rec": bool(self.auto_scroll_on_rec),
            "read_only": bool(self.read_only),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "PrompterState":
        if not isinstance(data, dict):
            return cls()
        raw_mode = data.get("active_mode")
        active_mode = raw_mode if raw_mode in VALID_MODES else "notes"
        notes_text = data.get("notes_text")
        prompter_text = data.get("prompter_text")
        return cls(
            active_mode=active_mode,
            notes_text=notes_text if isinstance(notes_text, str) else "",
            prompter_text=prompter_text if isinstance(prompter_text, str) else "",
            notes_font_size=clamp_notes_font(data.get("notes_font_size", NOTES_FONT_DEFAULT)),
            prompter_font_size=clamp_prompter_font(
                data.get("prompter_font_size", PROMPTER_FONT_DEFAULT)
            ),
            speed_px_s=clamp_speed(data.get("speed_px_s", DEFAULT_SPEED_PX_S)),
            bg_opacity=clamp_opacity(data.get("bg_opacity", DEFAULT_BG_OPACITY)),
            auto_scroll_on_rec=bool(data.get("auto_scroll_on_rec", False)),
            read_only=bool(data.get("read_only", False)),
        )


def load_prompter_state(path: Path | None = None) -> PrompterState:
    """Lee prompter.json sin lanzar excepciones."""
    cfg_path = path if path is not None else prompter_config_path()
    if not cfg_path.exists():
        return PrompterState()
    try:
        raw = cfg_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return PrompterState()
    return PrompterState.from_dict(data)


def save_prompter_state(state: PrompterState, path: Path | None = None) -> None:
    """Guarda prompter.json de forma atómica con permisos 0600."""
    cfg_path = path if path is not None else prompter_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n"
    tmp_path = cfg_path.with_name(f".{cfg_path.name}.tmp.{os.getpid()}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(tmp_path, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, cfg_path)
        os.chmod(cfg_path, 0o600)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


_PROMPTER_CSS_INSTALLED = False

_PROMPTER_BASE_CSS = """
window.prompter-window {
    background-image: none;
    color: #f3f5f7;
    box-shadow: none;
}
window.prompter-window .titlebar,
window.prompter-window headerbar.prompter-header {
    background-image: none;
    box-shadow: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    min-height: 28px;
    padding: 2px 6px;
    color: #f3f5f7;
}
window.prompter-window headerbar.prompter-header windowcontrols button {
    min-height: 20px;
    min-width: 20px;
    padding: 0 2px;
    color: rgba(243, 245, 247, 0.88);
}
window.prompter-window scrolledwindow,
window.prompter-window scrolledwindow > viewport,
window.prompter-window textview.prompter-text,
window.prompter-window textview.prompter-text text {
    background-image: none;
    background-color: transparent;
    color: #f3f5f7;
    caret-color: #60a5fa;
}
window.prompter-window textview.prompter-text text selection {
    background-color: rgba(59, 130, 246, 0.45);
    color: #ffffff;
}
window.prompter-window .prompter-toolbar {
    padding: 3px 6px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    background-image: none;
    background-color: transparent;
}
window.prompter-window .prompter-btn {
    min-height: 22px;
    min-width: 0;
    padding: 2px 6px;
    font-size: 11px;
    color: #f3f5f7;
    background-image: none;
    background-color: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 5px;
    box-shadow: none;
}
window.prompter-window .prompter-btn:hover {
    background-color: rgba(255, 255, 255, 0.16);
}
window.prompter-window .prompter-btn-active {
    background-color: #2563eb;
    border-color: #3b82f6;
    color: #ffffff;
    font-weight: 700;
}
window.prompter-window .prompter-btn-active:hover {
    background-color: #1d4ed8;
}
window.prompter-window .prompter-btn-play {
    background-color: #16a34a;
    border-color: #22c55e;
    color: #ffffff;
    font-weight: 700;
}
window.prompter-window .prompter-btn-play:hover {
    background-color: #15803d;
}
window.prompter-window .prompter-rec-badge {
    font-size: 10.5px;
    font-weight: 700;
    color: #ef4444;
    padding: 1px 5px;
    border-radius: 4px;
    background-color: rgba(239, 68, 68, 0.18);
}
window.prompter-window .prompter-rec-paused {
    color: #f59e0b;
    background-color: rgba(245, 158, 11, 0.18);
}
window.prompter-window .prompter-guide-band {
    background-color: rgba(96, 165, 250, 0.10);
    border-top: 1px solid rgba(96, 165, 250, 0.30);
    border-bottom: 1px solid rgba(96, 165, 250, 0.22);
}
window.prompter-window .prompter-check,
window.prompter-window .prompter-meta-label {
    font-size: 10.5px;
    color: rgba(243, 245, 247, 0.88);
}
window.prompter-window .prompter-check check {
    min-width: 13px;
    min-height: 13px;
}
"""


def _install_prompter_base_css() -> None:
    global _PROMPTER_CSS_INSTALLED
    if _PROMPTER_CSS_INSTALLED:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_PROMPTER_BASE_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    _PROMPTER_CSS_INSTALLED = True


def _set_css_class(widget: Gtk.Widget, cls: str, enabled: bool) -> None:
    if enabled:
        widget.add_css_class(cls)
    else:
        widget.remove_css_class(cls)


class StudioPrompterWindow(Gtk.Window):
    """Ventana auxiliar ligera con modos Escaleta y Prompter y fondo semitransparente."""

    def __init__(
        self,
        app: Gtk.Application | None,
        on_visibility_changed: Callable[[bool], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        config_path: Path | None = None,
    ) -> None:
        super().__init__(
            application=app,
            title="Studio Control — Guion",
        )
        _install_prompter_base_css()

        self._on_visibility_changed = on_visibility_changed
        self._on_status = on_status
        self._config_path = config_path if config_path is not None else prompter_config_path()
        self._state = load_prompter_state(self._config_path)

        self._dyn_css_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                self._dyn_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
            )

        self._scroll_positions: dict[str, float] = {"notes": 0.0, "prompter": 0.0}
        self._scrolling = False
        self._scroll_timer_id: int | None = None
        self._last_scroll_ts = 0.0
        self._save_debounce_id: int | None = None
        self._tag_debounce_id: int | None = None
        self._pending_tag_buffer: Gtk.TextBuffer | None = None
        self._loading_ui = True
        self._allow_destroy = False
        self._was_active_rec = False
        self._toolbar_collapsed = False
        self._shut_down = False

        self.add_css_class("prompter-window")
        self.set_default_size(560, 220)
        self.set_resizable(True)

        # Dos buffers independientes
        self._notes_buffer = self._create_buffer(self._state.notes_text)
        self._prompter_buffer = self._create_buffer(self._state.prompter_text)

        self._build_ui()
        self._install_key_controller()

        self._apply_heading_tags(self._notes_buffer)
        self._apply_heading_tags(self._prompter_buffer)
        self._apply_mode_ui(save_previous_scroll=False)
        self._apply_read_only_ui()
        self._apply_dynamic_css()
        self._update_meta_labels()
        self._loading_ui = False

        self.connect("close-request", self._on_close_request)
        self.connect("notify::visible", self._on_visible_changed)

    def _create_buffer(self, initial_text: str) -> Gtk.TextBuffer:
        buf = Gtk.TextBuffer()
        buf.set_enable_undo(True)
        buf.create_tag(
            "heading_h1",
            foreground="#38bdf8",
            weight=Pango.Weight.BOLD,
            scale=1.12,
        )
        buf.create_tag(
            "heading_h2",
            foreground="#fbbf24",
            weight=Pango.Weight.BOLD,
            scale=1.05,
        )
        buf.set_text(initial_text)
        buf.connect("changed", self._on_buffer_changed)
        return buf

    def _build_ui(self) -> None:
        header = Gtk.HeaderBar()
        header.add_css_class("prompter-header")
        header.set_show_title_buttons(True)
        header.set_title_widget(Gtk.Box())

        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        mode_box.add_css_class("linked")

        self.btn_mode_notes = Gtk.Button(label="Escaleta")
        self.btn_mode_notes.add_css_class("prompter-btn")
        self.btn_mode_notes.set_tooltip_text("Modo Escaleta: notas y secciones rápidas")
        self.btn_mode_notes.connect("clicked", lambda _b: self.set_mode("notes"))

        self.btn_mode_prompter = Gtk.Button(label="Prompter")
        self.btn_mode_prompter.add_css_class("prompter-btn")
        self.btn_mode_prompter.set_tooltip_text("Modo Prompter: lectura continua bajo la cámara")
        self.btn_mode_prompter.connect("clicked", lambda _b: self.set_mode("prompter"))

        mode_box.append(self.btn_mode_notes)
        mode_box.append(self.btn_mode_prompter)
        header.pack_start(mode_box)

        self.rec_badge = Gtk.Label(label="● REC")
        self.rec_badge.add_css_class("prompter-rec-badge")
        self.rec_badge.set_margin_start(6)
        self.rec_badge.set_visible(False)
        header.pack_start(self.rec_badge)

        self.btn_read_mode = Gtk.Button(label="Editar")
        self.btn_read_mode.add_css_class("prompter-btn")
        self.btn_read_mode.set_tooltip_text(
            "Alternar entre Editar y Lectura (bloquea edición y activa atajos)"
        )
        self.btn_read_mode.connect("clicked", self._on_toggle_read_only)
        header.pack_end(self.btn_read_mode)

        self.btn_collapse = Gtk.Button()
        self.btn_collapse.add_css_class("prompter-btn")
        self._collapse_icon = Gtk.Image.new_from_icon_name("pan-up-symbolic")
        self._collapse_icon.set_pixel_size(14)
        self.btn_collapse.set_child(self._collapse_icon)
        self.btn_collapse.set_tooltip_text("Replegar o mostrar controles secundarios")
        self.btn_collapse.connect("clicked", self._on_toggle_toolbar_collapse)
        self.btn_collapse.set_visible(False)
        header.pack_end(self.btn_collapse)

        self.set_titlebar(header)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        # Barra de controles secundarios
        self.toolbar_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.toolbar_box.add_css_class("prompter-toolbar")

        # Controles de Escaleta
        self.notes_controls_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        btn_prev_sec = Gtk.Button(label="Sec ◀")
        btn_prev_sec.add_css_class("prompter-btn")
        btn_prev_sec.set_tooltip_text("Ir a la sección # / ## anterior (RePág en Lectura)")
        btn_prev_sec.connect("clicked", lambda _b: self.jump_section(-1))

        btn_next_sec = Gtk.Button(label="Sec ▶")
        btn_next_sec.add_css_class("prompter-btn")
        btn_next_sec.set_tooltip_text("Ir a la siguiente sección # / ## (AvPág en Lectura)")
        btn_next_sec.connect("clicked", lambda _b: self.jump_section(1))

        self.notes_controls_box.append(btn_prev_sec)
        self.notes_controls_box.append(btn_next_sec)
        self.toolbar_box.append(self.notes_controls_box)

        # Controles de Prompter
        self.prompter_controls_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        self.btn_play_pause = Gtk.Button(label="▶")
        self.btn_play_pause.add_css_class("prompter-btn")
        self.btn_play_pause.set_tooltip_text("Iniciar o pausar desplazamiento [Espacio en Lectura]")
        self.btn_play_pause.connect("clicked", lambda _b: self.toggle_scroll())

        btn_spd_down = Gtk.Button(label="−")
        btn_spd_down.add_css_class("prompter-btn")
        btn_spd_down.set_tooltip_text("Reducir velocidad de desplazamiento [-]")
        btn_spd_down.connect("clicked", lambda _b: self.adjust_speed(-SPEED_STEP_PX_S))

        self.speed_label = Gtk.Label(label="35px/s")
        self.speed_label.add_css_class("prompter-meta-label")
        self.speed_label.set_width_chars(6)

        btn_spd_up = Gtk.Button(label="+")
        btn_spd_up.add_css_class("prompter-btn")
        btn_spd_up.set_tooltip_text("Aumentar velocidad de desplazamiento [+]")
        btn_spd_up.connect("clicked", lambda _b: self.adjust_speed(SPEED_STEP_PX_S))

        btn_top = Gtk.Button(label="Inicio")
        btn_top.add_css_class("prompter-btn")
        btn_top.set_tooltip_text("Volver al principio del guion")
        btn_top.connect("clicked", lambda _b: self.scroll_to_top())

        self.chk_auto_rec = Gtk.CheckButton(label="Auto REC")
        self.chk_auto_rec.add_css_class("prompter-check")
        self.chk_auto_rec.set_tooltip_text(
            "Auto al grabar: si el guion está visible en Prompter, inicia el scroll al grabar en OBS y lo pausa al pausar o detener"
        )
        self.chk_auto_rec.set_active(self._state.auto_scroll_on_rec)
        self.chk_auto_rec.connect("toggled", self._on_auto_rec_toggled)

        self.prompter_controls_box.append(self.btn_play_pause)
        self.prompter_controls_box.append(btn_spd_down)
        self.prompter_controls_box.append(self.speed_label)
        self.prompter_controls_box.append(btn_spd_up)
        self.prompter_controls_box.append(btn_top)
        self.prompter_controls_box.append(self.chk_auto_rec)
        self.toolbar_box.append(self.prompter_controls_box)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.toolbar_box.append(spacer)

        # Controles comunes
        btn_font_down = Gtk.Button(label="A−")
        btn_font_down.add_css_class("prompter-btn")
        btn_font_down.set_tooltip_text("Reducir tamaño de letra del modo actual")
        btn_font_down.connect("clicked", lambda _b: self.adjust_font_size(-1))

        self.font_label = Gtk.Label(label="16pt")
        self.font_label.add_css_class("prompter-meta-label")
        self.font_label.set_width_chars(4)

        btn_font_up = Gtk.Button(label="A+")
        btn_font_up.add_css_class("prompter-btn")
        btn_font_up.set_tooltip_text("Aumentar tamaño de letra del modo actual")
        btn_font_up.connect("clicked", lambda _b: self.adjust_font_size(1))

        btn_op_down = Gtk.Button(label="−")
        btn_op_down.add_css_class("prompter-btn")
        btn_op_down.set_tooltip_text("Reducir opacidad del fondo (mín. 55 %)")
        btn_op_down.connect("clicked", lambda _b: self.adjust_opacity(-OPACITY_STEP))

        self.opacity_label = Gtk.Label(label="82%")
        self.opacity_label.add_css_class("prompter-meta-label")
        self.opacity_label.set_width_chars(4)

        btn_op_up = Gtk.Button(label="+")
        btn_op_up.add_css_class("prompter-btn")
        btn_op_up.set_tooltip_text("Aumentar opacidad del fondo (máx. 100 %)")
        btn_op_up.connect("clicked", lambda _b: self.adjust_opacity(OPACITY_STEP))

        btn_open = Gtk.Button()
        btn_open.add_css_class("prompter-btn")
        ic_open = Gtk.Image.new_from_icon_name("document-open-symbolic")
        ic_open.set_pixel_size(14)
        btn_open.set_child(ic_open)
        btn_open.set_tooltip_text("Abrir archivo .md o .txt en el modo actual")
        btn_open.connect("clicked", lambda _b: self._open_file_dialog())

        btn_clear = Gtk.Button()
        btn_clear.add_css_class("prompter-btn")
        ic_clear = Gtk.Image.new_from_icon_name("edit-clear-symbolic")
        ic_clear.set_pixel_size(14)
        btn_clear.set_child(ic_clear)
        btn_clear.set_tooltip_text("Limpiar texto del modo actual")
        btn_clear.connect("clicked", lambda _b: self._clear_current_buffer())

        self.toolbar_box.append(btn_font_down)
        self.toolbar_box.append(self.font_label)
        self.toolbar_box.append(btn_font_up)
        self.toolbar_box.append(btn_op_down)
        self.toolbar_box.append(self.opacity_label)
        self.toolbar_box.append(btn_op_up)
        self.toolbar_box.append(btn_open)
        self.toolbar_box.append(btn_clear)

        root.append(self.toolbar_box)

        # Área de texto con overlay para banda guía en modo Prompter
        overlay = Gtk.Overlay()
        overlay.set_vexpand(True)
        overlay.set_hexpand(True)

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scrolled.set_vexpand(True)
        self.scrolled.set_hexpand(True)

        self.text_view = Gtk.TextView()
        self.text_view.add_css_class("prompter-text")
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text_view.set_accepts_tab(True)
        self.scrolled.set_child(self.text_view)
        overlay.set_child(self.scrolled)

        self.guide_band = Gtk.Box()
        self.guide_band.add_css_class("prompter-guide-band")
        self.guide_band.set_can_target(False)
        self.guide_band.set_can_focus(False)
        self.guide_band.set_valign(Gtk.Align.START)
        self.guide_band.set_halign(Gtk.Align.FILL)
        self.guide_band.set_margin_top(14)
        self.guide_band.set_size_request(-1, 40)
        overlay.add_overlay(self.guide_band)

        root.append(overlay)

    def _install_key_controller(self) -> None:
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if not self._state.read_only:
            return False
        blocked_mods = (
            Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.ALT_MASK
            | Gdk.ModifierType.SUPER_MASK
        )
        if state & blocked_mods:
            return False

        if keyval == Gdk.KEY_space and self._state.active_mode == "prompter":
            self.toggle_scroll()
            return True
        if keyval == Gdk.KEY_Up:
            self._scroll_by(-36.0)
            return True
        if keyval == Gdk.KEY_Down:
            self._scroll_by(36.0)
            return True
        if keyval == Gdk.KEY_Page_Up:
            self.jump_section(-1)
            return True
        if keyval == Gdk.KEY_Page_Down:
            self.jump_section(1)
            return True
        if self._state.active_mode == "prompter":
            if keyval in (Gdk.KEY_plus, Gdk.KEY_KP_Add, Gdk.KEY_equal):
                self.adjust_speed(SPEED_STEP_PX_S)
                return True
            if keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
                self.adjust_speed(-SPEED_STEP_PX_S)
                return True
        return False

    def _current_buffer(self) -> Gtk.TextBuffer:
        return (
            self._prompter_buffer
            if self._state.active_mode == "prompter"
            else self._notes_buffer
        )

    def _get_buffer_text(self, buf: Gtk.TextBuffer) -> str:
        start, end = buf.get_bounds()
        return buf.get_text(start, end, True)

    def _emit_status(self, msg: str) -> None:
        if self._on_status is not None:
            self._on_status(msg)

    def _apply_dynamic_css(self) -> None:
        alpha = clamp_opacity(self._state.bg_opacity)
        header_alpha = min(1.0, round(alpha + 0.06, 2))
        font_pt = (
            clamp_prompter_font(self._state.prompter_font_size)
            if self._state.active_mode == "prompter"
            else clamp_notes_font(self._state.notes_font_size)
        )
        css = f"""
window.prompter-window {{
    background-color: rgba(18, 20, 24, {alpha:.2f});
    background-image: none;
    color: #f3f5f7;
}}
window.prompter-window headerbar.prompter-header {{
    background-color: rgba(14, 16, 20, {header_alpha:.2f});
}}
window.prompter-window textview.prompter-text {{
    font-size: {font_pt}pt;
}}
"""
        self._dyn_css_provider.load_from_string(css)
        band_height = max(32, int(round(font_pt * 1.85)))
        self.guide_band.set_size_request(-1, band_height)

    def _update_meta_labels(self) -> None:
        font_pt = (
            self._state.prompter_font_size
            if self._state.active_mode == "prompter"
            else self._state.notes_font_size
        )
        self.font_label.set_text(f"{font_pt}pt")
        self.speed_label.set_text(f"{self._state.speed_px_s}px/s")
        self.opacity_label.set_text(f"{int(round(self._state.bg_opacity * 100))}%")
        self.btn_play_pause.set_label("⏸" if self._scrolling else "▶")
        _set_css_class(self.btn_play_pause, "prompter-btn-play", self._scrolling)

    def _apply_mode_ui(self, save_previous_scroll: bool = True) -> None:
        vadj = self.scrolled.get_vadjustment()
        if save_previous_scroll:
            prev_mode = "prompter" if self.text_view.get_buffer() is self._prompter_buffer else "notes"
            self._scroll_positions[prev_mode] = vadj.get_value()

        is_prompter = self._state.active_mode == "prompter"
        _set_css_class(self.btn_mode_notes, "prompter-btn-active", not is_prompter)
        _set_css_class(self.btn_mode_prompter, "prompter-btn-active", is_prompter)

        self.notes_controls_box.set_visible(not is_prompter)
        self.prompter_controls_box.set_visible(is_prompter)
        self.guide_band.set_visible(is_prompter)

        if is_prompter:
            self.text_view.set_buffer(self._prompter_buffer)
            self.text_view.set_left_margin(44)
            self.text_view.set_right_margin(44)
            self.text_view.set_top_margin(18)
            self.text_view.set_bottom_margin(90)
            self.text_view.set_pixels_above_lines(4)
            self.text_view.set_pixels_below_lines(6)
            self.text_view.set_pixels_inside_wrap(4)
        else:
            self.text_view.set_buffer(self._notes_buffer)
            self.text_view.set_left_margin(14)
            self.text_view.set_right_margin(14)
            self.text_view.set_top_margin(6)
            self.text_view.set_bottom_margin(16)
            self.text_view.set_pixels_above_lines(2)
            self.text_view.set_pixels_below_lines(3)
            self.text_view.set_pixels_inside_wrap(2)

        target_pos = self._scroll_positions.get(self._state.active_mode, 0.0)
        GLib.idle_add(self._restore_scroll_pos, target_pos)
        self._apply_dynamic_css()
        self._update_meta_labels()

    def _restore_scroll_pos(self, pos: float) -> bool:
        vadj = self.scrolled.get_vadjustment()
        max_val = max(vadj.get_lower(), vadj.get_upper() - vadj.get_page_size())
        vadj.set_value(max(vadj.get_lower(), min(max_val, pos)))
        return False

    def _apply_read_only_ui(self) -> None:
        ro = self._state.read_only
        self.text_view.set_editable(not ro)
        self.text_view.set_cursor_visible(not ro)
        self.btn_read_mode.set_label("Lectura" if ro else "Editar")
        _set_css_class(self.btn_read_mode, "prompter-btn-active", ro)
        self.btn_collapse.set_visible(ro)
        if not ro:
            self._toolbar_collapsed = False
        self.toolbar_box.set_visible(not (ro and self._toolbar_collapsed))
        self._collapse_icon.set_from_icon_name(
            "pan-down-symbolic" if self._toolbar_collapsed else "pan-up-symbolic"
        )

    def set_mode(self, mode: str) -> None:
        if mode not in VALID_MODES or mode == self._state.active_mode:
            return
        if self._scrolling:
            self.pause_scroll()
        self._state.active_mode = mode
        self._apply_mode_ui(save_previous_scroll=True)
        self._schedule_save()

    def _on_toggle_read_only(self, _btn: Gtk.Button) -> None:
        self._state.read_only = not self._state.read_only
        self._apply_read_only_ui()
        if self._state.read_only:
            self.text_view.grab_focus()
        self._schedule_save()

    def _on_toggle_toolbar_collapse(self, _btn: Gtk.Button) -> None:
        if not self._state.read_only:
            return
        self._toolbar_collapsed = not self._toolbar_collapsed
        self.toolbar_box.set_visible(not self._toolbar_collapsed)
        self._collapse_icon.set_from_icon_name(
            "pan-down-symbolic" if self._toolbar_collapsed else "pan-up-symbolic"
        )

    def _on_auto_rec_toggled(self, chk: Gtk.CheckButton) -> None:
        if self._loading_ui:
            return
        self._state.auto_scroll_on_rec = chk.get_active()
        self._schedule_save()

    def adjust_font_size(self, delta: int) -> None:
        if self._state.active_mode == "prompter":
            self._state.prompter_font_size = clamp_prompter_font(
                self._state.prompter_font_size + delta
            )
        else:
            self._state.notes_font_size = clamp_notes_font(
                self._state.notes_font_size + delta
            )
        self._apply_dynamic_css()
        self._update_meta_labels()
        self._schedule_save()

    def adjust_speed(self, delta: int) -> None:
        self._state.speed_px_s = clamp_speed(self._state.speed_px_s + delta)
        self._update_meta_labels()
        self._schedule_save()

    def adjust_opacity(self, delta: float) -> None:
        self._state.bg_opacity = clamp_opacity(self._state.bg_opacity + delta)
        self._apply_dynamic_css()
        self._update_meta_labels()
        self._schedule_save()

    def scroll_to_top(self) -> None:
        vadj = self.scrolled.get_vadjustment()
        vadj.set_value(vadj.get_lower())
        self._scroll_positions[self._state.active_mode] = vadj.get_lower()

    def _scroll_by(self, delta_px: float) -> None:
        vadj = self.scrolled.get_vadjustment()
        max_val = max(vadj.get_lower(), vadj.get_upper() - vadj.get_page_size())
        nxt = max(vadj.get_lower(), min(max_val, vadj.get_value() + delta_px))
        vadj.set_value(nxt)

    def start_scroll(self) -> None:
        if self._shut_down or self._state.active_mode != "prompter":
            return
        if self._scrolling:
            return
        self._scrolling = True
        self._last_scroll_ts = time.monotonic()
        self._scroll_timer_id = GLib.timeout_add(SCROLL_FPS_MS, self._on_scroll_tick)
        self._update_meta_labels()

    def pause_scroll(self) -> None:
        self._scrolling = False
        if self._scroll_timer_id is not None:
            GLib.source_remove(self._scroll_timer_id)
            self._scroll_timer_id = None
        self._update_meta_labels()

    def toggle_scroll(self) -> None:
        if self._scrolling:
            self.pause_scroll()
        else:
            self.start_scroll()

    def _on_scroll_tick(self) -> bool:
        if not self._scrolling or self._shut_down:
            self._scroll_timer_id = None
            return False
        now = time.monotonic()
        dt = min(0.15, max(0.0, now - self._last_scroll_ts))
        self._last_scroll_ts = now

        vadj = self.scrolled.get_vadjustment()
        max_val = max(vadj.get_lower(), vadj.get_upper() - vadj.get_page_size())
        if max_val <= vadj.get_lower():
            self.pause_scroll()
            return False
        next_val = vadj.get_value() + self._state.speed_px_s * dt
        if next_val >= max_val:
            vadj.set_value(max_val)
            self.pause_scroll()
            return False
        vadj.set_value(next_val)
        return True

    def _on_buffer_changed(self, buf: Gtk.TextBuffer) -> None:
        if self._loading_ui:
            return
        text = self._get_buffer_text(buf)
        if buf is self._notes_buffer:
            self._state.notes_text = text
        else:
            self._state.prompter_text = text

        if self._tag_debounce_id is not None:
            GLib.source_remove(self._tag_debounce_id)
        self._pending_tag_buffer = buf
        self._tag_debounce_id = GLib.timeout_add(TAG_DEBOUNCE_MS, self._fire_tag_debounce)
        self._schedule_save()

    def _fire_tag_debounce(self) -> bool:
        self._tag_debounce_id = None
        buf = self._pending_tag_buffer
        self._pending_tag_buffer = None
        if buf is not None:
            self._apply_heading_tags(buf)
        return False

    def _apply_heading_tags(self, buf: Gtk.TextBuffer) -> None:
        start, end = buf.get_bounds()
        buf.remove_tag_by_name("heading_h1", start, end)
        buf.remove_tag_by_name("heading_h2", start, end)

        text = buf.get_text(start, end, True)
        for line_idx, line in enumerate(text.splitlines()):
            lvl = heading_level(line)
            if lvl == 0:
                continue
            ok, line_start = buf.get_iter_at_line(line_idx)
            if not ok:
                continue
            line_end = line_start.copy()
            if not line_end.ends_line():
                line_end.forward_to_line_end()
            tag_name = "heading_h1" if lvl == 1 else "heading_h2"
            buf.apply_tag_by_name(tag_name, line_start, line_end)

    def jump_section(self, direction: int) -> None:
        buf = self._current_buffer()
        text = self._get_buffer_text(buf)
        sections = find_section_lines(text)
        vadj = self.scrolled.get_vadjustment()
        if not sections:
            if direction < 0:
                vadj.set_value(vadj.get_lower())
            return

        rect = self.text_view.get_visible_rect()
        top_iter, _top_y = self.text_view.get_line_at_y(rect.y + 8)
        current_line = top_iter.get_line()
        target_line = find_target_section_line(sections, current_line, direction)
        if target_line is None:
            if direction < 0:
                vadj.set_value(vadj.get_lower())
            return

        ok, target_it = buf.get_iter_at_line(target_line)
        if not ok:
            return
        y, _h = self.text_view.get_line_yrange(target_it)
        max_val = max(vadj.get_lower(), vadj.get_upper() - vadj.get_page_size())
        vadj.set_value(max(vadj.get_lower(), min(max_val, float(y))))

    def _open_file_dialog(self) -> None:
        dialog = Gtk.FileDialog(title="Abrir guion (.md / .txt)")
        filters = Gio.ListStore.new(Gtk.FileFilter)

        md_txt = Gtk.FileFilter()
        md_txt.set_name("Guion / Texto (*.md, *.txt)")
        md_txt.add_pattern("*.md")
        md_txt.add_pattern("*.txt")
        filters.append(md_txt)

        all_files = Gtk.FileFilter()
        all_files.set_name("Todos los archivos")
        all_files.add_pattern("*")
        filters.append(all_files)

        dialog.set_filters(filters)
        dialog.open(self, None, self._on_file_dialog_done)

    def _on_file_dialog_done(self, dialog: Gtk.FileDialog, result: object) -> None:
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        if gfile is None:
            return
        path_str = gfile.get_path()
        if not path_str:
            self._emit_status("Guion: no se pudo obtener la ruta del archivo.")
            return
        try:
            content = Path(path_str).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            self._emit_status(f"Guion: error al leer archivo ({exc}).")
            return

        if self._scrolling:
            self.pause_scroll()
        buf = self._current_buffer()
        self._loading_ui = True
        try:
            buf.set_text(content)
            if buf is self._notes_buffer:
                self._state.notes_text = content
            else:
                self._state.prompter_text = content
        finally:
            self._loading_ui = False
        self._apply_heading_tags(buf)
        self.scroll_to_top()
        self.save_now()
        self._emit_status(f"Guion cargado: {Path(path_str).name}")

    def _clear_current_buffer(self) -> None:
        if self._state.active_mode == "prompter" and self._scrolling:
            self.pause_scroll()
        buf = self._current_buffer()
        self._loading_ui = True
        try:
            buf.set_text("")
            if buf is self._notes_buffer:
                self._state.notes_text = ""
            else:
                self._state.prompter_text = ""
        finally:
            self._loading_ui = False
        self.scroll_to_top()
        self.save_now()
        mode_name = "Prompter" if self._state.active_mode == "prompter" else "Escaleta"
        self._emit_status(f"Guion ({mode_name}) limpiado.")

    def on_obs_state_changed(self, state: obsws.ObsState) -> None:
        """Actualiza el indicador REC y gestiona el inicio/pausa automático de scroll."""
        if state.recording:
            self.rec_badge.set_visible(True)
            if state.record_paused:
                self.rec_badge.set_text("❚❚ PAUSA")
                _set_css_class(self.rec_badge, "prompter-rec-paused", True)
            else:
                self.rec_badge.set_text("● REC")
                _set_css_class(self.rec_badge, "prompter-rec-paused", False)
        else:
            self.rec_badge.set_visible(False)
            _set_css_class(self.rec_badge, "prompter-rec-paused", False)

        now_active_rec = bool(state.recording and not state.record_paused)
        if now_active_rec and not self._was_active_rec:
            if (
                self._state.auto_scroll_on_rec
                and self.get_visible()
                and self._state.active_mode == "prompter"
            ):
                self.start_scroll()
        elif not now_active_rec and self._was_active_rec:
            if self._state.auto_scroll_on_rec and self._scrolling:
                self.pause_scroll()
        self._was_active_rec = now_active_rec

    def _schedule_save(self) -> None:
        if self._loading_ui or self._shut_down:
            return
        if self._save_debounce_id is not None:
            GLib.source_remove(self._save_debounce_id)
        self._save_debounce_id = GLib.timeout_add(SAVE_DEBOUNCE_MS, self._fire_save_debounce)

    def _fire_save_debounce(self) -> bool:
        self._save_debounce_id = None
        self.save_now()
        return False

    def save_now(self) -> None:
        """Sincroniza ambos buffers y guarda prompter.json de inmediato."""
        if self._save_debounce_id is not None:
            GLib.source_remove(self._save_debounce_id)
            self._save_debounce_id = None
        self._state.notes_text = self._get_buffer_text(self._notes_buffer)
        self._state.prompter_text = self._get_buffer_text(self._prompter_buffer)
        try:
            save_prompter_state(self._state, self._config_path)
        except OSError as exc:
            self._emit_status(f"Guion: no se pudo guardar ({exc}).")

    def _on_visible_changed(self, _win: Gtk.Window, _pspec: object) -> None:
        if self._on_visibility_changed is not None:
            self._on_visibility_changed(self.get_visible())

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        if self._allow_destroy:
            return False
        self.pause_scroll()
        self.save_now()
        self.set_visible(False)
        if self._on_visibility_changed is not None:
            self._on_visibility_changed(False)
        return True

    def shutdown(self) -> None:
        """Cancela temporizadores activos y guarda estado (idempotente)."""
        if self._shut_down:
            return
        self._shut_down = True
        self.pause_scroll()
        for attr in ("_save_debounce_id", "_tag_debounce_id"):
            source_id = getattr(self, attr, None)
            if source_id is not None:
                GLib.source_remove(source_id)
                setattr(self, attr, None)
        self._pending_tag_buffer = None
        self.save_now()

    def destroy_cleanly(self) -> None:
        """Permite destruir la ventana al cerrar la aplicación principal o la botonera."""
        self._allow_destroy = True
        self.shutdown()
        self.destroy()
