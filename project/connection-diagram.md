# Connection Diagram and Wiring Reference

The picture of the four devices with their real terminal layouts is `project/connection-diagram.svg` (editable vector source; terminal names from W613, W471, the ACS560 hardware manual and the cMT3072XH installation sheet). Per the drive manual terminal table, RO3 is 25 RO3C, 26 RO3A, 27 RO3B.

Written 2026-11-16 from a review of every document in `project/reference-docs/`, the owner's
deck `docs/Kiln CS Fan PID.pdf`, and the project docs. It covers the architecture agreed on
2026-11-14 (`hardware-overview.md` §10): the PLC, HMI and drive stay, a Raspberry Pi 5 Compute
Module is added as a supervisor.

**Nothing in this file has been checked on site.** Every line carries one of these tags:

| Tag | Meaning |
|---|---|
| **[M]** | Stated in a manufacturer manual in `project/reference-docs/` (source named) |
| **[D]** | Drawn or printed in the owner's deck |
| **[O]** | Stated by the owner in conversation on 2026-12-02, not yet checked against a datasheet or on site |
| **[P]** | Proposed here, not yet agreed |
| **[V]** | Unknown or inferred. Must be verified on site or in the PLC/HMI project before use |

Do not wire or commission from this document until the [V] items in §9 are closed.

---

## 1. System block diagram

```
                                   PLANT LAN 192.168.16.x  [D]
                                            |
                                            | LAN 1  192.168.16.19 [D]
   +----------------------+         +-------+----------------+
   | Raspberry Pi 5 CM    |         | Weintek cMT3072XH      |
   | (new, supervisor)    |         | HMI (stays)            |
   | calc_pv, heartbeat,  |         | operator panel and     |
   | logging, Flask UI    |         | PLC-to-drive bridge    |
   +---+--------------+---+         +---+----------------+---+
       | Ethernet                       | LAN 2          | CON A (COM2 RS-485 2W)
       | 192.168.100.20 [P]             | 192.168.100.1  | pin 1 D-, pin 2 D+, pin 5 GND [D][M]
       |                                | [D]            |
       |                                |                | RS-485 Modbus RTU
       |                                |                | (HMI = the only master)
       | FINS/TCP port 9600             | FINS/TCP 9600  |
       |                                |                |
   +---+--------------------------------+---+            |
   | PORT B [P]                  PORT A [D] |            |
   |   Omron CP2E-N30DT1-D (stays)          |            |
   |   192.168.100.7 [D]                    |            |
   |   2 ports = built-in layer-2 switch [M]|            |
   |   runs the PID (PIDAT) [V]             |            |
   |   +--------------------------------+   |            |
   |   | CP1W-AD041 analog input unit   |   |            |
   |   | IN1  IN2  IN3  IN4             |   |            |
   +---+--+----+----+----+--------------+---+            |
          |    |    |          | CIO 100.00 pulse [D][O] |
          |    |    |          | train (SPED), not PWM   |
         P1   P2    T                                     |
        [V channel order]       v                         v
                          +-----+-------------------------+-----+
   PLC CIO 100.02 ------->| DI1 (13)                 X5 29 B+   |
   (direct, 6.1)          | DI5 (17) speed pulse [O]    30 A-   |
                          |                             31 DGND |
   hardwired E-stop  ---->| X4 Safe Torque Off                  |
   (2 channels) [V]       |   ABB ACS560-01-12A6-4, frame R1 [M]|
                          +------------------+------------------+
                                             | U V W
                                          fan motor --> fan --> chimney
```

Process order (owner, 2026-11-14, corrected 2026-11-16): kiln with heat-reuse tunnels, duct, fan, venturi-type nozzle
(P1 upstream, P2 in the throat, T), chimney. There is no orifice plate.

### 1.1 Network revision (decided 2026-12-03, replaces the Pi position drawn above)

The diagram above puts the Pi on the PLC's private network with no company-LAN connection.
The owner wants the Pi reachable from the company LAN and the PLC not. Decision: the Pi gets
**two Ethernet ports and is the only gateway**; the control network has no cable to the
company LAN. Reasons, the two rejected ideas and the hardening rules are in
`project/network-and-control-decisions.md` (D1).

```
   company LAN 192.168.16.x
        |                                     |
        | LAN1 192.168.16.19                  | Pi port 1 (company side, address from IT [V])
   +----+-----+                          +----+-----+
   |   HMI    |                          |   Pi     |  firewall, IP forwarding off [P]
   +----+-----+                          +----+-----+
        | LAN2 .100.1                        | Pi port 2 .100.20 (static, no gateway) [P]
        |                                    |
   ===== control network 192.168.100.0/24 (no link to the company LAN) =====
        |                                    |
        +-- PLC PORT A                       +-- PLC PORT B     (the CP2E's two ports are one switch [M])
              Omron CP2E .100.7 --- AD041 --- sensors (4-20 mA, §3.6)
        HMI also: RS-485 Modbus RTU --> ACS560 X5 --> fan
```

Rules: no route and no NAT between the Pi's two ports; the control side has no default
gateway; the PLC is reachable only from the HMI and the Pi. Second Ethernet port on the Pi
and company-side address are open (`network-and-control-decisions.md` Q-N1, Q-N4).

---

## 2. Who talks to whom

| # | Link | From | To | Medium / protocol | Carries | Status |
|---|---|---|---|---|---|---|
| L1 | Sensor loops | P1, P2, T | CP1W-AD041 | 4-20 mA (all three, decided 2026-12-02 **[O]**), shielded twisted pair, one pair per loop | Analog signals | sensors being moved close to the process, T output changing from 0-10 V to 4-20 mA, see §3.6 |
| L2 | HMI to PLC | cMT3072XH LAN 2 | CP2E PORT A | Ethernet, FINS/TCP, port 9600, PLC station 0 | Screens, setpoints, tags | exists **[D][M]** |
| L3 | Pi to PLC | Pi Ethernet port 2 (control side) | CP2E PORT B | Ethernet, FINS/TCP, port 9600 | Pi reads counts, demanded RPM, status. Pi writes flow and heartbeat (or the RPM if the PID moves to the Pi, `network-and-control-decisions.md` D2) | new **[P]**, second Pi port needed |
| L10 | Pi to company LAN | Pi Ethernet port 1 | Company switch | Ethernet; inbound SSH and dashboard only | Dashboard, remote access | new, decided 2026-12-03, address **[V]** |
| L4 | HMI to drive | cMT CON A (COM2) | ACS560 X5 | RS-485 2-wire, Modbus RTU | Today "status" **[D]**. Planned: speed reference too (decision 12) | exists; planned use **[P]** |
| L5 | PLC to drive | CP2E output block, top row terminal **`00`** (CIO 100.00, pulse output); +24 V fed into its `COM(+)` (§6.5) | ACS560 DI5 (terminal 17, frequency input) | Hardwired, 0-16 kHz pulse train | Speed reference (chosen route 2026-12-12 **[O]**, kept next to the Modbus link L4, see §6.4) | wiring and parameters **[V]**, see §8 item 14 |
| L11 | PLC start/stop | CP2E output block, top row terminal **`02`** (CIO 100.02, chosen 2026-12-12, free-on-site check **[V]**); +24 V fed into its `COM(+)` (§6.5) | ACS560 DI1 (terminal 13) | Hardwired, 24 V | Stop (0) / Start (1), parameter 20.03 | owner decision 2026-12-12 **[O]**: no hardwired start/stop switch, this output alone drives DI1 |
| L12 | Drive fault | ACS560 RO3 (terminals 25-27), Fault (-1) | CP2E input block, bottom row terminal **`10`** (CIO 0.10, chosen 2026-12-12, free-on-site check **[V]**); input `COM` to 0 V (§6.5) | Hardwired relay contact | Drive fault / healthy | new, added 2026-12-12 **[O]** |
| L7 | Emergency stop | E-stop button | ACS560 X4 (STO) | Hardwired, 2 channels | Removes torque | **[V]** |
| L9 | Plant LAN | cMT LAN 1 | Plant switch | Ethernet | Remote HMI access | exists **[D]** |

