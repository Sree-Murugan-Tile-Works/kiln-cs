# Network and Control Decisions

Written 2026-12-03 from the owner discussion of 2026-12-02 and 2026-12-03. It records three
topics, what was considered, what was chosen and why, and every question that was asked,
including the ones not yet answered. Nothing here has been built or checked on site.

| Tag | Meaning |
|---|---|
| **decided** | Agreed with the owner in conversation |
| **proposed** | Suggested by Claude, owner has not confirmed |
| **open** | A question or value still needed |
| **[V]** | Unverified claim: check a manual, a datasheet or the site |

| # | Topic | Status |
|---|---|---|
| D1 | Network security: Pi reachable from the company LAN, PLC not (Idea 3, Pi as gateway) | **decided** 2026-12-03 |
| D2 | PID control moves back to the Pi; when the Pi fails the PLC PID runs on a lookup-table flow | **decided** 2026-12-09 (details and questions still open, see D2.7) |
| D3 | Sensors move to the process, all four loops 4-20 mA, shielded twisted pair | **decided** 2026-12-02, details in `connection-diagram.md` §3.4-§3.6 |

Related files: `project/hardware-overview.md` §10 (architecture), `project/connection-diagram.md`
(wiring and addresses), `TODO.md`.

---

## D1. Network security

### D1.1 Goal and reasons

The owner wants the Raspberry Pi reachable from the rest of the company LAN (dashboard, remote
access). The PLC, which is wired to the field devices, must **not** be reachable from the
company LAN and must sit on its own separate network. The reason is security.

Why the PLC in particular needs this (facts from the repo docs):

- FINS/TCP, the protocol the Pi uses to talk to the PLC, has no login. Anyone who can open
  TCP port 9600 can read and write PLC memory.
- The `fins` library the Pi uses also exposes PLC stop and program-write calls (`CLAUDE.md`
  Known Technical Debt). The Pi code must never call them, but a network attacker could.
- The Weintek driver switches the PLC from RUN to MONITOR mode on initialisation
  (`connection-diagram.md` §4), so the PLC's operating mode is already touched over the network.

### D1.2 Today, for reference

```
 company LAN 192.168.16.x
        |
        | LAN1 192.168.16.19
   +----+-----+  LAN2 192.168.100.1   +---------+   PORT B (planned)   +--------+
   |   HMI    |-----------------------|  PLC    |----------------------|   Pi   |
   +----+-----+  (private link)       | .100.7  |                      | .100.20|
        | RS-485 Modbus               +----+----+                      +--------+
      ACS560 drive                       sensors
```

The Pi was planned to sit on the PLC's private network. Only the HMI's LAN1 touches the
company LAN. As planned, putting the Pi on the company LAN would expose the PLC through it.

### D1.3 Idea 1: PLC behind the HMI, switch in front

Owner's description: connect the PLC to one port of the HMI, the other HMI port to a switch,
and connect the switch to the Pi and to the company uplink.

```
   company LAN (uplink)
        |
   +----+--------------------+
   |        SWITCH           |
   +--+---------------+------+
      | LAN1          | Ethernet
   +--+------+     +--+-----+
   |  HMI    |     |   Pi   |   reachable from the company
   +--+------+     +--------+
      | LAN2  (private link 192.168.100.x)
   +--+------+
   |  PLC    |   not reachable from outside
   +---------+
```

- Isolation: good, the PLC is hidden behind the HMI.
- Problem: the Pi needs to read counts from the PLC and write flow, RPM and heartbeat to it.
  That needs the HMI to forward traffic from LAN1 to LAN2. A Weintek cMT is not known to route
  or bridge between its two LAN ports **[V]**, check the cMT manual.
- If it does not route, the Pi must talk to the HMI instead (for example Modbus TCP if the
  cMT can act as a server **[V]**) and the HMI copies values to and from the PLC. That adds HMI
  programming, delay, and a new Pi-side protocol in place of FINS.
- The HMI stays the only bridge into the control network, and stays exposed to the company LAN.

### D1.4 Idea 2: one managed switch with two VLANs

Owner's description: a firewall or a virtual LAN inside the switch, with the two HMI ports used
to communicate with each other. Claude's reading (to be confirmed by the owner):

```
   company LAN (uplink)
        |
   +----+-------------------------------------------+
   |  MANAGED SWITCH (802.1Q VLANs)                 |
   |  VLAN 16 (company)        VLAN 100 (control)   |
   |  uplink, Pi, HMI LAN1     HMI LAN2, PLC        |
   +----+------+------+---------+--------+----------+
      uplink   Pi   HMI LAN1  HMI LAN2   PLC
                       \_______/
                 the HMI is the only link between the VLANs
```

