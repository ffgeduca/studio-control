# SPDX-License-Identifier: GPL-3.0-or-later
"""Cliente obs-websocket v5 en segundo plano para Studio Control."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

# EventSubscription bitmask (obs-websocket v5)
EVENT_SUB_GENERAL = 1 << 0
EVENT_SUB_CONFIG = 1 << 1
EVENT_SUB_SCENES = 1 << 2
EVENT_SUB_OUTPUTS = 1 << 6
EVENT_SUBSCRIPTIONS = (
    EVENT_SUB_GENERAL | EVENT_SUB_CONFIG | EVENT_SUB_SCENES | EVENT_SUB_OUTPUTS
)

BACKOFF_STEPS = (2.0, 3.0, 5.0)
AUTH_FAIL_CLOSE_CODE = 4009
AUTH_RETRY_DELAY = 5.0


def obs_config_path() -> Path:
    """Devuelve la ruta XDG esperada para obs.json."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base / "studio-control" / "obs.json"


@dataclass(frozen=True)
class ObsConfig:
    """Credenciales y dirección del servidor obs-websocket v5."""

    host: str
    port: int
    password: str


def load_obs_config(path: Path | None = None) -> tuple[ObsConfig | None, str | None]:
    """Lee y valida obs.json sin lanzar excepciones."""
    cfg_path = path if path is not None else obs_config_path()
    if not cfg_path.exists():
        return None, f"No existe {cfg_path}"
    try:
        raw = cfg_path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"No se pudo leer {cfg_path}: {exc}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, f"JSON inválido en {cfg_path}"
    if not isinstance(data, dict):
        return None, f"Formato inválido en {cfg_path} (se esperaba un objeto JSON)"

    host = data.get("host")
    port = data.get("port")
    password = data.get("password")

    missing: list[str] = []
    if not isinstance(host, str) or not host.strip():
        missing.append("host")
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        missing.append("port")
    if not isinstance(password, str):
        missing.append("password")

    if missing:
        return None, f"Campos faltantes o inválidos en {cfg_path}: {', '.join(missing)}"

    return ObsConfig(host=host.strip(), port=port, password=password), None


def compute_obs_auth(password: str, salt: str, challenge: str) -> str:
    """Calcula el campo authentication según el protocolo obs-websocket v5."""
    secret_digest = hashlib.sha256((password + salt).encode("utf-8")).digest()
    secret = base64.b64encode(secret_digest).decode("ascii")
    auth_digest = hashlib.sha256((secret + challenge).encode("utf-8")).digest()
    return base64.b64encode(auth_digest).decode("ascii")


def format_duration_mmss(duration_ms: int) -> str:
    """Formatea milisegundos como MM:SS."""
    total_sec = max(0, int(duration_ms)) // 1000
    minutes, seconds = divmod(total_sec, 60)
    return f"{minutes:02d}:{seconds:02d}"


def resolve_fallback_record_dir() -> Path:
    """Resuelve la carpeta de respaldo <videos>/OBS sin depender de OBS."""
    env_videos = os.environ.get("XDG_VIDEOS_DIR", "").strip()
    if env_videos:
        return Path(os.path.expandvars(env_videos)).expanduser() / "OBS"

    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    user_dirs = (Path(xdg_config) if xdg_config else Path.home() / ".config") / "user-dirs.dirs"
    if user_dirs.is_file():
        try:
            text = user_dirs.read_text(encoding="utf-8")
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith("#") or not stripped.startswith("XDG_VIDEOS_DIR="):
                    continue
                match = re.match(r'^XDG_VIDEOS_DIR="?([^"]+)"?$', stripped)
                if match:
                    expanded = match.group(1).replace("$HOME", str(Path.home()))
                    expanded = os.path.expandvars(expanded)
                    if expanded:
                        return Path(expanded).expanduser() / "OBS"
        except OSError:
            pass

    home = Path.home()
    for candidate in (home / "Videos", home / "Vídeos"):
        if candidate.exists():
            return candidate / "OBS"
    return home / "Videos" / "OBS"


SCENE_PREFIX_RE = re.compile(r"^\s*(\d+)(?:[\.\)\-:]|\s|$)")


def scene_natural_sort_key(
    name: str,
    obs_order: int = 0,
    fallback_idx: int = 0,
) -> tuple[int, int, int, int, str]:
    """Clave de ordenación natural por prefijo numérico antes que escenas sin número."""
    match = SCENE_PREFIX_RE.match(name)
    if match:
        return (0, int(match.group(1)), -obs_order, -fallback_idx, name.casefold())
    return (1, 0, -obs_order, -fallback_idx, name.casefold())