Rules that the wiring must preserve (`hardware-overview.md` §10.5):

- The drive has exactly one Modbus master (the HMI). The Pi has no RS-485 connection.
- The Pi has no wire to the drive and no wire to any sensor.
- The control network (PLC, HMI LAN2, Pi port 2) has no cable and no route to the company LAN. The Pi is the only device with a leg on both.
- The E-stop (STO) stops the drive without any help from the Pi or the PLC. There is no hardwired start/stop switch (owner, 2026-12-12): normal start and stop come from the PLC output.

---

## 3. Sensors to the analog input unit (L1)

### 3.1 CP1W-AD041 terminals **[M]** (W471 pages, deck slide 2)

```
 upper row:   I IN1  V IN2  COM2   I IN3  V IN4  COM4   AG
 lower row:  V IN1  COM1   I IN2  V IN3  COM3   I IN4   NC
```

| Input type | Wiring |
|---|---|
| Voltage (0-10 V, 1-5 V, 0-5 V, ±10 V) | signal + to `V INx`, signal - to `COMx`. Input impedance 1 MΩ min |
| Current (4-20 mA, 0-20 mA) | **link `V INx` to `I INx`**, signal + to that pair, signal - to `COMx`. About 250 Ω |

- Shielded 2-core twisted pair; shield to FG at the unit end.
- No isolation between the four channels. Photocoupler isolation to the PLC only.
- Unused inputs: short `V IN` to `COM` (manual wiring note).

### 3.2 Channel plan **[V]**

The channel order is not in any document. The order below is an assumption to be replaced
with the real one from the PLC program.

| Channel | Signal | Transmitter | Signal type | Range code (word n+1 / n+2) |
|---|---|---|---|---|
| IN1 | P1, upstream gauge pressure | GEMS 5266250LBHT1C, ±250 Pa **[O]** | 4-20 mA **[O]** | `10` (4-20 mA) |
| IN2 | P2, downstream gauge pressure | GEMS 5266250LBHT1C, ±250 Pa **[O]** | 4-20 mA **[O]** | `10` |
| IN3 | T, gas temperature at the nozzle | Selec PID500-U-C-1 (Pt100 in, 4-20 mA retransmission out; the Novus TxRail-USB is no longer used, owner 2026-12-19) **[O]** | 4-20 mA **[O]**, active output (§3.5) | `10` (was `01` while the TxRail gave 0-10 V) |
| IN4 | not used (no ambient sensor, owner 2026-12-12) | none | none | leave at the default |

All three signals are current inputs, so each needs the `V IN` to `I IN` link (§3.4).
The channel order is still the assumption above; only the signal types and the two pressure
transmitters are new. Whether the P1/P2/T order matches the PLC program is still to be read
from the PLC. Short the unused `V IN4` to `COM4` (§3.1).

IN4 is a spare channel. A fourth signal can use it; a fifth needs a second expansion unit
(up to three in total on an N30 **[M]** W613).

### 3.3 PLC words **[M]**, position **[V]**

If the AD041 is the first expansion unit on the N30 CPU:

| Word | Content |
|---|---|
| CIO 2, 3, 4 | Converted counts for IN1...IN3: P1, P2, T (0000...1770 hex = 0...6000; convertible -300...6300). CIO 5 (IN4) is spare |
| CIO 102 | Set data for inputs 1 and 2 (bit 15 = 1, then use / averaging / range code per input) |
| CIO 103 | Set data for inputs 3 and 4 |

The CPU's own I/O uses CIO 0-1 (inputs) and CIO 100-101 (outputs); expansion units follow from
CIO 2 and CIO 102 in connection order (W614). If another unit sits before the AD041 the words
shift.

### 3.4 Pressure transmitter loops **[V]**

Transmitter (owner, 2026-12-02 **[O]**): GEMS 5266250LBHT1C, range ±250 Pa, excitation 24 V DC,
output 4-20 mA. The model suffix has not been decoded and the datasheet is not in
`project/reference-docs/` **[V]**.

Typical 2-wire loop, to be confirmed against the real transmitters:

```
 +24 V DC ----> [+ P1 transmitter -] ----> V IN1 + I IN1 (linked)
                                            COM1 ----> 0 V of the same 24 V supply
```

If the GEMS turns out to be 3-wire or 4-wire (separate supply and signal terminals), each
transmitter needs a 3-core cable or a second pair instead of one pair **[V]**.

**P1 and P2 on the AD041 (current inputs, 2-wire assumed [V], terminals [M] W471):**

```
 AD041 terminals   upper row:   I IN1  V IN2  COM2   I IN3  V IN4  COM4   AG
                   lower row:   V IN1  COM1  I IN2   V IN3  COM3  I IN4   NC

 P1 (IN1):  +24 V ----> P1 transmitter (+)
            P1 transmitter (-) ----> I IN1 (upper row)  --link--  V IN1 (lower row)
            COM1 (lower row) ----> 0 V of the same 24 V supply

 P2 (IN2):  +24 V ----> P2 transmitter (+)
            P2 transmitter (-) ----> I IN2 (lower row)  --link--  V IN2 (upper row)
            COM2 (upper row) ----> 0 V of the same 24 V supply
```

- The link between `V INx` and `I INx` is what selects current mode on that channel; without
  it the loop current is not read correctly. Fit it on both channels.
- Both loops can share one 24 V supply. The four channels are not isolated from each other
  (§3.1), so use one common 0 V and keep each loop on its own shielded twisted pair.
- Loop resistance seen by the transmitter: about 250 ohm (AD041 input) plus cable, well
  inside what a 24 V loop allows. Check the GEMS minimum supply voltage when the datasheet
  is read **[V]**.
- The range code for inputs 1 and 2 is `10` (4-20 mA) in CIO 102 (§3.3).

Each transmitter's low-pressure port is open to the room, so the reading is gauge pressure
(`process-description.md` §2).

**Scaling.** The range is bidirectional, so zero pressure is probably the middle of the span
**[V]**, not 4 mA:

| Loop current | Pressure | AD041 count (4-20 mA = 0...6000) |
|---|---|---|
| 4 mA | -250 Pa | 0 |
| 12 mA | 0 Pa | 3000 |
| 20 mA | +250 Pa | 6000 |

One count is 500 / 6000 = 0.083 Pa. This agrees with the legacy scaling in the code
(`p1_plc_min/max` 0...6000, engineering -250...250), which supports the assumption. A loop
below 3.8 mA reads below 0 counts (fault band); the open-circuit code 8000 appears only
below 3.2 mA (§8 item 1).

### 3.5 Temperature signal converter, Selec PID500-U-C-1 **[M]** `docs/PID500-U_Operating_Manual.pdf`, **[O]** owner 2026-12-19

The Novus TxRail-USB is **no longer used** (owner, 2026-12-19). The 3-wire Pt100 goes to a Selec
PID500-U-C-1 used purely as a signal converter: it measures the RTD and retransmits the
temperature as a 4-20 mA signal to the PLC. It is **not** used for PID control. Model suffix `C-1`:
universal input, three relays, a current output (terminals 8/9) and RS-485 Modbus RTU (terminals
10/11, not used here).

```
 Pt100, 3-wire (manual p.10, "Sensor input wiring"):
     RTD1 ---- terminal 14        (the single lead at one end of the element)
     RTD2 ---- terminal 13        (the two leads at the other end of the element)
     RTD3 ---- terminal 12
     (2-wire Pt100: link 13 and 12)

 4-20 mA retransmission output (manual p.12, Fig. 4; ACTIVE, the PID500 drives the current):
     terminal 8  (AO +) ----> AD041 I IN3  (with V IN3 linked to I IN3, §3.4)
     terminal 9  (AO -) ----> AD041 COM3   (COM3 is tied to the panel 0 V)
     max load 500 ohm, update 100 ms; the AD041 input is about 250 ohm

 Supply (manual p.9 and p.5): terminal 1 = L, terminal 2 = N, 90-270 V AC/DC, 5 VA max (6 VA on the label)
```

