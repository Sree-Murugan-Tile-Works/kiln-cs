"""Modbus TCP server so DaqFactory can read the temperatures (port of the Go gateway's tcpserver.go).

Register N holds point N of the gateway's point list (see ``GatewayConfig.all_points``), as an unsigned 16-bit number in
deg C (0 when the point has no good reading). Only function 3 (read holding registers) is served; every other function
gets Modbus exception 1. The unit id of the request is echoed back and not checked, like the Go server.
Nothing a client sends can change a reading or reach a meter.
"""

from __future__ import annotations

import logging
import socketserver
import struct
import threading

from gateway.store import Store

log = logging.getLogger("gateway.tcp")

FUNCTION_READ_HOLDING = 0x03
EXCEPTION_ILLEGAL_FUNCTION = 0x01
EXCEPTION_ILLEGAL_ADDRESS = 0x02
EXCEPTION_ILLEGAL_VALUE = 0x03
MBAP_HEADER_LEN = 7            # transaction id (2), protocol id (2), length (2), unit id (1)
MAX_READ_REGISTERS = 125       # Modbus limit for function 3
IDLE_TIMEOUT_S = 120.0


def handle_request(frame: bytes, store: Store, points: list[int], scale: float) -> bytes | None:
    """Turn one complete request frame (MBAP header + PDU) into a response frame, or None to ignore it."""
    if len(frame) < MBAP_HEADER_LEN + 1:
        return None
    transaction, protocol, _length, unit = struct.unpack(">HHHB", frame[:MBAP_HEADER_LEN])
    if protocol != 0:
        return None                                   # not Modbus
    function = frame[MBAP_HEADER_LEN]
    if function != FUNCTION_READ_HOLDING:
        return _exception(transaction, unit, function, EXCEPTION_ILLEGAL_FUNCTION)
    if len(frame) < MBAP_HEADER_LEN + 5:
        return _exception(transaction, unit, function, EXCEPTION_ILLEGAL_VALUE)
    start, quantity = struct.unpack(">HH", frame[MBAP_HEADER_LEN + 1:MBAP_HEADER_LEN + 5])
    if not 1 <= quantity <= MAX_READ_REGISTERS:
        return _exception(transaction, unit, function, EXCEPTION_ILLEGAL_VALUE)
    if start + quantity > len(points):
        return _exception(transaction, unit, function, EXCEPTION_ILLEGAL_ADDRESS)
    values = [store.register_value(points[start + i], scale) for i in range(quantity)]
    pdu = struct.pack(">BB", function, quantity * 2) + struct.pack(f">{quantity}H", *values)
    return struct.pack(">HHHB", transaction, 0, len(pdu) + 1, unit) + pdu


def _exception(transaction: int, unit: int, function: int, code: int) -> bytes:
    return struct.pack(">HHHBBB", transaction, 0, 3, unit, function | 0x80, code)


class _Handler(socketserver.BaseRequestHandler):
    """One client connection: read frames by their length field and answer each."""

    def handle(self):
        server: ModbusTcpServer = self.server.gateway_server
        self.request.settimeout(IDLE_TIMEOUT_S)
        try:
            while not server.stop_event.is_set():
                header = self._read_exactly(MBAP_HEADER_LEN)
                if header is None:
                    return
                length = struct.unpack(">H", header[4:6])[0]
                if not 1 <= length <= 254:            # unit id + PDU; the Modbus maximum frame is 260 bytes
                    return
                body = self._read_exactly(length - 1)
                if body is None:
                    return
                response = handle_request(header + body, server.store, server.points, server.scale)
                if response is not None:
                    self.request.sendall(response)
        except OSError:
            return                                    # client went away or timed out

    def _read_exactly(self, count: int) -> bytes | None:
        data = b""
        while len(data) < count:
            chunk = self.request.recv(count - len(data))
            if not chunk:
                return None
            data += chunk
        return data


class _TcpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class ModbusTcpServer:
    """Start with ``start()``, stop with ``stop()``. ``port=0`` picks a free port (``bound_port`` tells which)."""

    def __init__(self, host: str, port: int, store: Store, points: list[int], scale: float,
                 stop_event: threading.Event | None = None):
        self.store = store
        self.points = list(points)
        self.scale = scale
        self.stop_event = stop_event or threading.Event()
        self._server = _TcpServer((host, port), _Handler)
        self._server.gateway_server = self
        self._thread: threading.Thread | None = None

    @property
    def bound_port(self) -> int:
        return self._server.server_address[1]

    def start(self) -> None:
        self._thread = threading.Thread(target=self._server.serve_forever, name="modbus-tcp", daemon=True)
        self._thread.start()
        log.info("Modbus TCP server listening on %s:%d (%d registers)", *self._server.server_address[:2], len(self.points))

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread:
            self._thread.join(timeout=5)
        log.info("Modbus TCP server stopped")
