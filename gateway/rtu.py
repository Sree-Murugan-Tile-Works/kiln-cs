"""Reading one temperature meter over Modbus RTU. Shared by the gateway poller and tools/adam4561/scan_test.py.

Pure logic on top of any pymodbus-style client (real or simulated), so it is tested without hardware.
"""

from __future__ import annotations

from dataclasses import dataclass

from gateway.config import FUNCTION_READ_HOLDING, RegisterSpec


@dataclass
class Reading:
    """Result of reading one meter. ``error`` is set when no value could be read."""
    slave: int
    value_c: float | None = None
    error: str | None = None
    open_thermocouple: bool = False


def read_meter(client, slave: int, spec: RegisterSpec, retries: int, max_valid_c: float) -> Reading:
    """Read one unsigned 16-bit temperature register, trying again after a failure.

    Never raises for a bus problem: a timeout, a wrong reply or a Modbus exception code comes back in
    ``Reading.error``. A value above ``max_valid_c`` is kept but flagged as an open thermocouple.
    Only read functions are ever called (holding or input registers); nothing here can write to a meter.
    """
    from pymodbus.exceptions import ModbusException  # imported here so the pure-logic parts load without pymodbus

    read = client.read_holding_registers if spec.function_code == FUNCTION_READ_HOLDING else client.read_input_registers
    last_error = "no attempt made"
    for _attempt in range(retries + 1):
        try:
            response = read(spec.address, count=1, device_id=slave)
        except (ModbusException, OSError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            continue
        if response.isError():
            last_error = f"Modbus error reply: {response}"
            continue
        if not getattr(response, "registers", None):
            last_error = "reply had no register data"
            continue
        value_c = response.registers[0] * spec.scale
        return Reading(slave=slave, value_c=value_c, open_thermocouple=value_c > max_valid_c)
    return Reading(slave=slave, error=last_error)