| Terminal | Function on the PID500-U-C-1 | Use here |
|---|---|---|
| 1 / 2 | supply L / N, 90-270 V AC/DC | mains feed, fused, own feed in the probe panel **[V]** |
| 3 / 4 / 5 | NO2 / COM2-3 / NO3 | not used (optional sensor-break alarm, see below) |
| 6 / 7 | NO1 / COM1 | not used |
| 8 / 9 | analog output AO + / - (current) | 4-20 mA to `I IN3` / `COM3` |
| 10 / 11 | RS-485 + / - | not used |
| 12 / 13 / 14 | RTD3 / RTD2 / RTD1 | Pt100 leads |

**Programming (manual p.16, 23-26) [M]** to be set on the unit, then checked **[V]**:
1. Input DIP switch (manual p.6) to the TC/RTD position, and Level 0 input type = `PT100`.
2. Level 4, main output = Relay 2 and analog output type = `4-20`. The manual says the analog
   retransmission needs the main output set to Relay 2 (so it is not used as a PID output).
3. Level 2 retransmission scaling: `A-LO` = temperature at 4 mA, `A-HI` = temperature at 20 mA.
   Keep `A-LO` = 0 and `A-HI` = 250 so the existing `t_plc_min/max` 0...6000 and
   `t_eng_min/max` 0...250 stay valid (4 mA = 0 counts, 20 mA = 6000 counts) **[V]** against the
   real temperature range.
4. `S.ERR` (sensor error level): the output level when the Pt100 fails. See §8 item 1.

- The analog output is **active**: no +24 V and no loop supply are needed on its pair (§3.7).
- Isolation: the manual gives 2000 V between the supply and all inputs and outputs. It does not
  state input-to-analog-output isolation **[V]**, so the shield and grounding rules of §3.6 stay.
- Accuracy for RTD inputs: 0.1 % of full scale ± 1 °C. Sampling 200 ms, programmable filter 1-99 s.
- Terminal numbers 8/9 are from the terminal drawing (p.9) and the output wiring figure (p.12).
  The text on p.26 says "terminals 4 and 5" for the analog output; that conflicts with the drawing.
  Confirm 8/9 with a meter on the unit **[V]**.
- RTD lead resistance limit for the PID500 is not given in the manual **[V]**. Lead length is
  short anyway (§3.7).
- Optional: Alarm 2 in the sensor-break mode on relay 3 (terminals 4 / 5) could feed a spare PLC
  input as a real "Pt100 failed" flag. Spare inputs and the wiring are **[V]**.
- Retired: the TxRail 0-10 V to 4-20 mA change, the TxRail USB problem and the thermocouple input
  (the old §3.5.1) no longer apply. The earlier notes are kept in `project/txrail-usb-troubleshooting.md`
  for history only.

### 3.6 Sensor relocation and field cabling (decided 2026-12-02 **[O]**, specification **[P]**)

The pressure transmitters and the RTD move from the control unit to the process, close to the
sensing points. Only the 4-20 mA loops run back to the panel.

```
 FIELD (near the duct)                                    CONTROL PANEL
                                                  +--------------------------+
  P1  GEMS 5266 --- pair 1 (+24 V / signal) ----->|  24 V supply   AD041     |
  P2  GEMS 5266 --- pair 2 ----------------------->|  (shared 0 V)  IN1  IN2  |
  Pt100 -> PID500 --- pair 3 -------------------->|                IN3       |
   (RTD leads short, PID500 mounted at the probe)  |                          |
                                                  +--------------------------+
  shield of each pair: grounded at the panel end only, floating at the field end
```

Loop wiring for P1 and P2 (2-wire loop-powered **[V]**, one pair carries the whole loop). Pair 3 is different: the PID500 is mains powered and its 4-20 mA output is active, so pair 3 carries only the signal (AO + to `I IN3`) and its return (AO - to `COM3`), with no +24 V (§3.5):

```
 panel                        field transmitter
 +24 V  ------ core A ------> [+ transmitter -]
 V INx + I INx (linked) <---- core B ----+
 COMx  ------ to supply 0 V
```

**Cable specification [P]**

| Item | Choice | Reason |
|---|---|---|
| Type | Shielded twisted-pair instrumentation cable, one pair per loop | twist cancels magnetic pickup, shield blocks electric pickup |
| Count | Owner's cable: one armoured cable with 4 twisted pairs (3 used, 1 spare, §3.7); each pair needs its own shield plus an optional overall shield | a plain multi-pair cable without individual shields lets loops couple into each other |
| Conductor | 1.0 mm² (18 AWG); 0.75 mm² (20 AWG) acceptable | cable resistance about 21 Ω/km per conductor, negligible for 4-20 mA |
| Shield | foil with drain wire, grounded at the panel end only | both ends grounded makes a ground loop; the AD041 has no isolation between channels (§8 item 22) |
| Jacket | PVC (70-80 °C) in cool areas. FEP/PTFE or silicone (about 200 °C) for the last stretch near the hot duct | keep the cable away from hot surfaces; also check each transmitter's own ambient limit |
| Routing | separate conduit or tray from VFD and motor cables, at least 30 cm apart, cross power cables at 90° | the ACS560 is the main noise source |
| Field end | IP65 or better junction boxes and cable glands, drip loop | moisture at the terminals |

**Loop voltage check.** For each loop: supply voltage minus the transmitter's minimum
operating voltage must exceed loop current times (250 Ω input + cable resistance). At 20 mA the
current is 0.02 A. For the PID500 the limit is its maximum output load of 500 Ω, so after the
250 Ω AD041 input about 250 Ω remain for cable, far more than any run needs. The GEMS
minimum supply voltage is **[V]** (datasheet needed). Cable length per loop is **[V]**.

**Why the PID500 goes to the field and the RTD does not travel.** A long raw RTD run adds
lead resistance and picks up noise. Mounting the PID500 at the probe keeps the RTD leads short
and sends only a 4-20 mA signal over the long run. The PID500 is a 48 x 48 mm panel instrument
(IP65 front, 0...50 °C ambient), so it goes in the probe panel with a mains feed (90-270 V AC/DC,
5 VA) **[V]**. The alternative is to mount it in the control panel and run the Pt100 the full
80 ft; its lead-resistance limit is not in the manual **[V]**, so the probe panel is assumed.

**Common ground path.** All three loops return to one shared 0 V and the AD041 channels share
a reference, so one grounded RTD sheath can create a ground loop (§8 item 22). Keep every
shield grounded at the panel only and keep the RTD sheath isolated from the duct **[V]**.

---

### 3.7 Probe panel to control panel: 80 ft armoured cable, 4 twisted pairs (owner, 2026-12-12 **[O]**, details **[P]**)

Drawing: `project/sensor-wiring.svg`. Two panels: the **probe panel** (near the duct) holds the
Selec PID500-U-C-1 with its Pt100, and the P1 and P2 pressure transmitters; the **control panel**
holds the PLC, the AD041 and the 24 V supply. One armoured cable with 4 twisted pairs, about
80 ft (24 m), joins them. The Pt100 (3-wire, **[V]** that it is Pt100 not Pt1000) is wired to the
PID500 inside the probe panel with short leads, so only 4-20 mA signals run the 80 ft.

**P1 and P2 need no separate power line.** A loop-powered 2-wire transmitter takes its 24 V and returns
its signal on the same pair: core A carries +24 V out, core B carries the current back. **The PID500 does
need a mains feed** in the probe panel (90-270 V AC/DC, 5 VA, fused, from the control side or a local
socket **[V]**); it is not carried in this cable. Its output is active, so pair 3 has no +24 V.

| Pair | Sensor | Probe panel terminals | Control panel terminals | Notes |
|---|---|---|---|---|
| 1 | P1 upstream, GEMS 5266250LBHT1C, ±250 Pa | `+` (core A), `-` (core B) **[V]** | core A from panel +24 V; core B to `I IN1` (link `V IN1`); `COM1` to 0 V | channel plan §3.2 |
| 2 | P2 throat, GEMS 5266250LBHT1C, ±250 Pa | `+`, `-` **[V]** | core A from +24 V; core B to `I IN2` (link `V IN2`); `COM2` to 0 V | |
| 3 | T duct, Selec PID500-U-C-1 (Pt100, active 4-20 mA) | `9` (AO -, core A), `8` (AO +, core B) **[M]** | core A to `COM3` (0 V); core B to `I IN3` (link `V IN3`) | RTD on terminals `14`, `13`, `12` in the probe panel; mains on `1`, `2` |
| 4 | spare | not connected | not connected | use for a third core if the GEMS is 3-wire **[V]** |

