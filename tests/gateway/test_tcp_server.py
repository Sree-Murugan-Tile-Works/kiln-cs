"""Stage 4 tests: the Modbus TCP server, as bytes and through a real pymodbus client on localhost."""

import socket
import struct

import pytest
from pymodbus.client import ModbusTcpClient

from gateway.store import Store
from gateway.tcp_server import ModbusTcpServer, handle_request

POINTS = [1, 2, 3, 61, 31]


@pytest.fixture
def store():
    s = Store()
    s.set(1, 292.0)
    s.set(2, 280.7)
    s.set_error(3, "no reply")
    s.set(61, 20.0)
    # point 31 never read
    return s


def request(function=3, start=0, quantity=1, unit=1, transaction=7, protocol=0):
    pdu = struct.pack(">BHH", function, start, quantity)
    return struct.pack(">HHHB", transaction, protocol, len(pdu) + 1, unit) + pdu


def test_reads_registers_in_point_order(store):
    reply = handle_request(request(start=0, quantity=5), store, POINTS, 1.0)
    assert reply[:2] == b"\x00\x07" and reply[6] == 1               # transaction and unit echoed
    assert reply[7:9] == bytes([3, 10])                             # function, byte count
    assert struct.unpack(">5H", reply[9:19]) == (292, 280, 0, 20, 0)  # truncated; failed and never-read points are 0


def test_scale_divides_the_temperature(store):
    reply = handle_request(request(start=0, quantity=1), store, POINTS, 0.1)
    assert struct.unpack(">H", reply[9:11])[0] == 2920


@pytest.mark.parametrize("function", [1, 4, 5, 6, 16, 0x2B])
def test_other_functions_get_illegal_function(store, function):
    reply = handle_request(request(function=function), store, POINTS, 1.0)
    assert reply[7:9] == bytes([function | 0x80, 0x01])


@pytest.mark.parametrize("start, quantity", [(5, 1), (4, 2), (0, 6), (65535, 1)])
def test_out_of_range_gets_illegal_address(store, start, quantity):
    reply = handle_request(request(start=start, quantity=quantity), store, POINTS, 1.0)
    assert reply[7:9] == bytes([0x83, 0x02])


@pytest.mark.parametrize("quantity", [0, 126, 65535])
def test_bad_quantity_gets_illegal_value(store, quantity):
    reply = handle_request(request(quantity=quantity), store, POINTS, 1.0)
    assert reply[7:9] == bytes([0x83, 0x03])


def test_garbage_is_ignored_not_answered(store):
    assert handle_request(b"", store, POINTS, 1.0) is None
    assert handle_request(b"\x00" * 7, store, POINTS, 1.0) is None
    assert handle_request(request(protocol=5), store, POINTS, 1.0) is None


def test_short_function_3_request_is_an_error_not_a_crash(store):
    frame = struct.pack(">HHHBB", 1, 0, 2, 1, 3)
    assert handle_request(frame, store, POINTS, 1.0)[7:9] == bytes([0x83, 0x03])


@pytest.fixture
def server(store):
    srv = ModbusTcpServer("127.0.0.1", 0, store, POINTS, 1.0)
    srv.start()
    yield srv
    srv.stop()


def test_pymodbus_client_reads_over_a_real_socket(server, store):
    client = ModbusTcpClient("127.0.0.1", port=server.bound_port, timeout=2)
    assert client.connect()
    try:
        reply = client.read_holding_registers(0, count=4, device_id=1)
        assert not reply.isError() and reply.registers == [292, 280, 0, 20]
        store.set(3, 55.0)                                           # live update is visible on the next read
        assert client.read_holding_registers(2, count=1, device_id=1).registers == [55]
        assert client.read_holding_registers(10, count=1, device_id=1).isError()
        assert client.read_input_registers(0, count=1, device_id=1).isError()
    finally:
        client.close()


def test_two_clients_at_once_and_split_frames(server):
    a = socket.create_connection(("127.0.0.1", server.bound_port), timeout=2)
    b = socket.create_connection(("127.0.0.1", server.bound_port), timeout=2)
    try:
        frame = request(start=0, quantity=2)
        a.sendall(frame[:5])
        b.sendall(frame)
        a.sendall(frame[5:])                                          # frame arrives in two pieces
        assert len(b.recv(64)) == 13 and len(a.recv(64)) == 13
    finally:
        a.close()
        b.close()


def test_oversized_length_field_drops_the_connection_not_the_server(server):
    bad = socket.create_connection(("127.0.0.1", server.bound_port), timeout=2)
    bad.sendall(struct.pack(">HHHB", 1, 0, 60000, 1))
    assert bad.recv(64) == b""                                        # server closed this client
    bad.close()
    client = ModbusTcpClient("127.0.0.1", port=server.bound_port, timeout=2)
    assert client.connect() and not client.read_holding_registers(0, count=1, device_id=1).isError()
    client.close()
