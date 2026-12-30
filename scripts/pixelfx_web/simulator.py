"""Frame streaming, effect/sequence workers, and operating-hours scheduling."""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime

from . import db, hardware, strips, themes

class _StreamClient:
    """Bounded SSE queue that coalesces frames (each frame is a full strip snapshot).

    Without a bound, a browser that stalls or disappears silently lets queued
    frames grow for hours until the server runs out of memory or lags behind.
    """

    def __init__(self, max_frames: int = 1, max_status: int = 8):
        self._condition = threading.Condition()
        self._frames: deque[dict] = deque(maxlen=max_frames)
        self._status: deque[dict] = deque(maxlen=max_status)
        self._closed = False

    def put(self, msg: dict) -> None:
        with self._condition:
            if self._closed:
                return
            if msg.get("type") == "frame":
                self._frames.append(msg)
            else:
                self._status.append(msg)
            self._condition.notify()

    def get(self, timeout: float) -> dict | None:
        """Return the next message, or None on timeout or close."""
        with self._condition:
            deadline = time.monotonic() + timeout
            while True:
                if self._status:
                    return self._status.popleft()
                if self._frames:
                    return self._frames.popleft()
                if self._closed:
                    return None
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._frames.clear()
            self._status.clear()
            self._condition.notify_all()