Core colours and the GEMS terminal markings are read off the cable and the transmitters on site **[V]**.

**Is the shielded cable enough?** The shield is necessary (the ACS560 and its motor cable are the
main noise source) but only part of the answer. All of these together make the loops robust:

1. Twisted pairs (the cable has them), and each pair in its own foil shield with a drain wire.
2. Shield drains of all pairs bonded to the control panel earth bar and **only there**. At the probe
   panel the drains are taped back, not connected, so there is no ground loop.
3. The armour is mechanical protection and safety earth, not a signal shield: bond it to PE at both
   glands, and keep it separate from the signal shield drains.
4. One common 0 V for the three loops (the AD041 channels are not isolated from each other, §8 item 22);
   the probe panel has no second connection to 0 V.
5. Route the cable at least 30 cm from motor, drive and Modbus cables and cross them at 90 degrees.
6. The Pt100 sheath must not touch the duct (it would ground the sensor).

**80 ft check.** 18 AWG copper is about 21 ohm/km, so 24 m is about 0.5 ohm per core and about
1 ohm for the round trip. At 20 mA that is about 20 mV, negligible next to the AD041 input (about
250 ohm). The PID500 allows 500 ohm, so about 250 ohm remain for cable, far more
than needed. 20 AWG (33 ohm/km) gives about 1.6 ohm, still fine. Cable length does not affect a
4-20 mA signal at this size. The GEMS minimum supply voltage is **[V]** (datasheet needed); with 24 V
and 250 ohm at 20 mA it must be below about 18 V.

**Probe panel notes.**
- Program the PID500 from its front keys (§3.5); no PC link is needed.
- Terminals `14`, `13`, `12` take three leads of equal gauge and length: `14` is the single lead (RTD1),
  `13` and `12` the two leads at the other end of the element **[M]**.
- Fit a fuse or breaker in the mains feed to terminals `1` and `2`; the PID500 has no mains fuse that is documented **[V]**.

## 4. Ethernet (L2, L3, L9)

| Device | Port | Address | Source |
|---|---|---|---|
| Weintek HMI | LAN 1 | 192.168.16.19 (plant LAN) | **[D]** slide 6 |
| Weintek HMI | LAN 2 | 192.168.100.1 | **[D]** |
| Omron CP2E | PORT A | 192.168.100.7 | **[D]** |
| Omron CP2E | PORT B | same IP as PORT A (the two ports are one layer-2 switch) | **[M]** W613 |
| Raspberry Pi | Ethernet port 2 (control side) | 192.168.100.20 / 255.255.255.0, static, no gateway | **[P]** |
| Raspberry Pi | Ethernet port 1 (company side) | assigned by IT, range open | decided 2026-12-03, address **[V]** |

- The CP2E-N30 has two Ethernet ports with a built-in switching hub (W613; N14/N20 do not).
  The Pi can plug straight into PORT B. No extra switch is needed. Confirm PORT B is free **[V]**.
- FINS/TCP connections on the CP2E-N: **3 for the user plus 1 reserved for CX-Programmer**
  (W614 §15-2-2). The HMI uses one and the Pi one, leaving one spare.
- The PLC's FINS node address is set in the PLC Setup, not on a switch (W614). The Omron default
  ties it to the last octet of the IP, which would make it 7, but read the real value from
  the PLC Setup **[V]**. The Pi's own node address is handed out automatically during the
  FINS/TCP handshake, so no fixed client node is needed.
- **Revised 2026-12-03:** the Pi now has a second network interface on the company LAN (§1.1), so
  the earlier "no NTP, dashboard only on a local monitor" limits no longer apply. The carrier
  board's RTC still matters as a fallback. The Pi needs firewall rules and a dashboard login
  before it is connected (`network-and-control-decisions.md` D1.7).
- The HMI connection guide notes that the Weintek driver switches the PLC from RUN to MONITOR
  mode on initialisation.

---

## 5. HMI to drive, RS-485 Modbus RTU (L4)

### 5.1 Wires **[D]** slide 6, pins confirmed in **[M]** Weintek datasheet and ACS560 manuals

| Weintek CON A (9-pin D-sub female), COM2 RS-485 2W | Wire | ACS560 X5 |
|---|---|---|
| Pin 1, Data- | twisted pair, core 1 | 30, A- |
| Pin 2, Data+ | twisted pair, core 2 | 29, B+ |
| Pin 5, GND | third core | 31, DGND |
| shell | cable shield, grounded at one end | SCR / grounding clamp |

- COM3 RS-485 is on pins 6 (Data-) and 9 (Data+) of the same connector. The deck uses COM2.
- The drive is frame **R1** (12A6-4, 12.6 A, 5.5 kW; hardware manual ratings table). On frames
  R0-R2 there is **one** switch, `S100 TERM & BIAS`, default off. With only two devices on the
  line the drive is the last unit, so S100 should be ON. Whether the Weintek end needs an
  external 120 Ω resistor is **[V]**.
- The datasheet in the repo is for the **cMT3072XH2**; the deck says **cMT3072XH**. The XH
  product sheet from Wachendorff is now also in `reference-docs/`. Check the nameplate and the
  pinout of the fitted unit **[V]**.

### 5.2 Drive parameters that this link depends on **[M]** ACS560 firmware manual, values **[V]**

| Parameter | Meaning | Default | Needed |
|---|---|---|---|
| 58.01 Protocol enable | Turns on the embedded fieldbus | None | Modbus RTU |
| 58.03 Node address | Modbus slave address | 1 | must match the HMI |
| 58.04 / 58.05 | Baud rate / parity | 19.2 kbps / - | must match the HMI |
| 58.14 Communication loss action | What the drive does when Modbus stops | **Fault (drive trips)** | **Speed ref safe** |
| 58.15 Communication loss mode | Which messages reset the timer | Cw / Ref1 / Ref2 | see note |
| 58.16 Communication loss time | Timeout | 3.0 s | to be set with the process owner |
| 28.41 Frequency ref safe (22.41 Speed ref safe in vector mode) | The safe speed | 0 | the agreed safe speed |
| 58.06 Communication control | Refresh settings | - | needed after changing group 58 |
| 20.01, 28.11 / 22.11 | Start/stop source, reference source | DI1, AI1 (ABB standard macro) | start/stop stays on DI1; reference from EFB ref1 |

Default holding registers, ABB Drives profile: 400001 control word, 400002 reference 1,
400003 reference 2, 400004 status word, 400005 actual 1, 400006 actual 2. Each can be
remapped with 58.101...58.106.

Notes:

- With the default `58.14 = Fault`, a rebooting HMI or a pulled connector **trips the drive and
  stops the fan**. That contradicts the agreed "go to a safe speed" behaviour, so 58.14 and
  28.41 must be set before the HMI carries the reference.
- With the default `58.15 = Cw / Ref1 / Ref2`, only **writes** of the control word or a
  reference reset the timer. An HMI that only reads status does not. The HMI must rewrite the
  reference periodically, faster than 58.16, even when the value has not changed.
- Loss monitoring is active only when control or reference is expected from the fieldbus.
- The installed drive's parameters are unknown. Take a parameter backup first **[V]**.

---

## 6. Drive control terminals (L5, L6, L7)

ABB standard macro defaults **[M]** (deck slide 7, hardware manual). The parameters actually
set on the installed drive are **[V]**.

