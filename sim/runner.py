"""
The exhaust-path simulation runner: owns the closed loop, the slider values and the history.

It has no web framework or browser in it, so the same class serves the Flask server (a background thread calls
``tick``) and the browser-only build (a timer calls ``tick``; there are no threads there).
"""
import threading
from collections import deque

from sim.loop import ClosedLoop, CHANNELS, DEFAULT_COMMAND
from sim.params import make_params, params_to_dict

HISTORY_SCANS = 3600            # rolling history kept for the browser (1 h at a 1 s scan)
WALL_TICK_S = 0.1               # how often the runner thread wakes
MAX_SCANS_PER_TICK = 300        # safety cap so a high speed cannot starve the server
SPEEDS = (1, 5, 20, 60, 200)    # simulated seconds per wall-clock second offered in the GUI
DEFAULT_SPEED = 5


class SimRunner:
    """Owns the loop, the slider values and the history; safe to call from Flask threads."""

    def __init__(self, autostart: bool = True):
        self._lock = threading.RLock()
        self.values = params_to_dict(make_params())
        self.command_text = DEFAULT_COMMAND
        self.running = True
        self.speed = DEFAULT_SPEED
        self.history: deque[dict] = deque(maxlen=HISTORY_SCANS)
        self._carry = 0.0
        self._stop = threading.Event()
        self._build_loop()
        self._thread: threading.Thread | None = None
        if autostart:
            self._thread = threading.Thread(target=self._run, name="sim-runner", daemon=True)
            self._thread.start()

    # ------------------------------------------------------------------ internals
    def _build_loop(self) -> None:
        self.loop = ClosedLoop(make_params(self.values), self.command_text)
        self.faults = {c: "none" for c in CHANNELS}
        self.offsets = {c: 0.0 for c in CHANNELS}
        self.history.clear()
        self._carry = 0.0

    def _run(self) -> None:
        while not self._stop.wait(WALL_TICK_S):
            self.tick(WALL_TICK_S)

    def tick(self, wall_s: float) -> None:
        """Advance by the simulated time that ``wall_s`` seconds of real time are worth at the chosen speed.

        The thread above calls this every WALL_TICK_S; the browser build has no threads and calls it from a timer
        with the real time that has passed.
        """
        with self._lock:
            if not self.running:
                return
            self._carry += self.speed * wall_s / self.loop.p.scan_interval_s
            scans = min(int(self._carry), MAX_SCANS_PER_TICK)
            self._carry = 0.0 if scans == MAX_SCANS_PER_TICK else self._carry - scans
            self.advance(scans)

    def stop(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------------ actions
    def advance(self, scans: int) -> None:
        with self._lock:
            for _ in range(scans):
                self.history.append(self.loop.step())

    def update_params(self, changes: dict) -> None:
        """Raises ValueError for unknown names or out-of-range values; nothing is changed then."""
        with self._lock:
            merged = {**self.values, **{k: float(v) for k, v in changes.items()}}
            params = make_params(merged)
            self.values = merged
            self.loop.set_params(params)

    def reset_params(self) -> None:
        with self._lock:
            self.values = params_to_dict(make_params())
            self.loop.set_params(make_params(self.values))

    def set_command(self, text: str) -> None:
        with self._lock:
            self.command_text = text
            self.loop.set_command(text)

    def set_fault(self, channel: str, fault: str) -> None:
        with self._lock:
            self.loop.set_fault(channel, fault)
            self.faults[channel] = fault

    def set_offset(self, channel: str, offset: float) -> None:
        with self._lock:
            self.loop.set_offset(channel, offset)
            self.offsets[channel] = offset

    def control(self, action: str, speed: float | None = None) -> None:
        with self._lock:
            if speed is not None:
                if speed not in SPEEDS:
                    raise ValueError(f"speed must be one of {SPEEDS}")
                self.speed = speed
            if action == "pause":
                self.running = False
            elif action == "run":
                self.running = True
            elif action == "reset":
                self._build_loop()
            elif action != "none":
                raise ValueError(f"unknown action '{action}'")

    def snapshot(self, since: float = -1.0) -> dict:
        with self._lock:
            return {
                "running": self.running, "speed": self.speed, "speeds": list(SPEEDS),
                "command": self.command_text, "faults": dict(self.faults),
                "offsets": dict(self.offsets), "values": dict(self.values),
                "time_s": self.loop.time_s,
                "records": [r for r in self.history if r["time_s"] > since],
                # The picture needs the whole path, but only for the latest instant, so it is
                # built here and not stored with every history record.
                "profile": self.loop.profile(),
            }
