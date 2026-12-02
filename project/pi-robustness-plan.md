# Pi Robustness Plan

Written 2026-12-03 after the owner asked for ways to make the Raspberry Pi system very robust:
24 hours a day, negligible downtime, able to keep its OS and libraries up to date and restart
on its own. The kiln is attended 24 hours a day, but the owner does not want to rely on that
fully. Everything here is **proposed**; nothing is built and the items marked **[V]** are
unverified claims to check against a manual before use.

Related: `project/network-and-control-decisions.md` (network, PID on the Pi, fallback),
`project/hardware-overview.md` §10.5 (fail-safe plan), §11.5 (CM5 carrier board).

## 1. Principle

The fan must never depend on the Pi staying up. The architecture already ensures that: the
PLC watches a Pi heartbeat and falls back, and run/stop and E-stop are hardwired (the Pi never
stops the fan). So "robust" means three things:

1. **Recover fast** when the Pi stops or hangs.
2. **Degrade safely** while it is down.
3. **Never break itself during an update.**

With a single Pi, every update that needs a reboot is a short control gap (about 60-90 s for
a CM5 boot **[V]**) with the PLC on its fallback. Zero downtime needs two Pis (tier 2 below).

## 2. Ideas by area

### 2.1 Hardware

| Idea | Why |
|---|---|
| Industrial eMMC or NVMe with good write endurance, no consumer SD card | the database is written continuously for years |
| 24 V input through a supply with hold-up (supercapacitor or small UPS stage), plus surge protection | a short brownout or power cut must not corrupt the filesystem |
| CM5 hardware watchdog enabled (bcm2835 watchdog, timeouts up to about 15 s **[V]**) | a hung Pi reboots itself |
| RTC with battery | correct time after a power cut and without NTP |
| Fanless industrial enclosure, temperature monitoring, log throttling events (`vcgencmd get_throttled`) | heat is the usual slow killer |
| Second Ethernet port (already needed, `network-and-control-decisions.md` D1) | gateway design |

### 2.2 Storage and data

- **Read-only root filesystem with an overlay** (Raspberry Pi OS has an "Overlay File System"
  option in `raspi-config` **[V]**). A power cut cannot damage the OS. Only a separate data
  partition is writable.
- **SQLite:** keep WAL mode, run `PRAGMA integrity_check` periodically, prune old `kiln_data`
  rows so the disk never fills, and back up `data.db` and `config.db` with the SQLite backup
  command to a second location on a schedule.
- **Logs** kept in memory (volatile journal) and forwarded off the device.
- If the database is full or unwritable, control must continue and the writer must raise an
  alarm (the existing bounded queue already drops the oldest items).

### 2.3 Software

- **systemd services** with `Restart=always` and start-limit settings, `fan-ctrl` and the
  dashboard as separate services. A dashboard crash must never touch control.
- **Watchdog fed from inside the control loop** with `WatchdogSec` and `sd_notify`, and only
  after a full successful PID pass. A hung process whose heartbeat thread keeps running is
  then still caught. The same rule applies to the PLC heartbeat (it is already a TODO that the
  heartbeat is incremented only after a successful pass).
- **Resource limits** (`MemoryMax`, CPU priority) so the dashboard can never starve `fan-ctrl`.
- **Defence in depth on speed:** the PLC applies its own minimum, maximum and rate-of-change
  limit to the RPM the Pi writes, in addition to the clamps in `FanDrive`. A Pi bug then cannot
  command a wild speed.
- **Two-way heartbeat:** the PLC also writes a counter the Pi reads, so the Pi knows the PLC
  is alive and can set its own safe state.
- **Pin all libraries** with a lock file (the planned move to `uv`), hashes included.
- Timeouts on every network call (the FINS socket has none today, see Known Technical Debt).
- "Last known good" configuration kept when a new `config.db` value fails validation.

### 2.4 Updates without surprises

| What | Policy |
|---|---|
| OS security patches | automatic (`unattended-upgrades` limited to the security origin) |
| Application libraries (Flask, matplotlib, fins, others) | **no** automatic update. Test the new set on the dev machine with `pytest` and the simulation drills, then release a tagged version and deploy it |
| Kernel and firmware | no automatic reboot. One maintenance window per week (owner to confirm, question R1), reboot only if one is required and only if the system is healthy |
| Planned reboot | the Pi first sets a "maintenance" flag so the PLC holds the last RPM and the HMI shows an informational message, not an alarm |
| Atomic update with rollback | A/B partitions: the Pi bootloader supports a try-boot mechanism **[V]**, and tools such as RAUC or Mender automate it. A failed update boots the old system by itself |

### 2.5 Monitoring and alarms

- Watch Pi temperature, throttling, free disk, memory, queue depth and scan jitter.
- Turn any problem into an HMI alarm bit through the PLC, so the operators see it. The kiln is
  attended 24 hours a day but not relied on, so the Pi-failure alarm must be loud: HMI popup
  plus an audible signal.
- A second path from the company LAN (email or a phone message) for problems the HMI cannot show.

### 2.6 Redundancy tiers

| Tier | What | Downtime on a Pi failure | Complexity |
|---|---|---|---|
| 0 | Single Pi plus PLC fallback (baseline, as designed) | fallback until repair | none |
| 1 | **Cold spare:** a second CM5 with an identical flashed image and the config restored from backup; swap in about 5-10 min | minutes, needs an operator | low |
| 2 | **Hot standby:** two Pis with leader election through the PLC | seconds | high; breaks the rule "one control path per signal" and risks two Pis writing at once |

Recommendation: tier 1 now. Tier 2 only if tier 1 proves too slow.

### 2.6a Configuration as code

Keep the Pi image build and settings in the repo (a documented procedure or an Ansible/YAML
playbook), so a replacement Pi is built the same way as the first. Keep a "golden image"
backup and a written runbook for the swap.

### 2.7 Failure drills (to run in Phase 1 on the dev machine and Phase 3 on site)

Pull the power; kill `fan-ctrl`; hang `fan-ctrl` while the heartbeat thread keeps running;
fill the data disk; unplug the control-side network; unplug the company-side network
(control must not care); corrupt `config.db`; run a planned reboot and check the PLC holds the
last RPM. The simulation in `sim/` can quantify how far the flow drifts during a 2-minute and
a 10-minute hold-last-RPM, so the timeouts are set from numbers.

## 3. Open questions (owner will answer later)

| # | Question | Status |
|---|---|---|
| R1 | Is a 60-90 s control gap once a week acceptable for a planned reboot, or reboot only on demand? | **open** |
| R2 | Is a cold spare Pi (tier 1) acceptable, or look at hot standby (tier 2)? | **open** |
| R3 | Where can the Pi back up its databases (company file server or other)? | **open** |
| R4 | May the simulation be used to measure hold-last-RPM drift and set the timeouts? | **open** |

## 4. Dev machine versus hardware

- **Dev machine:** the watchdog feed rule and failure drills against `sim/`, the update
  policy and lock-file release process, SQLite backup/prune scripts, PLC-side clamp logic in a
  simulated PLC.
- **Hardware only:** the real hardware watchdog, hold-up supply, read-only overlay and A/B boot
  on the CM5, power-cut drills, boot time, real PLC clamp and heartbeat behaviour.