| Terminal | Name | Default function | Used for |
|---|---|---|---|
| 1 | SCR | Signal cable shield | shields |
| 2, 3 | AI1, AGND | Frequency reference 0-10 V | candidate for today's PLC speed signal **[V]** |
| 4 | +10V | Reference voltage, 20 mA max | - |
| 5, 6 | AI2, AGND | Not configured | - |
| 7, 8, 9 | AO1, AO2, AGND | Output frequency, output current | - |
| 10, 11 | +24V, DGND | Auxiliary 24 V, 250 mA max | supply for DI contacts |
| 12 | DCOM | Digital input common (jumpered to DGND at the factory) | - |
| 13 | DI1 | Stop (0) / Start (1), parameter 20.03 | **PLC start/stop output (CIO 100.02), direct** (§6.1, §6.4) |
| 14 | DI2 | Forward / reverse | - |
| 15, 16 | DI3, DI4 | Constant frequency selection | option: hardwired fixed safe speed |
| 17 | DI5 | Ramp selection. **Can be a frequency input, 0-16 kHz** | **PLC speed pulse (chosen 2026-12-12 [O], §6.4)** |
| 18 | DI6 | Not configured | - |
| 19-21 | RO1 | Ready run | - |
| 22-24 | RO2 | Running | option: to a PLC input |
| 25-27 | RO3 | Fault (-1) | **to a PLC input (chosen 2026-12-12 [O], §6.4)** |
| 29, 30, 31 | B+, A-, DGND | Modbus RTU | HMI (§5) |
| X4 | STO | Safe Torque Off, factory jumpers fitted | **E-stop** |

### 6.1 Start / stop: PLC output direct to DI1, no switch **[O]** route, **[V]** details

Owner decision 2026-12-12: no hardwired start/stop switch is fitted, and the old direct Run/Stop
switch (the one fed from X2:10) is removed. The PLC start/stop output is the only thing on DI1.

```
 CP2E output terminal `02` (CIO 100.02) ------------------------------- ACS560 X2: 13 (DI1)
 panel +24 V ---> CP2E `COM(+)` that serves `02` (feeds the output, §6.5)
 panel 0 V ---------------------------------------------------------- X2: 11 (DGND)   12 (DCOM) jumpered to 11
```

- Output ON = start, OFF = stop. If the PLC stops, loses power or the output fails, the drive stops.
- The only hardwired stop is the E-stop on STO (§6.2). Anyone who needs to stop the fan normally
  does it from the HMI or the PLC, so the HMI screen needs a stop button **[V]**.
- Not a safety function. The E-stop stays the safety stop.

### 6.2 Emergency stop into Safe Torque Off **[V]**

Both STO inputs must be closed for the drive to run. The drive ships with **jumpers** from
`OUT1` to `IN1` and `IN2`. An E-stop only works if those jumpers were removed and a
two-channel E-stop contact was wired in their place:

```
 OUT1 ----[ E-stop contact 1 ]---- IN1
 OUT1 ----[ E-stop contact 2 ]---- IN2
```

The terminal numbers disagree between documents: the default-connection table on deck slide 7
gives, for frames R0-R2, `34 SGND, 35 OUT1, 36 IN1, 37 IN2`; the hardware manual's technical
data lists `34 OUT1, 35 OUT2, 36 SGND, 37 IN1, 38 IN2`. **Read the labels on the drive itself
and do not rely on the numbers.** STO removes torque and the fan coasts down; it is not a
controlled stop.

### 6.3 PLC speed signal options (L5) **[V]**

Slide 5 draws a pulse train from the PLC to the drive, and slide 3 lists the CP2E pulse outputs
(CIO 100.00, 100.01, 101.00, 101.01; 1 Hz-100 kHz; PWM 2-6553.5 Hz). The CP2E base unit has no
analog output. Two wirings would fit:

| Candidate | PLC side | Drive side | Check |
|---|---|---|---|
| Pulse frequency | CIO 100.00 pulse output (DT1 = sourcing, 24 V) | DI5 as frequency input, group 11 parameters, 16 kHz max | drive 11.xx parameters; wire on terminal 17 |
| PWM to analog | `PWM(891)` output through a converter or filter, from **CIO 100.01 only** (not 100.00) | AI1, 0-10 V | a converter module in the cabinet; 100.01 is also pulse output 1's terminal, so the two cannot be used together |

**Chosen 2026-12-12 [O]: the pulse frequency route (first row).** The converter route is not
used. §6.4 has the wiring.

**PWM is not available on CIO 100.00 (checked 2026-12-14 in W614 §13-1-1 and W483 p. 2-358).**
The CP2E-N30DT1-D has one PWM output, `PWM(891)` port `#1000` (duty in 1 % steps, frequency in
0.1 Hz steps; `#1100` = 1 Hz steps), and it leaves from CIO 100.01 only. CIO 100.00 is the pulse
(CW) terminal of pulse output 0, so the speed signal there is a **pulse train** from `SPED` or
`ACC` in continuous mode (a frequency, not a duty), which is what DI5 as a frequency input
expects.

A sourcing (PNP) PLC output driving a drive digital input needs the PLC output supply's 0 V
joined to the drive's DGND/DCOM, and +24 V fed into the PLC `COM(+)` terminal that serves that
output (§6.5).

#### Drive-side parameters for the DI5 frequency input **[V]**

Source: ACS560 standard-control firmware manual (`docs/Kiln CS Fan PID/ABB ACS560StandardControl
Firmware Manual.pdf`), group 11 (pp. 186-187) and the reference-source parameters in groups 22 and
28. DI5 reads the **frequency** of the incoming pulses, 0-16000 Hz; it does not measure the duty
cycle, so a fixed-frequency PWM signal would always read the same value.

| Parameter | Name | Setting | Note |
|---|---|---|---|
| 11.21 | DI5 configuration | **Frequency input** (default: Digital input) | DI5 then stops working as a digital input; the macro's DI5 function (ramp selection in the ABB standard macro) must not be left active **[V]** |
| 11.38 | Freq in 1 actual value | read only | incoming frequency in Hz, 0-16000; use it to check what the PLC really sends |
| 11.39 | Freq in 1 scaled value | read only | the value after the 11.42-11.45 scaling |
| 11.42 | Freq in 1 min | lowest PLC pulse frequency used, Hz (default 0) | must match the PLC's lowest `SPED` frequency |
| 11.43 | Freq in 1 max | highest PLC pulse frequency used, Hz (default 16000) | the PLC `SPED` frequency must not exceed this, and 16000 is the hardware limit |
| 11.44 | Freq in 1 at scaled min | reference value at 11.42 (default 0.000) | the unit is the reference unit: Hz in scalar control, rpm in vector control |
| 11.45 | Freq in 1 at scaled max | reference value at 11.43 (default 50.000, 60.000 at 60 Hz supply) | the fan's maximum reference |
| 28.11 | Ext1 frequency ref1 | **Frequency input** (value 17) | used when the motor control mode (99.04) is **Scalar**, which is the ABB standard macro default and what §8 item 19 assumes |
| 22.11 | Ext1 speed ref1 | **Frequency input** (value 17) | used instead of 28.11 when 99.04 is **Vector**; the standard macro default is AI1 scaled |
| 19.11, 20.01 | Ext1/Ext2 selection, Ext1 commands | unchanged (EXT1, In1 Start) | start/stop stays on DI1 (§6.1); the speed source in 22.11 / 28.11 must be this pulse input or the Modbus reference, not both (§8 item 24) |

The scaling is a straight line: reference = 11.44 + (f - 11.42) / (11.43 - 11.42) x (11.45 - 11.44),
where f is the pulse frequency in Hz. Example only, not a decision: 11.42 = 0, 11.43 = 10000,
11.44 = 0, 11.45 = 50 would make 5000 Hz from the PLC mean 25 Hz at the drive. The real span
depends on item 19 (RPM against Hz, `motor_max_rpm` = 450), which is still open.

Two things to check on the drive **[V]**: the manual's source list says "Frequency input" uses
`11.38 Freq in 1 actual value`, while 11.39 is the scaled value. If the reference does not follow
the 11.42-11.45 scaling when watched on the panel (11.38, 11.39 and 28.01 / 22.01), select
`Other` in 28.11 / 22.11 and point it at 11.39 instead. The same goes for 99.04: read it on the
unit before choosing 28.11 or 22.11.

### 6.4 PLC to drive: speed pulse, start/stop and fault (L5, L11, L12) **[O]** route, **[V]** details

Owner decision 2026-12-12: the PLC also talks to the drive over three hardwired signals. The
RS-485 Modbus link from the HMI (§5, L4) **stays**; these wires are an extra path, not a
replacement.