class Simulator:
    def __init__(self):
        self.lock = threading.Lock()
        self.start_lock = threading.Lock()
        self.running = False
        self.status = "Idle"
        self.clients: list[_StreamClient] = []
        self.clients_lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.last_frame: list[tuple[int, int, int]] | None = None
        self.run_strip_id: int | None = None
        self.run_strip_ids: list[int] = []
        self.run_source: str = "manual"

    def broadcast(self, msg: dict) -> None:
        with self.clients_lock:
            clients = list(self.clients)
        for client in clients:
            client.put(msg)

    def broadcast_status(self, message: str) -> None:
        with self.lock:
            strip_id = self.run_strip_id
            source = self.run_source
        self.broadcast({
            "type": "status",
            "message": message,
            "strip_id": strip_id,
            "source": source,
        })

    def controller_status(self) -> list[dict]:
        with self.lock:
            running = self.running
            active_ids = set(self.run_strip_ids or ([] if self.run_strip_id is None else [self.run_strip_id]))
            source = self.run_source
            message = self.status
        groups_by_strip = {}
        for group in db.list_groups():
            for strip_id in group.get("strip_ids") or []:
                groups_by_strip[int(strip_id)] = group
        out = []
        for strip in db.list_strips():
            strip_id = int(strip["id"])
            is_running = running and strip_id in active_ids
            out.append({
                "id": strip_id,
                "name": strip["name"],
                "running": is_running,
                "source": source if is_running else None,
                "message": message if is_running else "Idle",
                "hours_open": db.group_hours_active(groups_by_strip.get(strip_id)),
            })
        return out

    def add_client(self) -> _StreamClient:
        client = _StreamClient()
        with self.clients_lock:
            self.clients.append(client)
        return client

    def remove_client(self, client: _StreamClient) -> None:
        client.close()
        with self.clients_lock:
            try:
                self.clients.remove(client)
            except ValueError:
                pass

    def _prepare_run(self, status: str):
        with self.start_lock:
            with self.lock:
                if self.running and self.thread is not None:
                    # interrupt current effect
                    self.stop_event.set()
                    t = self.thread
                else:
                    t = None
            if t is not None:
                t.join(timeout=2.0)

            with self.lock:
                self.stop_event = threading.Event()
                self.running = True
                self.status = status
                stop_event = self.stop_event

            self.broadcast_status(self.status)
            return stop_event

    def stop_current(self) -> None:
        with self.lock:
            self.stop_event.set()
            t = self.thread
            self.running = False
            self.status = "Stopped"
        if t is not None and t is not threading.current_thread():
            t.join(timeout=2.0)
        self.broadcast_status(self.status)

    def clear_display(self, n: int | None = None) -> None:
        """Set the virtual strip frame to all black and broadcast it to clients."""
        with self.lock:
            count = n if (n is not None and n > 0) else (len(self.last_frame) if self.last_frame else 0)
            if count <= 0:
                return
            frame = [(0, 0, 0)] * int(count)
            self.last_frame = frame
        self.broadcast({"type": "frame", "pixels": frame})

    def _make_strip(self, n: int, stop_event: threading.Event, cfg: dict | None = None, cfgs: list[dict] | None = None) -> strips.WebStrip:
        configs = [c for c in (cfgs or ([cfg] if cfg else [])) if c]
        hardwares: list[hardware.HardwareOutput] = []
        for item in configs:
            if not item.get("hardware_enabled"):
                continue
            try:
                hardwares.append(hardware.HardwareOutput(item))
            except Exception as e:
                name = item.get("name") or f"strip {item.get('id')}"
                self.broadcast_status(f"Hardware output unavailable for {name}: {e}")

        primary = configs[0] if configs else None
        if primary and primary.get("num_pixels"):
            strip_n = max(1, min(300, int(primary["num_pixels"])))
        elif hardwares:
            strip_n = hardwares[0].n
        else:
            strip_n = n

        def publish(frame):
            if stop_event.is_set():
                raise strips.StopEffect()
            self.last_frame = frame
            self.broadcast({"type": "frame", "pixels": frame})

        if len(hardwares) == 1:
            strip = strips.MirroredStrip(strip_n, publish=publish, should_stop=stop_event.is_set, hardware=hardwares[0])
        elif len(hardwares) > 1:
            strip = strips.MultiMirroredStrip(strip_n, publish=publish, should_stop=stop_event.is_set, hardwares=hardwares)
        else:
            strip = strips.WebStrip(strip_n, publish=publish, should_stop=stop_event.is_set)
        # Preserve previous strip state so effects like fade_out can act on current pixels
        if self.last_frame is not None and len(self.last_frame) == strip_n:
            for i, px in enumerate(self.last_frame):
                strip[i] = px
        return strip

    def start_effect(
        self,
        name: str,
        n: int,
        theme_name: str = themes.DEFAULT_THEME,
        params: dict | None = None,
        strip_id: int | None = None,
        source: str = "manual",
    ) -> bool:
        theme_label = themes.THEMES.get(theme_name, themes.THEMES[themes.DEFAULT_THEME])["label"]
        cfg = db.get_strip(strip_id) if strip_id is not None else db.get_active_strip()
        if cfg:
            group = db.get_group_for_strip(int(cfg["id"]))
            if not db.group_hours_active(group):
                self.status = (
                    f"Outside operating hours for group '{group['name']}' "
                    f"({group['hours_start']}-{group['hours_end']})"
                )
                self.broadcast_status(self.status)
                return False
        cfgs = [cfg] if cfg else []
        primary = cfg
        hardware_note = ""
        if primary and primary.get("num_pixels"):
            n = int(primary["num_pixels"])
        if primary:
            hardware_note = f" on {primary['name']}"
        with self.lock:
            self.run_strip_id = int(primary["id"]) if primary else None
            self.run_strip_ids = [int(primary["id"])] if primary else []
            self.run_source = source
        stop_event = self._prepare_run(f"Running {name} ({theme_label}){hardware_note}...")

        def worker():
            with strips._interruptible_sleep(stop_event):
                try:
                    strip = self._make_strip(n, stop_event, primary, cfgs)
                    try:
                        strips.run_effect(strip, name, theme_name=theme_name, params=params)
                    finally:
                        self.last_frame = strip.as_list()
                        if isinstance(strip, (strips.MirroredStrip, strips.MultiMirroredStrip)):
                            strip.close_hardware()
                    if not stop_event.is_set():
                        self.status = f"Done: {name} ({theme_label}){hardware_note}"
                        self.broadcast_status(self.status)
                except strips.StopEffect:
                    # interrupted by a new button press; new worker will update status
                    pass
                except Exception as e:
                    if not stop_event.is_set():
                        self.status = f"Error: {e}"
                        self.broadcast_status(self.status)
                finally:
                    with self.lock:
                        # only clear running if this is still the active worker
                        if self.thread is threading.current_thread():
                            self.running = False
                            self.thread = None

        th = threading.Thread(target=worker, daemon=True)
        with self.lock:
            self.thread = th
        th.start()
        return True

    def _run_sequence_worker(self, name, items, repeat_count, n, primary, cfgs, hardware_note, stop_event):
        def worker():
            with strips._interruptible_sleep(stop_event):
                try:
                    strip = self._make_strip(n, stop_event, primary, cfgs)
                    try:
                        self._play_sequence(
                            stop_event,
                            {"name": name, "items": items, "repeat_count": repeat_count},
                            strip, "", 0, hardware_note,
                        )
                    finally:
                        if isinstance(strip, (strips.MirroredStrip, strips.MultiMirroredStrip)):
                            strip.close_hardware()
                except strips.StopEffect:
                    pass
                except Exception as e:
                    if not stop_event.is_set():
                        self.status = f"Error: {e}"
                        self.broadcast_status(self.status)
                finally:
                    with self.lock:
                        if self.thread is threading.current_thread():
                            self.running = False
                            self.thread = None

        th = threading.Thread(target=worker, daemon=True)
        with self.lock:
            self.thread = th
        th.start()
        return True

    def _play_sequence(self, stop_event, seq, strip, prefix, depth, hardware_note):
        max_depth = 8
        if depth > max_depth:
            raise RuntimeError("Sequence nesting is too deep")
        seq_name = str(seq.get("name") or "Sequence")
        body_items = db.normalize_sequence_items(seq.get("items") or [])
        if not body_items:
            return
        try:
            body_repeat = max(0, int(seq.get("repeat_count", 0)))
        except (TypeError, ValueError):
            body_repeat = 0

        loop = 0
        while True:
            if stop_event.is_set():
                raise strips.StopEffect()
            if body_repeat > 0 and loop >= body_repeat:
                break
            loop += 1
            loop_label = f"loop {loop}/{body_repeat}" if body_repeat > 0 else f"loop {loop}"
            for item in body_items:
                if stop_event.is_set():
                    raise strips.StopEffect()
                cycles = max(1, int(item.get("cycles", 1)))
                if item.get("kind") == "sequence":
                    ref = item["sequence_id"]
                    nested = db.get_sequence(ref)
                    if not nested:
                        self.status = f"{prefix}{seq_name}: missing saved sequence #{ref}"
                        self.broadcast_status(self.status)
                        continue
                    nested_name = str(nested.get("name") or f"Sequence #{ref}")
                    for c in range(1, cycles + 1):
                        if stop_event.is_set():
                            raise strips.StopEffect()
                        self.status = f"{prefix}{seq_name} -> {nested_name} [{c}/{cycles}, {loop_label}]"
                        self.broadcast_status(self.status)
                        self._play_sequence(stop_event, nested, strip, f"{prefix}{seq_name} -> ", depth + 1, hardware_note)
                        self.last_frame = strip.as_list()
                else:
                    effect_name = item["effect"]
                    theme_name = item.get("theme", themes.DEFAULT_THEME)
                    theme_label = themes.THEMES.get(theme_name, themes.THEMES[themes.DEFAULT_THEME])["label"]
                    for c in range(1, cycles + 1):
                        if stop_event.is_set():
                            raise strips.StopEffect()
                        self.status = f"{prefix}{seq_name}: {effect_name} ({theme_label}) [{c}/{cycles}, {loop_label}]"
                        self.broadcast_status(self.status)
                        strips.run_effect(strip, effect_name, theme_name=theme_name, params=item.get("params"))
                        self.last_frame = strip.as_list()
            if body_repeat == 0:
                continue  # infinite
            # finite: handled by while condition
        if depth == 0 and not stop_event.is_set():
            self.status = f"Done sequence: {seq_name}{hardware_note}"
            self.broadcast_status(self.status)

    def start_sequence_preview(self, sequence: dict, n: int, source: str = "preview") -> bool:
        """Run a saved sequence on the active strip for preview (no group ownership)."""
        name = str(sequence.get("name") or "Sequence")
        items = db.normalize_sequence_items(sequence.get("items") or [])
        try:
            repeat_count = int(sequence.get("repeat_count", 0))
        except (TypeError, ValueError):
            repeat_count = 0
        repeat_count = max(0, repeat_count)
        if not items:
            self.status = f"Sequence '{name}' has no effects"
            self.broadcast_status(self.status)
            return False

        cfg = db.get_active_strip()
        cfgs = [cfg] if cfg else []
        if cfg:
            group = db.get_group_for_strip(int(cfg["id"]))
            if not db.group_hours_active(group):
                self.status = (
                    f"Outside operating hours for group '{group['name']}' "
                    f"({group['hours_start']}-{group['hours_end']})"
                )
                self.broadcast_status(self.status)
                return False
        primary = cfg
        if primary and primary.get("num_pixels"):
            n = int(primary["num_pixels"])
        hardware_note = f" on {primary['name']}" if primary else " (preview)"
        with self.lock:
            self.run_strip_id = int(primary["id"]) if primary else None
            self.run_strip_ids = [int(primary["id"])] if primary else []
            self.run_source = source
        stop_event = self._prepare_run(f"Running sequence preview: {name}{hardware_note}...")
        return self._run_sequence_worker(name, items, repeat_count, n, primary, cfgs, hardware_note, stop_event)

    def start_sequence(
        self,
        group_id: int,
        n: int,
        source: str = "manual",
    ) -> bool:
        group = db.get_group(int(group_id))
        if not group:
            self.status = "Group not found"
            self.broadcast_status(self.status)
            return False

        sequence_id = group.get("sequence_id")
        sequence = db.get_sequence(int(sequence_id)) if sequence_id not in (None, "") else None
        if not sequence:
            self.status = f"Group '{group['name']}' has no sequence assigned"
            self.broadcast_status(self.status)
            return False

        name = str(sequence.get("name") or "Sequence")
        items = db.normalize_sequence_items(sequence.get("items") or [])
        try:
            repeat_count = int(sequence.get("repeat_count", 0))
        except (TypeError, ValueError):
            repeat_count = 0
        repeat_count = max(0, repeat_count)

        if not items:
            self.status = f"Sequence '{name}' has no effects"
            self.broadcast_status(self.status)
            return False

        cfgs = []
        for sid in group.get("strip_ids") or []:
            cfg = db.get_strip(int(sid))
            if cfg:
                cfgs.append(cfg)
        if not cfgs:
            self.status = f"Group '{group['name']}' has no strips"
            self.broadcast_status(self.status)
            return False

        # Hours belong to groups. A group run is all-or-nothing.
        if not db.group_hours_active(group):
            self.status = (
                f"Outside operating hours for group '{group['name']}' "
                f"({group['hours_start']}-{group['hours_end']})"
            )
            self.broadcast_status(self.status)
            return False

        primary = cfgs[0]
        if primary and primary.get("num_pixels"):
            n = int(primary["num_pixels"])
        hardware_note = f" on {primary['name']}" if len(cfgs) == 1 else f" on group '{group['name']}' ({len(cfgs)} strips)"
        with self.lock:
            self.run_strip_id = int(primary["id"])
            self.run_strip_ids = [int(cfg["id"]) for cfg in cfgs]
            self.run_source = source
        stop_event = self._prepare_run(f"Running sequence: {name}{hardware_note}...")
        return self._run_sequence_worker(name, items, repeat_count, n, primary, cfgs, hardware_note, stop_event)


