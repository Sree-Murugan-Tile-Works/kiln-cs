"""Periodic push of the readings to VelKilnMaster (port of the Go gateway's pusher.go).

Every ``push.interval_s`` it POSTs one JSON document with the scan time and one entry per point, in the gateway's point
order: ``{"scan_time": "<RFC 3339>", "readings": [{"point": 1, "temp_c": 292.0}, {"point": 2, "temp_c": null}, ...]}``.
``temp_c`` is null when the point has no good reading. The API key goes in ``Authorization: Bearer <key>``. A failed push
is logged and not retried until the next tick; it never raises and never blocks the pollers.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime

from gateway.config import PushConfig
from gateway.store import Store

log = logging.getLogger("gateway.push")


def build_payload(store: Store, points: list[int], now: datetime) -> dict:
    """The JSON body: scan time plus one reading per point (null for a failed or missing reading)."""
    snapshot = store.snapshot()
    readings = []
    for point in points:
        reading = snapshot.get(point)
        readings.append({"point": point, "temp_c": reading.temp_c if reading else None})
    return {"scan_time": now.astimezone().isoformat(timespec="seconds"), "readings": readings}


class Pusher:
    """Sends the payload on a timer. Does nothing at all when ``cfg.url`` is empty."""

    def __init__(self, cfg: PushConfig, store: Store, points: list[int], stop_event: threading.Event,
                 now: Callable[[], datetime] = datetime.now):
        self.cfg = cfg
        self.store = store
        self.points = list(points)
        self.stop_event = stop_event
        self.now = now

    def push_once(self) -> bool:
        """POST the current readings. True only for HTTP 200. Never raises for a network or server problem."""
        body = json.dumps(build_payload(self.store, self.points, self.now())).encode("utf-8")
        request = urllib.request.Request(self.cfg.url, data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
        if self.cfg.api_key:
            request.add_header("Authorization", f"Bearer {self.cfg.api_key}")
        try:
            with urllib.request.urlopen(request, timeout=self.cfg.timeout_s) as response:  # noqa: S310  (http/https only, checked in config)
                if response.status == 200:
                    log.debug("pushed %d points", len(self.points))
                    return True
                log.warning("push: unexpected status %d", response.status)
        except urllib.error.HTTPError as exc:
            log.warning("push: server answered %d %s", exc.code, exc.reason)
        except (urllib.error.URLError, OSError) as exc:
            log.warning("push failed: %s", exc)
        return False

    def run(self) -> None:
        if not self.cfg.url:
            log.info("push: switched off (no url configured)")
            return
        log.info("push: sending to %s every %g s", self.cfg.url, self.cfg.interval_s)
        while not self.stop_event.wait(self.cfg.interval_s):
            try:
                self.push_once()
            except Exception:  # noqa: BLE001  (never let the push thread die)
                log.exception("push: unexpected error")
        log.info("push: stopped")