```
   CP2E-N30DT1-D (sourcing / PNP, 24 V)                 ACS560 control terminals
   -----------------------------------                  ------------------------
   output top row `00`  (CIO 100.00 pulse train, SPED; not PWM) -->  17  DI5   frequency input, 0-16 kHz   (speed)
   output top row `02`  (CIO 100.02)  ------------->    13  DI1   Stop (0) / Start (1), 20.03 (start/stop)
   input bottom row `10` (CIO 0.10)  <--[ RO3 ]----    25-27 RO3  Fault (-1)                   (fault)
   panel +24 V --> output `COM(+)` serving `00`            (power for the pulse output)
   panel +24 V --> output `COM(+)` serving `02`            (power for the start/stop output)
   panel 0 V   --> input `COM`                             (common for input `10`)
   panel 0 V -------------------------------------->    11  DGND (and 12 DCOM)                  (common)
   panel +24 V ------------------------------------>    25  RO3C common      (feeds the fault contact; 27 RO3B is the normally open contact to input `10`, A/B naming [V])
```

| Signal | PLC side | Drive side | Notes |
|---|---|---|---|
| Speed | CIO 100.00, pulse output (the PLC `SPED` / `PLS2` instruction, frequency 1 Hz-100 kHz) | DI5, terminal 17, set as **frequency input** (group 11) | Keep the pulse frequency at 16 kHz or below, the DI5 limit. The pulse frequency maps linearly to the speed reference through the group 11 scaling parameters (minimum and maximum input frequency and the reference values they stand for). The mapping from `motor_min_rpm` / `motor_max_rpm` to Hz to pulse frequency is not defined yet (§8 item 19). Default DI5 function is ramp selection, so that function must be removed. |
| Start / stop | One PLC transistor output, **CIO 100.02** (chosen 2026-12-12: the first output after the pulse outputs 100.00 and 100.01, which stay with the pulse; 101.00 and 101.01 are also pulse-capable, so they are kept clear; confirm 100.02 is unused in the PLC program **[V]**) | DI1, terminal 13, parameter 20.03 (Ext1 start/stop source), default function Stop (0) / Start (1) | Output ON = Start, OFF = Stop. A PLC that powers down or an output that fails reads as Stop, which is the safe direction for the drive but not for the process. There is no switch in this wire (owner, 2026-12-12, §6.1): the PLC output alone starts and stops the drive, and the hardwired E-stop (§6.2) is the only way to stop it without the PLC. |
| Fault | RO3 relay contact of the drive, terminals 25-27, default function Fault (-1), to PLC digital input **CIO 0.10** (chosen 2026-12-12: inputs 0.00-0.07 are the high-speed counter and interrupt inputs, so a plain input above them is used; confirm 0.10 is unused in the PLC program **[V]**) | PLC input, 24 V DC | The `(-1)` means inverted: the relay is **energised while the drive is healthy** and drops out on a fault **and when the drive loses power**, so a dead drive and a broken wire both read as a fault. Use the contact that is closed while healthy (normally open, closed when the relay is energised) and read PLC input ON = healthy. Terminal order within 25-27 (NC, COM, NO) **[V]**: read the printed labels on the drive. Contact rating is 250 V AC or 30 V DC, 2 A **[V]**, ample for a PLC input. |

Wiring rules:

- A sourcing (PNP) output drives the drive's digital input only if the drive's DI common (DCOM,
  terminal 12) is tied to the drive's DGND (11), as at the factory, **and** the PLC output
  supply's 0 V is joined to DGND, so that both sides share one 0 V reference. The PLC output only
  switches the +24 V that is fed into its `COM(+)`: with no supply on `COM(+)` nothing comes out of
  the output terminal (§6.5).
- Use shielded twisted pair for the pulse wire (a 16 kHz signal), shield terminated at one end
  only, and keep it away from the motor cable.
- Keep the pulse and start wires short and in the same panel as the drive if possible.
- Neither the pulse nor the start signal is a safety function. The E-stop stays on STO (§6.2).

Parameters to set on the drive **[V]** (numbers are the ACS560 defaults, confirm in the
firmware manual before use):

| Parameter | Setting |
|---|---|
| 20.03 and the group 20 start/stop logic | DI1 as the start/stop source (already the default) |
| Group 11, DI5 and its scaling | 11.21, 11.42-11.45: full list and values in §6.3 |
| 22.11 / 28.11 (see §6.3 for which one) | Which source is the speed reference: the DI5 frequency input or the Modbus reference from the HMI. Only one source may be live at a time, or the drive must switch between two with Ext1 / Ext2 (§8 item 24). |
| Group 10 | RO3 stays as Fault (-1) |

### 6.5 CP2E-N30DT1-D terminals and commons **[M]** (W613 sections 3-1-2 and 3-1-3, appendix A-2-1)

Terminal names as printed on the unit (a PDF page view of the manual figures, not a photo of the unit):

| Block | Top row, left to right | Bottom row, left to right |
|---|---|---|
| Inputs (DC power) | `+` `-` `COM` `01` `03` `05` `07` `09` `11` `01` `03` `05` | `NC`, ground symbol, `00` `02` `04` `06` `08` `10` `00` `02` `04`, `NC` |
| | the first six odd numbers belong to CIO 0 (0.01 ... 0.11), the last three to CIO 1 | CIO 0 holds 0.00 ... 0.10 on the even terminals, CIO 1 holds 1.00, 1.02, 1.04 |
| Outputs | `NC` `00` `01` `02` `04` `05` `07` then CIO 101: `00` `02` | `NC` `COM` `COM` `COM` `03` `COM` `06` then `COM` `01` `03` |

- Output numbering: CIO 100 is `00` ... `07` (top row `00 01 02 04 05 07`, bottom row `03` and `06`), CIO 101 is `00` ... `03`.
- **CIO 0.10 is the bottom-row input terminal `10`. CIO 100.02 is the top-row output terminal `02`.**
- `+` and `-` on the input block are the PLC's own 24 V DC power terminals, not a supply for field devices. The DC N-type has no service 24 V output, so a panel 24 V supply is needed.

**Input common.** All 18 inputs share the single `COM` on the input block. The manual's sensor
examples allow both polarities: `COM` to 0 V for a PNP-style signal (positive on the input), or
`COM` to +24 V for an NPN-style signal. Chosen here: `COM` to the panel 0 V, so the drive's
fault contact feeds +24 V to the input terminal. Input data: 24 V DC, about 5 mA per normal input
(0.10 is a normal input), ON at 14.4 V min, OFF at 5 V max.

**Output commons.** The unit has five `COM` terminals in the bottom row, drawn as separate
commons that are not joined inside. On the sourcing DT1 model each one is `COM(+)`: **+24 V is fed into
the `COM` that serves the output**, and the output terminal then switches that voltage to the load.
From the manual's figure, the first `COM` serves `00`, the second serves `01`, and the third serves
`02` and `03` **[V]** (the figure is a drawing; confirm on the unit with a continuity check or the
printed marks, and find out which `COM` serves the CIO 101 outputs). Output data: 4.5 to 30 V DC,
0.3 A per output, 0.9 A per common, residual voltage 1.5 V max.

**Wiring for this design**

| Signal | PLC terminal | Other end |
|---|---|---|
| Start/stop | output `02` (CIO 100.02) | ACS560 X2 terminal 13 (DI1) |
| Pulse | output `00` (CIO 100.00), shielded pair | ACS560 X2 terminal 17 (DI5) |
| Output power | panel +24 V into the `COM` serving `00` and the `COM` serving `02` | panel 0 V to ACS560 X2 terminal 11 (DGND) |
| Drive fault | input `10` (CIO 0.10) | panel +24 V through the RO3 contact (terminals 25-27, closed while healthy), input `COM` to panel 0 V |

An alternative for the +24 V is the drive's own auxiliary 24 V (X2 terminal 10, 250 mA max), which is already
referenced to DGND. Use one source only, the panel supply or the drive supply, and do not join
the two.

---

## 7. Power and the Pi