def _extract_visible_scenes(raw_scenes: Any) -> tuple[str, ...]:
    """Filtra prefijo '_' y ordena por prefijo numérico natural (y luego orden visual OBS)."""
    if not isinstance(raw_scenes, list):
        return ()
    entries: list[tuple[int, int, str]] = []
    for idx, item in enumerate(raw_scenes):
        if not isinstance(item, dict):
            continue
        name = item.get("sceneName")
        if not isinstance(name, str) or not name or name.startswith("_"):
            continue
        s_index = item.get("sceneIndex")
        order_key = s_index if isinstance(s_index, int) else idx
        entries.append((order_key, idx, name))
    entries.sort(key=lambda t: scene_natural_sort_key(t[2], t[0], t[1]))
    return tuple(name for _order, _idx, name in entries)


def _format_ws_uri(config: ObsConfig) -> str:
    """Construye la URI WebSocket soportando IPv4, nombres de host e IPv6."""
    host = config.host
    if ":" in host and not (host.startswith("[") and host.endswith("]")):
        host = f"[{host}]"
    return f"ws://{host}:{config.port}"


@dataclass(frozen=True)
class ObsState:
    """Instantánea inmutable del estado de conexión y emisión de OBS Studio."""

    connection_state: str = "waiting"  # unconfigured | waiting | connected | auth_error | missing_dep
    status_detail: str = "Esperando a OBS..."
    config_path: str = ""
    scenes: tuple[str, ...] = ()
    current_scene: str = ""
    recording: bool = False
    record_paused: bool = False
    record_base_ms: int = 0
    record_anchor_monotonic: float = 0.0
    virtualcam_active: bool = False
    record_directory: str = ""

    def current_record_ms(self) -> int:
        """Devuelve la duración estimada actual de la grabación en milisegundos."""
        if not self.recording:
            return 0
        if self.record_paused or self.record_anchor_monotonic <= 0.0:
            return max(0, self.record_base_ms)
        elapsed_ms = int(round((time.monotonic() - self.record_anchor_monotonic) * 1000.0))
        return max(0, self.record_base_ms + max(0, elapsed_ms))


