# TxRail-USB: USB link troubleshooting and loop-current check

> **Obsolete (owner, 2026-12-19):** the Novus TxRail-USB is no longer used. Temperature now comes from a Selec PID500-U-C-1 (`connection-diagram.md` §3.5). Kept for history only.

Written 2026-12-12 from a session on the dev laptop (Windows 11). Wiring and settings of the
TxRail are in `project/connection-diagram.md` section 3.5 and `project/hardware-overview.md`
section 11.1; this file only records the USB problem and the check that works without USB.

## 1. What was tried

The owner connected a Novus TxRail-USB to the laptop and SigNow did not detect it.

- **Software:** SigNow (`SigNowSetup.exe`, about V1.2.4.02) installed to
  `C:\Program Files (x86)\SigNow`. TxConfig II (`TxConfigIISetup.exe`) is the older tool that the
  TxRail-USB manual names and works too. Both come from the Novus downloads page
  (https://www.novusautomation.com/site/default.asp?Idioma=1&TroncoID=926290&SecaoID=819426&SubsecaoID=0).
  The installers are not copied into the repo.
- **Driver:** the Silicon Labs CP210x driver (`slabvcp.inf`, 6.7.0.0, 2014) is in the Windows
  driver store, and Windows remembers an old "CP210x USB to UART Bridge (COM3)" that is not
  present now. That the TxRail uses this chip is assumed from the Novus USB interface, not
  confirmed from a manual.
- **Checks run (PowerShell, `Get-PnpDevice`, `pnputil`):** four scans, after plugging in, after a
  cable change, plugged straight into the laptop (no hub or dock), and on a different USB port.
  Every time: no new USB device, no unknown device, no device with an error, no serial port, and
  no USB errors in the system log. Other USB devices re-enumerated normally on the new port.

## 2. Conclusion

It is not a driver problem and not the laptop. A missing driver still leaves an "Unknown
device" entry; here the bus gets no answer at all. Remaining causes, most likely first:

1. The cable is charge-only (a new cable can be charge-only too; test it on a phone).
2. The USB socket or the USB interface of this TxRail is faulty, or the plug is not seated.
3. The laptop port (ruled out by the second port, unless both share a faulty hub).

Next test, not done yet: the TxRail on a second PC with SigNow. If it is not seen there either,
the unit's USB interface is faulty and the supplier or Novus should replace it.

Writing a driver or script cannot help: there is no device on the bus to talk to, and the
configuration protocol is not public. Do not write to the configuration of a loop that feeds
the PLC by guessing at it.

## 3. Loop-current check without USB

The 4-20 mA output does not need USB. It needs the supply on terminals 5 (+) and 6 (-), 10 to
30 V DC (12 to 30 V for the 0-10 V output), and a closed loop. **Which output is in use is not
yet known:** the owner's deck draws 0-10 V (terminals 7/8), and the change to 4-20 mA is planned
(`connection-diagram.md` 3.5). Span assumed 0-250 C from `t_eng_min/max`; the factory setting is
0-100 C. **Both are unverified.**

Formulas: mA = 4 + 16 T / 250, V = 10 T / 250, AD041 count = 6000 T / 250 (replace 250 by the
real span).

| T (C) | Pt100 (ohm) | 4-20 mA | 0-10 V | AD041 count |
|---|---|---|---|---|
| 0 | 100.00 | 4.00 | 0.00 | 0 |
| 50 | 119.40 | 7.20 | 2.00 | 1200 |
| 100 | 138.51 | 10.40 | 4.00 | 2400 |
| 150 | 157.33 | 13.60 | 6.00 | 3600 |
| 200 | 175.86 | 16.80 | 8.00 | 4800 |
| 250 | 194.10 | 20.00 | 10.00 | 6000 |

Bench test, RTD disconnected from the process:

1. Power the unit (24 V on 5 and 6).
2. Feed a Pt100 simulator or a precision resistor to terminals 1, 3 and 4 (3-wire, equal lead
   resistance).
3. Measure. 4-20 mA: meter in mA mode **in series** in the loop (terminal 6 to the supply
   return), loop closed. 0-10 V: DC volts across 7 (+) and 8 (-). Never put a meter in mA mode
   across the supply.
4. Compare with the table at two or three points.

| Reading | Meaning |
|---|---|
| Matches the table | Unit and span as assumed |
| Follows the input, values off | Different span; work it out from two points |
| 21 mA or more, or 10 V | Sensor-fail output (upscale is the factory default): open input, wrong sensor type or bad connection |
| Below 3.8 mA or 0 V | Downscale fail, or input shorted |
| 0 mA | Loop open or no power; check polarity and the supply at 5/6 |
| No change with input | Unit or input stage faulty |

Then compare with the PLC count: 6000 (mA - 4) / 16 on 4-20 mA, 6000 V / 10 on 0-10 V. If the
TxRail output and the AD041 range code in CIO 103 disagree (`01` is 0-10 V, `10` is 4-20 mA),
the temperature is wrong with no error. The TxRail has no isolation between input, output and
USB: do not connect USB while the RTD is in the process.

## 4. Open

- [ ] TxRail on a second PC with SigNow (is the USB interface faulty?)
- [ ] Test the cable on another device
- [ ] Bench loop-current check (section 3); record the real output type, span and fail direction
- [ ] Then the planned change to 4-20 mA (`connection-diagram.md` 3.5)