| Device | Supply | Source |
|---|---|---|
| CP2E-N30DT1-D | 24 V DC (`-D` model) | **[M]** |
| CP1W-AD041 | from the CPU bus: 5 V DC 100 mA, 24 V DC 90 mA | **[M]** |
| Weintek cMT3072XH2 | 24 V DC ±20 %, 820 mA, start-up peak up to 2 A | **[M]** |
| Selec PID500-U-C-1 | 90-270 V AC/DC, 5 VA max (6 VA on the label); not from the 24 V supply | **[M]** |
| Pressure transmitters | **[V]** | - |
| ACS560 control | internal; its +24 V output is 250 mA max. External 24 V input exists on frames R6-R8 only, so not on this R1 drive | **[M]** |
| Raspberry Pi 5 CM | carrier board with a 24 V DC input | **[P]** |

- Weintek: do not power the HMI from the same supply as inductive DC loads or controller input
  circuits (installation guide).
- Omron: with voltage inputs sharing one supply, an open wire puts roughly 1/3 to 1/2 of
  another channel's voltage on the broken input. Use separate supplies or isolators.
- The Pi's carrier board needs Ethernet, 24 V input, RTC with battery, hardware watchdog, DIN
  rail mounting, eMMC or NVMe and a display output (`hardware-overview.md` §11.5). No ADC and
  no RS-485.

---

## 8. Pitfalls found in the review

**Sensor fault detection**

1. A failed Pt100 is **not** caught by the `8000` check. The PID500 then drives the level set in
   `S.ERR` (manual p.23: High gives 20 mA, which the AD041 reads as about 6000 counts, the top of
   the 0...250 °C span; Low gives the low end, about 4 mA **[V]**), so the PLC sees a plausible
   temperature. Mitigation: set `A-HI` well above the highest real gas temperature so a High
   fault reads above any normal value, and add a band check on the temperature counts. Loss of
   the PID500's mains gives 0 mA, which is below 3.2 mA and so does give the `8000` code. A
   sensor-break relay (§3.5) would give an explicit flag **[V]**.
2. Open-circuit detection exists **only on the 1-5 V and 4-20 mA ranges** (W471). On 0-10 V a
   broken wire reads near 0 V, or a ghost value when supplies are shared. `hardware-overview.md`
   §12.2 says otherwise and is wrong. T is now on 4-20 mA (PID500 output), so a
   broken signal wire is detected (reads 0 mA, code `8000`).
3. The AD041 reports `0000` for two scans plus about 50 ms after power-up, and converts nothing
   until the range codes are written (first-cycle flag A200.11).
4. Negative counts are normal: -300...-1 arrive as FED4...FFFF hex and must be sign-converted.

**Flow calculation**

5. `calc_pv` raises on ordinary inputs: P1 = 0 (division by zero), P2/P1 above 1 or negative
   (square root of a negative number). `KilnPLC.read_all` does not catch it.