SIM = Simulator()


class ScheduleManager:
    """Enforce group operating hours and stop/clear strips when a group closes."""

    def __init__(self, interval: float = 5.0):
        self.interval = max(1.0, float(interval))
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.state: dict[int, bool] = {}

    def start(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception as e:
                SIM.status = f"Schedule error: {e}"
                SIM.broadcast_status(SIM.status)
            self.stop_event.wait(self.interval)

    def _close_group(self, group: dict) -> None:
        """Stop any active run touching this group and turn off virtual and physical pixels."""
        strip_ids = {int(sid) for sid in group.get("strip_ids") or []}
        with SIM.lock:
            active_ids = set(SIM.run_strip_ids)
            if SIM.run_strip_id is not None:
                active_ids.add(int(SIM.run_strip_id))
        touched_run = bool(strip_ids & active_ids)
        if touched_run:
            SIM.stop_current()
        active_strip = db.get_active_strip()
        touched_active = bool(active_strip and int(active_strip["id"]) in strip_ids)
        cleared_n = int(active_strip["num_pixels"]) if (touched_active and active_strip.get("num_pixels")) else None
        if touched_run or touched_active:
            SIM.clear_display(cleared_n)
        for strip_id in sorted(strip_ids):
            strip = db.get_strip(strip_id)
            if strip:
                hardware.clear_hardware_output(strip)
        SIM.broadcast_status(
            f"Operating hours closed for group '{group['name']}' "
            f"({group['hours_start']}-{group['hours_end']})"
        )

    def tick(self) -> None:
        now = datetime.now()
        groups = [group for group in db.list_groups() if group.get("hours_enabled")]
        current_ids = set()
        for group in groups:
            group_id = int(group["id"])
            current_ids.add(group_id)
            is_open = db.group_hours_active(group, now)
            previous = self.state.get(group_id)

            if previous is None:
                self.state[group_id] = is_open
                if is_open:
                    SIM.broadcast_status(
                        f"Operating hours open for group '{group['name']}' "
                        f"({group['hours_start']}-{group['hours_end']})"
                    )
                else:
                    self._close_group(group)
            elif is_open != previous:
                self.state[group_id] = is_open
                if is_open:
                    SIM.broadcast_status(
                        f"Operating hours open for group '{group['name']}' "
                        f"({group['hours_start']}-{group['hours_end']})"
                    )
                else:
                    self._close_group(group)
            elif not is_open:
                strip_ids = {int(sid) for sid in group.get("strip_ids") or []}
                with SIM.lock:
                    active_ids = set(SIM.run_strip_ids)
                    if SIM.run_strip_id is not None:
                        active_ids.add(int(SIM.run_strip_id))
                    is_running = SIM.running
                if is_running and (strip_ids & active_ids):
                    self._close_group(group)

        for stale_id in set(self.state) - current_ids:
            self.state.pop(stale_id, None)


SCHEDULER = ScheduleManager()