- Needs a managed (VLAN-capable) switch. An unmanaged switch cannot do it.
- Same Pi-to-PLC problem as Idea 1: the Pi is in VLAN 16 and the PLC in VLAN 100 with no
  route between them, unless the Pi also joins VLAN 100 (then it is dual-homed anyway).
- A VLAN is software separation inside one box. A misconfigured port or a compromised switch
  breaks the isolation. Separate cables are stronger for a plant control network.
- The switch becomes a single point of failure for both networks.

### D1.5 Idea 3 (chosen): the Pi is the only gateway, no VLAN

```
   company LAN 192.168.16.x
        |
        | Pi port 1 (company side)
   +----+-----+
   |   Pi     |   firewall on the Pi: IP forwarding off, see D1.7
   +----+-----+
        | Pi port 2 (control side), 192.168.100.20
        |
   control network 192.168.100.0/24 (physically separate)
        |
        +-----------+------------------+
                    |                  |
              PLC PORT B          HMI LAN2 192.168.100.1
              192.168.100.7  (HMI to PLC PORT A, or both via a small unmanaged switch)
```

- The PLC and the HMI's LAN2 form a private control network that has no cable to the company
  LAN. Nothing on the company side can open a connection to the PLC except through the Pi.
- The CP2E-N30 has two Ethernet ports with a built-in switch (W613, `connection-diagram.md`
  §4), so the HMI on PORT A and the Pi on PORT B can share the control network with no extra
  switch. If cable routes need a separate switch, a small unmanaged one is enough.
- The Pi keeps its FINS/TCP link to the PLC unchanged, so `fan-ctrl/plc.py` needs no protocol
  change and the HMI needs no relay programming.
- Needs a second Ethernet port on the Pi (D1.8, open).

### D1.6 Comparison and why Idea 3 was chosen