6. If the gauge pressures go negative (the nozzle is on the fan's discharge side, so this is natural draft or low rpm),
   with P2 the more negative, giving a ratio above 1. The `__main__` example uses positive values
   (143.24 and 103). The real sign convention must be known before the fallback table is built.
7. `calculation.py`'s `__main__` example and `config.py`'s defaults disagree (`a2` 0.6096
   against 0.6096², different `z` and `r`, and T = 408 against a 0-250 range). Decide which is
   the legacy system before writing golden tests.

**Fallback table**

8. A 2-D table is not needed. `T` is a plain multiplier inside the square root, so
   `Q = g(T) × h(P2/P1)`: two 1-D tables and one floating-point multiply. The CP2E has
   `APR(069)` for 1-D line-segment tables with floating-point data (W483); it holds the end
   value outside the table instead of extrapolating. W483 has no square-root instruction, so
   the reason for the Pi stands.
9. The Pi's flow is a 60-sample average and the table's is not, and `PIDAT` does no bumpless
   transfer, so switching between the two sources will step the PID input.
10. DM, Holding and Counter areas are kept in non-volatile RAM without a battery (W614), so a
    table in DM survives a power cut. Only the clock needs the battery.

**Pi-to-PLC link**

11. The `fins` library (1.0.5, installed) negotiates node addresses itself, so the
    `dest_node_address = 1` and `src_node_address = 25` config defaults are unused. Node 1 is
    also what the HMI's IP would map to.
12. The same library exposes `change_to_program_mode`, `change_to_run_mode` and program-area
    writes. The Pi code must call only `memory_area_read` and `memory_area_write`.
13. After `connect()` the library's socket has no timeout, so a silent link blocks the scan
    thread forever. Set a socket timeout.
14. The heartbeat must be incremented in the same pass that read the counts, calculated the
    flow and wrote it successfully. A heartbeat from a separate thread would keep a stale
    flow looking healthy.
15. A 32-bit float occupies two words with the low word at the lower address; the library has
    `reverse_word_order` for this.
16. The log-only phase needs no PLC program change: the Pi can read CIO 2-4 directly.

**Drive path**

17. Slide 5 shows the PLC already sending speed to the drive directly. Decision 12 moves the
    reference onto the HMI, which puts HMI reboots and project downloads inside the control
    loop. Alternatives that keep the HMI out: keep the existing signal, or fit a serial option
    board (CP1W-CIF11/12 or CP2W-CIFD) and use the PLC's Modbus-RTU Easy Master. Worth a
    decision before Phase 4.
18. Drive defaults work against the fail-safe plan (§5.2): comms loss trips the drive, and a
    read-only master does not keep the link alive.
19. The standard macro is scalar control with a **frequency** reference in Hz. The project
    talks in RPM (`motor_max_rpm` = 450). The RPM-to-Hz conversion, and whether 450 is fan or
    motor speed, is not written down anywhere.
20. The E-stop may not act on the drive at all if the STO jumpers are still fitted (§6.2).

**Hardware identity**

21. HMI model: deck says cMT3072XH, repo datasheet is cMT3072XH2 (§5.1).
22. The AD041 has no isolation between channels, and the PID500's input-to-output isolation is not stated in its manual. A
    grounded RTD sheath can still create a ground loop through the analog commons.

**PLC to drive signals (added 2026-12-12, §6.4)**

23. **Resolved 2026-12-12 (owner):** DI1 has one driver, the PLC start/stop output. No hardwired
    start/stop switch is fitted and the old direct Run/Stop switch from X2:10 is removed. The only
    hardwired stop is the E-stop on STO (§6.2).
24. Two speed sources now exist: the DI5 pulse from the PLC and the Modbus reference from the
    HMI (item 17, decision 12). The drive follows one reference source at a time (22.11, or
    Ext1 / Ext2 with a selector), so if both are live the drive needs a rule for which wins and
    the drive must not trip when the unused source goes quiet (`58.14`). Decide and document.
25. The pulse frequency is not an RPM. A conversion chain from `motor_min_rpm` / `motor_max_rpm`
    through Hz (item 19) to pulse frequency (16 kHz at most) needs one agreed table, with the
    PLC pulse frequency and the drive's group 11 scaling set from the same numbers.
26. A PLC stop or power-down turns the pulse and start outputs off. The drive then stops (DI1
    low) or ramps to the minimum reference. The process side needs to accept that, or the
    fallback must be a fixed safe speed (`hardware-overview.md` §10.5).
27. The N30DT1-D outputs source current: the `COM` terminals are `COM(+)` and need +24 V from outside.
    Without it the start and pulse outputs stay dead even though the program turns them on
    (W613 section 3-1-3; §6.5). The DC-powered N-type also has no 24 V service output.

---

## 9. Site verification checklist

Sensors and analog unit
- [x] P1 and P2 transmitter make, model, range, output signal and supply: GEMS 5266250LBHT1C, ±250 Pa, 24 V DC, 4-20 mA (owner, 2026-12-02; datasheet still to be read).
- [ ] GEMS datasheet: 2-wire or more, minimum supply voltage, whether 12 mA is zero pressure, model suffix meaning, fault current.
- [ ] Which AD041 channel carries which signal; link fitted between V IN and I IN on current inputs (P1 on IN1, P2 on IN2, T on IN3, §3.4).
- [ ] Range codes written to CIO 102 / 103 in the PLC program; averaging on or off. Input 3 is `10` (4-20 mA) with the PID500.
- [ ] Position of the AD041 in the expansion chain (confirms CIO 2-4).
- [ ] PID500-U-C-1 (§3.5): confirm terminals 8/9 with a meter, set input type PT100 + DIP switch, main output Relay 2 and `4-20`, `A-LO` / `A-HI`, `S.ERR`; check 4 mA / 20 mA at the AD041 against a known temperature; mains feed and fuse in the probe panel; Pt100 is Pt100 and not Pt1000.
- [ ] Field cabling: run length per loop, cable and jacket type chosen, shield terminated at the panel only.
- [ ] Sign of P1 and P2 in normal running (positive or suction), with typical values.

PLC
- [ ] CX-Programmer project (`.cxp`): DM map, PIDAT words, scaling, how `min_RPM` is chosen.
- [ ] PLC Setup: FINS node address, FINS/TCP connection settings, IP of the built-in port.
- [ ] PORT B free; cable route to the Pi.
- [ ] Network separation (`network-and-control-decisions.md`): second Ethernet port on the Pi, company-side address, HMI LAN1 stays on the company LAN or not, how the PLC is maintained, company IT rules, PLC program password and RUN mode.
- [ ] Which output carries the speed signal today and what it is wired to (§6.3).
- [ ] CIO 100.02 (output terminal `02`) and CIO 0.10 (input terminal `10`) confirmed unused in the PLC program (§6.4); panel 0 V joined to drive DGND.
- [ ] Which `COM(+)` terminals serve `00` and `02` (and the CIO 101 outputs), checked on the real unit (§6.5); +24 V fed into them from one supply only.
- [ ] Panel 24 V supply for the PLC `COM(+)` terminals, the sensor loops and the fault contact: capacity and who owns it.
- [ ] PLC program: pulse train on CIO 100.00 (`SPED` or `ACC`, continuous mode, 16 kHz cap; `PWM(891)` is **not** possible on 100.00, only on 100.01), start/stop output, fault input handling.
- [ ] Serial option boards fitted, if any.

HMI
- [ ] Nameplate: cMT3072XH or XH2; OS and EasyBuilder Pro version.
- [ ] Weintek project (`.cmtp`): Modbus settings for COM2, what is read and written on the drive.
- [ ] Termination at the HMI end of the RS-485 cable.
- [ ] HMI screen has a stop button that turns off the PLC start/stop output (CIO 100.02); there is no hardwired start/stop switch, so this and the E-stop are the only ways to stop the fan (§6.1).

Drive
- [ ] Parameter backup (macro, groups 11, 20, 22, 28, 46, 58).
- [ ] S100 position.
- [ ] STO terminals: jumpers or E-stop contacts; terminal labels as printed on the drive.
- [ ] What is on DI1, DI5 and AI1.
- [ ] DI5 set as frequency input (group 11), scaling to the speed reference, ramp-selection function removed; RO3 still Fault (-1), and its terminal order as printed on the drive (§6.4).
- [x] DI1: PLC start/stop output only, no start/stop switch, old direct Run/Stop switch removed (owner, 2026-12-12, §6.1).
- [ ] Which speed source wins, pulse or Modbus (§8 item 24).
- [ ] Motor nameplate (poles, rated speed) and any belt or gear ratio to the fan.

Pi
- [ ] Network choice: PLC link only, or a second interface on the plant LAN.
- [ ] Carrier board chosen; 24 V supply capacity for the added load.

---

## 10. Draft Pi-to-PLC memory map **[P]**

> **Superseded 2026-12-09** by `project/plc-memory-map.md`, written for the decision that the
> PID runs on the Pi with the PLC PID as fallback. The draft below is kept as history.

Addresses are placeholders until the PLC project shows which DM words are free. The layout is
what matters: one contiguous block written by the Pi, one read by the Pi, so each scan is one
FINS write and one or two FINS reads.

Written by the Pi (one block):

| Offset | Type | Content |
|---|---|---|
| +0 | UINT | Heartbeat counter, +1 after each successful read, calculate, write pass |
| +1, +2 | REAL | Flow `q` from `calc_pv` (low word first) |
| +3, +4 | REAL | Averaged flow `q_avg` |
| +5 | WORD | Pi status bits: flow valid, calculation error, config reloaded |

Read by the Pi:

| Source | Type | Content |
|---|---|---|
| CIO 2...4 | INT ×3 | Raw counts P1, P2, T (signed; 8000 = open circuit) |
| block B +0 | UINT | Demanded RPM (PID or manual output after the selector) |
| block B +1 | WORD | PLC status: flow source in use (Pi / table), mode (PID / MAN / min), sensor alarm bits |
| block B +2, +3 | REAL | Flow value the PID is actually using |
| block B +4 | WORD | Drive status word, copied in by the HMI |
| block B +5 | UINT | Setpoint in PLC units |

PLC-side rules to give the PLC programmer: declare the Pi dead when the heartbeat has not
changed for the agreed timeout; return to the Pi only after several consecutive changes;
range-check the flow before using it; hold the fallback tables in DM.

---

## 11. Reference documents

In `project/reference-docs/`. Files marked *new* were downloaded on 2026-11-16.

| File | Content | Source |
|---|---|---|
| `w613_cp2e_hardware_users_manual_en.pdf` *new* | CP2E hardware manual W613-E1-03 (326 p) | files.omron.eu |
| `w614_cp2e_software_users_manual_en.pdf` *new* | CP2E software manual W614-E1-03 (578 p): Ethernet, FINS, PLC Setup, memory | files.omron.eu |
| `w342_fins_commands_reference.pdf` *new* | Omron communications commands reference W342-E1-15 (FINS command set) | farnell.com copy |
| `p150_cp1e_to_cp2e_replacement_guide_en.pdf` *new* | CP1E to CP2E replacement guide P150-E1-02 | files.omron.eu |
| `ACS560_firmware_manual_IGPKA216x_en.pdf` *new* | ACS560 standard control program firmware manual (526 p): parameters, embedded fieldbus | library.e.abb.com |
| `ACS560_hardware_manual_3AXD50000044998_en.pdf` *new* | ACS560 hardware manual (216 p, 83 MB): terminals, STO, ratings | search.abb.com |
| `cMT3072XH_datasheet_wachendorff.pdf` *new* | Product sheet for the older cMT3072XH (distributor edition) | wachendorff-prozesstechnik.de |
| `w483_cp1e_cp2e_cpu_unit_instructions_reference_manual_en.pdf` | CP1E/CP2E instruction reference | owner's Drive |
| `CP1W-AD_DA_MAD_TS_DRT_SRT Pages from W471-E1-04.pdf` | CP1W analog unit pages | owner's Drive |
| `cMT3072XH2_Datasheet_ENG_20240619.pdf`, `GMEC72X2N_cMT3072X2_XH2_Installation_20240619.pdf` | Weintek XH2 datasheet and installation sheet | owner's Drive |
| `HMI PLC Connection Guide OMRON_CJ_CS_CP_Ethernet_FINS_TCP.pdf` | Weintek to Omron FINS/TCP setup | owner's Drive |
| `Chapter-43-JS-Object-and-JS-Library-UserManual-eng.pdf` | Weintek JS object chapter | owner's Drive |
| `PID500-U_Operating_Manual.pdf` | Selec PID500-U operating instructions (terminals p.9, input wiring p.10, output wiring p.12, retransmission parameters p.23-26) | `docs/` |
| `PID500-T-2-0-01-Instruction Manual.pdf` | Selec PID500-T instruction manual (a related variant; the -U manual is the one for this model) | `docs/` |
| `manual_txrail_usb_transmitter_4-20ma_v20x_g_en.pdf` | Novus TxRail-USB manual; **no longer used (2026-12-19)**, kept for history | owner's Drive, `docs/Kiln CS Fan PID/` |

Not found online: the ACS560 quick installation guide as an official download (the hardware
and firmware manuals cover its content), an official Weintek datasheet for the discontinued
cMT3072XH, and anything for the pressure transmitters, whose model is unknown.

The new manuals were searched for the specific facts cited above. They were not read cover to
cover.