class ObsWebSocketClient:
    """Cliente obs-websocket v5 ejecutado en un hilo daemon con su propio bucle asyncio."""

    def __init__(
        self,
        on_state_changed: Callable[[ObsState], None] | None = None,
        on_feedback: Callable[[str], None] | None = None,
        config_path: Path | None = None,
    ) -> None:
        self._on_state_changed = on_state_changed
        self._on_feedback = on_feedback
        self._config_path = config_path if config_path is not None else obs_config_path()

        self._lock = threading.Lock()
        self._state = ObsState(
            connection_state="waiting",
            status_detail="Esperando a OBS...",
            config_path=str(self._config_path),
        )

        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._reload_event: asyncio.Event | None = None
        self._stopping = False

        self._ws: Any = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._req_counter = 0

        self._cut_session_path: Path | None = None
        self._cut_session_stamp: str = ""
        self._cut_output_path: str = ""

        # Logger silenciado para evitar ruido en consola cuando OBS está cerrado
        self._ws_logger = logging.getLogger("studio_control.obs_ws")
        self._ws_logger.handlers.clear()
        self._ws_logger.addHandler(logging.NullHandler())
        self._ws_logger.propagate = False
        self._ws_logger.setLevel(logging.CRITICAL)

    @property
    def state(self) -> ObsState:
        with self._lock:
            return self._state

    @property
    def config_path(self) -> Path:
        return self._config_path

    def _emit_state(self, new_state: ObsState) -> None:
        with self._lock:
            self._state = new_state
        if self._on_state_changed is not None:
            self._on_state_changed(new_state)

    def _update_state(self, **changes: Any) -> ObsState:
        with self._lock:
            new_state = replace(self._state, **changes)
            self._state = new_state
        if self._on_state_changed is not None:
            self._on_state_changed(new_state)
        return new_state

    def _emit_feedback(self, msg: str) -> None:
        if self._on_feedback is not None:
            self._on_feedback(msg)

    def start(self) -> None:
        """Arranca el hilo daemon del cliente WebSocket (idempotente)."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopping = False
            thread = threading.Thread(
                target=self._thread_main,
                name="obs-ws-client",
                daemon=True,
            )
            self._thread = thread
        thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Detiene el cliente WebSocket y espera limpiamente al hilo daemon."""
        with self._lock:
            self._stopping = True
            loop = self._loop
            stop_event = self._stop_event
            thread = self._thread

        if loop is not None and not loop.is_closed():
            try:
                if stop_event is not None:
                    loop.call_soon_threadsafe(stop_event.set)
                ws = self._ws
                if ws is not None:
                    loop.call_soon_threadsafe(lambda: asyncio.create_task(self._safe_close_ws(ws)))
            except RuntimeError:
                pass

        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)

    def reload_config(self) -> None:
        """Relee obs.json y despierta inmediatamente el bucle de reconexión."""
        with self._lock:
            loop = self._loop
            reload_event = self._reload_event
            thread = self._thread

        if thread is None or not thread.is_alive():
            self.start()
            return

        if loop is not None and not loop.is_closed() and reload_event is not None:
            try:
                loop.call_soon_threadsafe(reload_event.set)
            except RuntimeError:
                pass

    def _schedule_coro(self, coro: Any) -> None:
        with self._lock:
            loop = self._loop
            stopping = self._stopping
        if stopping or loop is None or loop.is_closed():
            coro.close()
            return
        try:
            asyncio.run_coroutine_threadsafe(coro, loop)
        except RuntimeError:
            coro.close()

    def set_current_scene(self, scene_name: str) -> None:
        """Cambia la escena de programa activa en OBS."""
        self._schedule_coro(self._action_set_scene(scene_name))

    def toggle_record(self) -> None:
        """Inicia o detiene la grabación en OBS."""
        self._schedule_coro(self._action_simple_toggle("ToggleRecord", "grabación"))

    def toggle_record_pause(self) -> None:
        """Pausa o reanuda la grabación en OBS."""
        self._schedule_coro(self._action_simple_toggle("ToggleRecordPause", "pausa de grabación"))

    def toggle_virtual_cam(self) -> None:
        """Activa o desactiva la cámara virtual en OBS."""
        self._schedule_coro(self._action_simple_toggle("ToggleVirtualCam", "cámara virtual"))

    def mark_cut(self) -> None:
        """Registra un marcador MM:SS — corte en un .txt junto a la carpeta de grabación."""
        self._schedule_coro(self._action_mark_cut())

    async def _safe_close_ws(self, ws: Any) -> None:
        try:
            await ws.close()
        except Exception:
            pass

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        stop_event = asyncio.Event()
        reload_event = asyncio.Event()
        with self._lock:
            self._loop = loop
            self._stop_event = stop_event
            self._reload_event = reload_event
            stopping = self._stopping
        try:
            if not stopping:
                loop.run_until_complete(self._run_loop(stop_event, reload_event))
        finally:
            self._cancel_pending("Cliente detenido")
            pending_tasks = [t for t in asyncio.all_tasks(loop) if not t.done()]
            for task in pending_tasks:
                task.cancel()
            if pending_tasks:
                loop.run_until_complete(asyncio.gather(*pending_tasks, return_exceptions=True))
            loop.close()
            with self._lock:
                self._loop = None
                self._stop_event = None
                self._reload_event = None
                self._ws = None

    async def _wait_interruptible(
        self,
        delay: float,
        stop_event: asyncio.Event,
        reload_event: asyncio.Event,
    ) -> bool:
        """Espera hasta delay segundos; devuelve True si se solicitó parar."""
        if stop_event.is_set():
            return True
        if reload_event.is_set():
            reload_event.clear()
            return False

        wait_stop = asyncio.create_task(stop_event.wait())
        wait_reload = asyncio.create_task(reload_event.wait())
        try:
            done, pending = await asyncio.wait(
                {wait_stop, wait_reload},
                timeout=max(0.0, delay),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            if stop_event.is_set():
                return True
            if reload_event.is_set():
                reload_event.clear()
            return False
        finally:
            for task in (wait_stop, wait_reload):
                if not task.done():
                    task.cancel()

    async def _run_loop(
        self,
        stop_event: asyncio.Event,
        reload_event: asyncio.Event,
    ) -> None:
        try:
            from websockets.asyncio.client import connect as ws_connect
            from websockets.exceptions import ConnectionClosed, WebSocketException
        except ImportError:
            self._update_state(
                connection_state="missing_dep",
                status_detail="Falta python-websockets en el sistema.",
            )
            return

        backoff_idx = 0
        while not stop_event.is_set():
            cfg, err = load_obs_config(self._config_path)
            if cfg is None:
                self._update_state(
                    connection_state="unconfigured",
                    status_detail=err or f"OBS WebSocket sin configurar ({self._config_path})",
                    scenes=(),
                    current_scene="",
                    recording=False,
                    record_paused=False,
                    record_base_ms=0,
                    record_anchor_monotonic=0.0,
                    virtualcam_active=False,
                )
                if await self._wait_interruptible(AUTH_RETRY_DELAY, stop_event, reload_event):
                    break
                continue

            uri = _format_ws_uri(cfg)
            auth_failed = False
            was_connected = False
            ws: Any = None
            try:
                ws = await ws_connect(
                    uri,
                    proxy=None,
                    open_timeout=3.0,
                    ping_interval=20.0,
                    ping_timeout=20.0,
                    close_timeout=1.5,
                    logger=self._ws_logger,
                )
                self._ws = ws

                # Handshake obs-websocket v5: Hello (op:0) -> Identify (op:1) -> Identified (op:2)
                raw_hello = await asyncio.wait_for(ws.recv(), timeout=5.0)
                hello = json.loads(raw_hello)
                if not isinstance(hello, dict) or hello.get("op") != 0:
                    raise RuntimeError("Respuesta Hello inválida de OBS WebSocket")

                hello_data = hello.get("d") if isinstance(hello.get("d"), dict) else {}
                identify_data: dict[str, Any] = {
                    "rpcVersion": 1,
                    "eventSubscriptions": EVENT_SUBSCRIPTIONS,
                }
                auth_info = hello_data.get("authentication")
                if isinstance(auth_info, dict):
                    salt = auth_info.get("salt")
                    challenge = auth_info.get("challenge")
                    if isinstance(salt, str) and isinstance(challenge, str):
                        identify_data["authentication"] = compute_obs_auth(
                            cfg.password, salt, challenge
                        )

                await ws.send(json.dumps({"op": 1, "d": identify_data}))

                raw_identified = await asyncio.wait_for(ws.recv(), timeout=5.0)
                identified = json.loads(raw_identified)
                if not isinstance(identified, dict) or identified.get("op") != 2:
                    raise RuntimeError("Autenticación o Identify rechazado por OBS WebSocket")

                was_connected = True
                backoff_idx = 0
                self._update_state(
                    connection_state="connected",
                    status_detail="Conectado a OBS",
                )

                recv_task = asyncio.create_task(self._receive_loop(ws, stop_event, reload_event))
                sync_task = asyncio.create_task(self._sync_initial_state())
                try:
                    await recv_task
                finally:
                    if not sync_task.done():
                        sync_task.cancel()
                    await asyncio.gather(sync_task, return_exceptions=True)

            except ConnectionClosed as exc:
                close_code = getattr(exc, "code", None)
                if close_code is None and getattr(exc, "rcvd", None) is not None:
                    close_code = exc.rcvd.code
                if close_code == AUTH_FAIL_CLOSE_CODE:
                    auth_failed = True
            except (OSError, asyncio.TimeoutError, WebSocketException, ValueError, RuntimeError):
                pass
            finally:
                self._cancel_pending("Desconectado de OBS")
                self._ws = None
                if ws is not None:
                    await self._safe_close_ws(ws)

            if stop_event.is_set():
                break

            if reload_event.is_set():
                reload_event.clear()
                backoff_idx = 0
                continue

            if auth_failed:
                self._update_state(
                    connection_state="auth_error",
                    status_detail="Contraseña de OBS WebSocket incorrecta",
                    scenes=(),
                    current_scene="",
                    recording=False,
                    record_paused=False,
                    record_base_ms=0,
                    record_anchor_monotonic=0.0,
                    virtualcam_active=False,
                )
                delay = AUTH_RETRY_DELAY
            else:
                self._update_state(
                    connection_state="waiting",
                    status_detail="Esperando a OBS...",
                    scenes=(),
                    current_scene="",
                    recording=False,
                    record_paused=False,
                    record_base_ms=0,
                    record_anchor_monotonic=0.0,
                    virtualcam_active=False,
                )
                if was_connected:
                    backoff_idx = 0
                delay = BACKOFF_STEPS[min(backoff_idx, len(BACKOFF_STEPS) - 1)]
                backoff_idx = min(backoff_idx + 1, len(BACKOFF_STEPS) - 1)

            if await self._wait_interruptible(delay, stop_event, reload_event):
                break

    async def _receive_loop(
        self,
        ws: Any,
        stop_event: asyncio.Event,
        reload_event: asyncio.Event,
    ) -> None:
        async for raw in ws:
            if stop_event.is_set() or reload_event.is_set():
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            op = msg.get("op")
            data = msg.get("d")
            if not isinstance(data, dict):
                continue

            if op == 7:  # RequestResponse
                req_id = data.get("requestId")
                if isinstance(req_id, str):
                    fut = self._pending.pop(req_id, None)
                    if fut is not None and not fut.done():
                        fut.set_result(data)
            elif op == 5:  # Event
                await self._handle_event(data)

    def _cancel_pending(self, reason: str) -> None:
        pending = list(self._pending.values())
        self._pending.clear()
        for fut in pending:
            if not fut.done():
                fut.set_exception(ConnectionError(reason))

    async def _send_request(
        self,
        request_type: str,
        request_data: dict[str, Any] | None = None,
        timeout: float = 4.0,
    ) -> dict[str, Any]:
        ws = self._ws
        if ws is None:
            raise ConnectionError("OBS no está conectado")
        self._req_counter += 1
        req_id = f"sc-{self._req_counter}"
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[req_id] = fut

        payload: dict[str, Any] = {
            "requestType": request_type,
            "requestId": req_id,
        }
        if request_data:
            payload["requestData"] = request_data

        try:
            await ws.send(json.dumps({"op": 6, "d": payload}))
            resp = await asyncio.wait_for(fut, timeout=timeout)
        except Exception:
            self._pending.pop(req_id, None)
            raise

        status = resp.get("requestStatus") if isinstance(resp.get("requestStatus"), dict) else {}
        if not status.get("result", False):
            comment = status.get("comment") or f"error {status.get('code', '?')}"
            raise RuntimeError(f"{request_type}: {comment}")
        data = resp.get("responseData")
        return data if isinstance(data, dict) else {}

    async def _sync_initial_state(self) -> None:
        await self._refresh_scene_list()
        try:
            rec = await self._send_request("GetRecordStatus")
            active = bool(rec.get("outputActive", False))
            paused = bool(rec.get("outputPaused", False))
            duration_ms = int(rec.get("outputDuration", 0) or 0)
            now = time.monotonic() if (active and not paused) else 0.0
            if active and not self._cut_session_stamp:
                self._cut_session_stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            elif not active:
                self._reset_cut_session()
            self._update_state(
                recording=active,
                record_paused=paused,
                record_base_ms=duration_ms if active else 0,
                record_anchor_monotonic=now,
            )
        except Exception:
            pass

        try:
            vcam = await self._send_request("GetVirtualCamStatus")
            self._update_state(virtualcam_active=bool(vcam.get("outputActive", False)))
        except Exception:
            pass

        try:
            rdir = await self._send_request("GetRecordDirectory")
            directory = rdir.get("recordDirectory")
            if isinstance(directory, str) and directory:
                self._update_state(record_directory=directory)
        except Exception:
            pass

    async def _refresh_scene_list(self) -> None:
        try:
            data = await self._send_request("GetSceneList")
        except Exception:
            return
        current = data.get("currentProgramSceneName")
        scenes = _extract_visible_scenes(data.get("scenes"))
        self._update_state(
            scenes=scenes,
            current_scene=current if isinstance(current, str) else "",
        )

    def _reset_cut_session(self) -> None:
        self._cut_session_path = None
        self._cut_session_stamp = ""
        self._cut_output_path = ""

    async def _handle_event(self, event: dict[str, Any]) -> None:
        event_type = event.get("eventType")
        data = event.get("eventData") if isinstance(event.get("eventData"), dict) else {}

        if event_type == "CurrentProgramSceneChanged":
            scene_name = data.get("sceneName")
            if isinstance(scene_name, str):
                self._update_state(current_scene=scene_name)

        elif event_type == "SceneListChanged":
            scenes = _extract_visible_scenes(data.get("scenes"))
            self._update_state(scenes=scenes)

        elif event_type == "CurrentSceneCollectionChanged":
            asyncio.create_task(self._refresh_scene_list())

        elif event_type == "RecordStateChanged":
            output_state = str(data.get("outputState") or "")
            output_active = bool(data.get("outputActive", False))
            output_path = data.get("outputPath")
            if isinstance(output_path, str) and output_path:
                self._cut_output_path = output_path
                self._cut_session_path = Path(output_path).with_suffix(".cortes.txt")

            if output_state == "OBS_WEBSOCKET_OUTPUT_STARTED":
                self._cut_session_stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                if not (isinstance(output_path, str) and output_path):
                    self._cut_session_path = None
                    self._cut_output_path = ""
                self._update_state(
                    recording=True,
                    record_paused=False,
                    record_base_ms=0,
                    record_anchor_monotonic=time.monotonic(),
                )
            elif output_state == "OBS_WEBSOCKET_OUTPUT_PAUSED":
                cur_ms = self.state.current_record_ms()
                self._update_state(
                    recording=True,
                    record_paused=True,
                    record_base_ms=cur_ms,
                    record_anchor_monotonic=0.0,
                )
            elif output_state == "OBS_WEBSOCKET_OUTPUT_RESUMED":
                cur_ms = self.state.current_record_ms()
                self._update_state(
                    recording=True,
                    record_paused=False,
                    record_base_ms=cur_ms,
                    record_anchor_monotonic=time.monotonic(),
                )
            elif output_state in {
                "OBS_WEBSOCKET_OUTPUT_STOPPED",
                "OBS_WEBSOCKET_OUTPUT_STOPPING",
            }:
                if output_state == "OBS_WEBSOCKET_OUTPUT_STOPPED":
                    self._reset_cut_session()
                self._update_state(
                    recording=False,
                    record_paused=False,
                    record_base_ms=0,
                    record_anchor_monotonic=0.0,
                )
            elif output_state == "OBS_WEBSOCKET_OUTPUT_STARTING":
                if not self._cut_session_stamp:
                    self._cut_session_stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            else:
                self._update_state(recording=output_active)

        elif event_type == "VirtualcamStateChanged":
            output_active = bool(data.get("outputActive", False))
            self._update_state(virtualcam_active=output_active)

        elif event_type == "ExitStarted":
            self._reset_cut_session()
            self._update_state(
                connection_state="waiting",
                status_detail="OBS se está cerrando...",
                scenes=(),
                current_scene="",
                recording=False,
                record_paused=False,
                record_base_ms=0,
                record_anchor_monotonic=0.0,
                virtualcam_active=False,
            )

    async def _action_set_scene(self, scene_name: str) -> None:
        try:
            await self._send_request("SetCurrentProgramScene", {"sceneName": scene_name})
            self._update_state(current_scene=scene_name)
            self._emit_feedback(f"OBS escena: {scene_name}")
        except Exception as exc:
            self._emit_feedback(f"OBS error al cambiar escena: {exc}")

    async def _action_simple_toggle(self, request_type: str, label: str) -> None:
        try:
            await self._send_request(request_type)
        except Exception as exc:
            self._emit_feedback(f"OBS error en {label}: {exc}")

    async def _action_mark_cut(self) -> None:
        try:
            rec = await self._send_request("GetRecordStatus")
        except Exception as exc:
            self._emit_feedback(f"OBS no conectado para marcar corte: {exc}")
            return

        if not bool(rec.get("outputActive", False)):
            self._emit_feedback("No hay una grabación activa para marcar corte.")
            return

        duration_ms = int(rec.get("outputDuration", 0) or 0)
        paused = bool(rec.get("outputPaused", False))
        self._update_state(
            recording=True,
            record_paused=paused,
            record_base_ms=duration_ms,
            record_anchor_monotonic=0.0 if paused else time.monotonic(),
        )

        record_dir_str = self.state.record_directory
        try:
            rdir = await self._send_request("GetRecordDirectory")
            fetched = rdir.get("recordDirectory")
            if isinstance(fetched, str) and fetched.strip():
                record_dir_str = fetched.strip()
                self._update_state(record_directory=record_dir_str)
        except Exception:
            pass

        if self._cut_session_path is not None:
            target = self._cut_session_path
        else:
            base_dir = Path(record_dir_str).expanduser() if record_dir_str else resolve_fallback_record_dir()
            if not self._cut_session_stamp:
                self._cut_session_stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            target = base_dir / f"cortes-{self._cut_session_stamp}.txt"
            self._cut_session_path = target

        stamp = format_duration_mmss(duration_ms)
        line = f"{stamp} — corte\n"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as fh:
                fh.write(line)
            self._emit_feedback(f"Corte marcado: {stamp} → {target.name}")
        except OSError as exc:
            self._emit_feedback(f"No se pudo guardar el corte en {target}: {exc}")