| | Idea 1 | Idea 2 | Idea 3 (chosen) |
|---|---|---|---|
| PLC hidden from the company LAN | yes | yes, by VLAN configuration | yes, by separate cabling |
| Pi can keep FINS/TCP to the PLC | no, unless the HMI routes **[V]** | no, unless the Pi joins both VLANs | yes |
| Extra hardware | switch | managed switch | second Pi port (and optional small switch) |
| Strength of isolation | physical | logical (software) | physical |
| New single point of failure | HMI as relay | the switch | none new (the Pi was already the supervisor) |
| Extra HMI programming | yes if it relays | no | no |
| Where the exposure sits | HMI and Pi | switch, HMI and Pi | Pi (and the HMI's LAN1 as today) |

Chosen because it is the only one that keeps the Pi's direct FINS link to the PLC, keeps the
isolation physical rather than a switch setting, adds no HMI relay and needs no managed
switch. The cost is that the Pi becomes a deliberate gateway, so it must be hardened (D1.7).

### D1.7 Pi hardening requirements **[P]**

The Pi has one leg on each network, so a compromised Pi could reach the PLC. These rules
shrink that risk and must be in place before the Pi is connected to the company LAN:

1. IP forwarding off (`net.ipv4.ip_forward = 0`); no bridging and no NAT between the two ports.
2. Host firewall (for example nftables): default deny. On the company side, allow only SSH and
   the dashboard port from the company subnet. On the control side, allow only the PLC's FINS
   port (9600) to the PLC address.
3. SSH by key only, no password login; change the temporary `KILNpi` password first
   (`secrets.yaml` is git-ignored).
4. The dashboard needs a login on **every** page once exposed (today only `/config` and
   `/api/config` have Basic Auth, and only if `APP_USER` / `APP_PASS` are set).
   HTTPS through a reverse proxy in front of gunicorn.
5. Keep the dashboard and `fan-ctrl` as separate unprivileged service users.
6. The Pi code never calls the FINS stop or program-write functions.
7. OS updates and time sync use the company side; a patching plan is needed.

### D1.8 Residual risks and open hardware point

- A compromised Pi can still send FINS commands to the PLC, because FINS has no login. The
  Pi firewall and hardening above are the protection; PLC program password protection and a
  fixed RUN mode are further layers (open question Q-N5).
- The HMI's LAN1 stays on the company LAN as today (open question Q3), so the HMI remains an
  exposed device.
- Second Ethernet port: the Raspberry Pi CM5 IO board has one RJ45 **[V]**. A carrier board
  with two ports, or a USB gigabit adapter, is needed. A USB adapter is the weaker choice for a
  24/7 unit. `hardware-overview.md` §11.5 lists the carrier-board requirements; add a second
  Ethernet port to that list.

### D1.9 Address plan **[P]**

| Device | Port | Network | Address |
|---|---|---|---|
| Weintek HMI | LAN1 | company | 192.168.16.19 (today) |
| Weintek HMI | LAN2 | control | 192.168.100.1 (today) |
| Omron CP2E | PORT A / PORT B | control | 192.168.100.7 (today), same address on both ports |
| Pi | port 2 | control | 192.168.100.20 / 255.255.255.0, static, no gateway |
| Pi | port 1 | company | to be assigned by IT, in 192.168.16.x or another range (open Q-N4) |

No default gateway on the control side: the Pi's default route stays on the company side.

---

## D2. PID control back on the Pi (decided 2026-12-09, see D2.7)

The owner proposed moving the PID from the PLC back to the Pi, and asked what happens when the
Pi fails. This reverses decision 8 of the 2026-11-14 log (`hardware-overview.md` §10.7), so it
is marked **proposed** until the owner confirms.

### D2.1 Normal running

```
 sensors --4-20 mA--> PLC (AD041 counts)
                        |  FINS read
                        v
                       Pi:  calc_pv -> flow -> PID -> demanded RPM
                        |  FINS write RPM + heartbeat
                        v
                       PLC (passes the RPM on, watches the heartbeat)
                        |
                        v
                       HMI --RS-485 Modbus--> ACS560 --> fan
 PLC start/stop output -> DI1 (no switch), E-stop -> STO (hardwired, no computer involved)
```

### D2.2 Pi failure

```
 Pi stops -> heartbeat stops -> PLC notices after N seconds
        |
        v
 PLC switches the speed source from "Pi RPM" to the fallback:
   Option A: manual RPM entered on the HMI
   Option B: lookup table
        |
        v
 HMI --Modbus--> ACS560 keeps running at that speed; alarm on the HMI
```

### D2.3 What it gains and costs

Gains:
- The Python PID (`pid.py`, `fan_drive.py`) already exists and is tested; the simulation then
  matches what runs on site; tuning from the dashboard.
- No dependency on the PLC's PIDAT instruction. The open task to obtain the CX-Programmer
  project to learn the PIDAT constants and form goes away.
- The PLC does less: sensor counts, pass-through of RPM, heartbeat watch.

Costs:
- The Pi matters more. Before, a Pi failure only lost the square root and the PLC PID carried on.
  Now a Pi failure means loss of automatic control. This raises the stakes of D1.
- The chain is longer: sensors, PLC, Pi, PLC, HMI, drive. About 1 s per scan is fine for a
  fan this slow, but each link needs an alarm.

### D2.4 Fallback options considered

**Option A, manual RPM on the HMI (recommended first).** Easiest and most dependable, needs no
calculation. Weakness: an operator must act. Bumpless handover proposed: while the Pi is
healthy the PLC copies the Pi's RPM into the HMI's manual field, so on failure the speed holds
at the last good value and does not jump. The speed then stays until the operator changes it.

**Option B, lookup table.** Two meanings, depending on what the table holds:

- *Flow table with the PLC PID as backup* (the 2026-11-14 design, `hardware-overview.md`
  §10.6). More work: the PLC needs its own PID too, a switch between the two PIDs with no step
  (PIDAT has no bumpless transfer), and it brings back the dependency on the PLC PID constants.
- *Open-loop RPM table, setpoint to RPM,* built from logged history. Easy, needs no square
  root and no PID. Approximate, because natural draft changes with the weather. Acceptable
  for some hours, not a replacement for the PID.

Recommendation: build Option A first. Add the open-loop RPM table later only if the kiln can be
unattended during a Pi failure. The owner said the lookup table would be done "depending on
if possible and if easy".

**Owner decision 2026-12-03:** Option A is the first choice; Option B is done second, if
possible. The kiln is attended 24 hours a day but that cannot be relied on fully, so the
Pi-failure alarm must be loud (HMI popup plus an audible signal). The PLC PID is **kept**
(not removed). It may become the base for the flow-table fallback if a flow lookup turns out
to be easier than an open-loop RPM table; that is decided at the next step, after the first
fallback is built. Ways to make the Pi itself more robust are in
`project/pi-robustness-plan.md`.

### D2.5 Link to the network decision

If the network were Idea 1 (PLC behind the HMI) the HMI could receive the Pi's RPM and write
it straight to the drive, leaving the PLC with sensor counts and fallback logic only. With the
chosen Idea 3 the Pi reaches the PLC directly, so the planned chain Pi to PLC to HMI to drive
stays. Which path the RPM takes is open question Q-P4.

### D2.6 What would change if confirmed

`hardware-overview.md` §10.2 (PID owner), §10.4, §10.5, §10.6, §10.9; the Pi-to-PLC memory
map in `connection-diagram.md` §10 (block A would carry the demanded RPM, not the flow);
`.claude/CLAUDE.md` data-flow diagram; and the `fan-ctrl/plc.py` write path, which then
writes RPM and heartbeat, close to the code that exists today. None of these is changed yet.

### D2.7 Owner decision 2026-12-09 (**decided**)

"PID on the Pi first. If the Pi fails, the PLC takes over the PID and the lookup table."

- Normal running: Pi runs `calc_pv` and the PID, writes an RPM request and a heartbeat.
- Pi failure (stale heartbeat): the PLC runs its own PIDAT on the lookup-table flow
  (`hardware-overview.md` §10.6.1). This replaces the fallback order of 2026-12-03 (manual RPM
  on the HMI first, table second) and answers Q-P0 and Q-P5.
- The memory map for this design is `project/plc-memory-map.md`.
- Still open: the takeover step (PIDAT has no bumpless transfer; proposed: keep the PLC PID
  running on table flow all the time), who owns the setpoint (proposed: the Pi), whether the
  kiln is attended during a failure (Q-P2 answers: attended 24 h but not reliable), hold time
  before takeover (Q-P3), and the RPM path (Q-P4).

---

## D3. Sensors moved to the process (summary)

All three sensor loops (P1, P2, T) are 4-20 mA, one shielded twisted pair each,
shield grounded at the panel end only. The pressure sensor is a GEMS 5266250LBHT1C (±250 Pa,
24 V DC, 4-20 mA). The temperature signal now comes from a Selec PID500-U-C-1 with an active 4-20 mA output (the TxRail-USB is no longer used, 2026-12-19). Full wiring, cable
specification, scaling and loop-voltage check: `connection-diagram.md` §3.4-§3.6.

---

## Questions asked and their status

### Network (asked 2026-12-02)

| # | Question | Status |
|---|---|---|
| Q1 | Is the reading of Idea 2 right (one switch, two VLANs, both HMI ports on it)? | moot, Idea 3 chosen |
| Q2 | Must the Pi still talk directly to the PLC, or relay through the HMI? | answered by the choice: direct, over a second Pi port |
| Q3 | May the HMI stay reachable from the company LAN (LAN1 remote access) as today? | **open** |
| Q4 | Is the switch managed (VLAN-capable), which model? | moot, no VLAN needed |
| Q5 | How is the PLC maintained (CX-Programmer)? A laptop plugged into the control network? | **open** |
| Q6 | Who runs the company LAN, any firewall or address rules that affect the Pi? | **open** |

### New from the Idea 3 decision (asked 2026-12-03)

| # | Question | Status |
|---|---|---|
| Q-N1 | Second Ethernet port: carrier board with two ports, or USB gigabit adapter? | **open** |
| Q-N2 | May company users change the setpoint and PID command from the dashboard, or view only? | **open** |
| Q-N3 | HTTPS for the dashboard (reverse proxy), and where do certificates come from? | **open** |
| Q-N4 | Company-side address for the Pi: fixed or DHCP reservation, which range? | **open** |
| Q-N5 | Is the CP2E program password-protected, and is it kept in RUN mode? | **open** |
| Q-N6 | Is the Pi in the same cabinet as the PLC (cable length for the control link)? | **open** |

### PID location and fallback (asked 2026-12-02/03)

| # | Question | Status |
|---|---|---|
| Q-P0 | Is "PID on the Pi" decided, or still under discussion? | answered 2026-12-09: decided, PLC PID plus lookup table as fallback (D2.7) |
| Q-P2 | Is the kiln attended 24 hours a day (decides whether Option A alone is enough)? | answered 2026-12-03: attended 24 h but cannot be relied on fully; Option A first, Option B second if possible |
| Q-P3 | On Pi failure: hold the last RPM, drop to a fixed safe RPM, or hold a few minutes and then go safe? How long may a hold last (sets N and the safe-RPM delay)? | **open** |
| Q-P4 | Does the RPM travel Pi to PLC to HMI to drive, or Pi to HMI to drive? | **open** |
| Q-P5 | What happens to the existing PLC PID: removed, kept as a manual option, or left alone? | answered 2026-12-09: kept, and it becomes the fallback, running on the lookup-table flow (D2.7) |

The owner said on 2026-12-03 that the open questions will be answered later. Until then the
documents treat them as open. Earlier open items (safe RPM value, timeouts, PLC-failure
behaviour, memory map, ACS560 comms-loss values) remain in `hardware-overview.md` §10.10.

---

## Dev machine versus hardware

Per `CLAUDE-COMMON.md` Deployment Model:

- **Verifiable on the dev machine:** the decision text; Pi firewall rules in a test VM or
  container with two virtual interfaces; dashboard login and HTTPS behind a local reverse
  proxy; the PID and fallback logic against the simulation in `sim/`.
- **Needs hardware:** a second Ethernet port on the real CM5 carrier board, the real PLC and
  HMI on the control network, whether the HMI routes between its ports (not needed for Idea 3),
  the company-LAN rules, and the failure drills (unplug the Pi, disconnect RS-485).
