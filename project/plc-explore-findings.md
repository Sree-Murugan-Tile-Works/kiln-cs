# PLC / HMI offline exploration: findings

Date: 2026-12-09. Tools: CX-Programmer 9.81 (exe 9.8.1.7, licence type "Junior"), EasyBuilder Pro V6.10.02.497.
Marks: OBSERVED = seen on screen. NOT FOUND = looked, not there. UNSURE = could not confirm. NOT DONE = blocked or not reached.
Screenshot numbers refer to the `NN_*.png` files in `learning/plc-explore/` (git-ignored, kept on the owner's machine only).

## SUMMARY

**Works offline**
- A new CP2E project (CPU type E) opens, compiles and shows PLC Setup, the Memory window, the instruction dialog and the instruction help.
- Function Blocks accept **Structured Text** (ST). A small ST function block compiled with 0 errors (shot 05).
- EasyBuilder Pro creates a cMT3072XH project and shows Device, Security, Alarm/Event and Object settings. The default Omron driver is FINS/TCP on port 9600.

**Missing or different from what you expected**
- CPU type list for CP2E is only **E** and **S**. **There is no N30 / N type** (shot 02). The PLC Setup text does mention an "N type" (D0 to D14999) but you cannot select it in this build. Everything below was seen on **CP2E-E**, so treat CP2E-N30 specifics as UNSURE.
- **No Ethernet / FINS tab** in PLC Setup for CP2E-E (shots 06, 07).
- **FDIV is "not available for current PLC"** (shot 17). PIDAT, APR, SCL, FLT, MOV and XFER are available.
- **No ST program section**. Insert Section on a program gives a ladder section only. ST exists only as a function block (shots 03, 04).
- **I/O Table and Unit Setup is greyed out** in PLC > Edit for CP2E-E (shot 18).

**What blocked me**
- Every Save/Open **file dialog is refused by the safety layer** ("cannot read where the dialog would save"), so I did not work around it. This blocked all exports (.cxt, symbol table, PDF) and saving the EasyBuilder project.
- EasyBuilder Offline Simulation asks for a Save As first (it defaults to `C:\EBpro\project`, where your kiln_practice.cmtp lives), so **EasySimulator was not run**.
- The EasyBuilder device-type menu is a very long vendor list that I could not scroll, so I could not reach the OMRON entries beyond the default, or the ABB Modbus RTU entry.

**Five most useful things for your Pi-to-PLC memory map**
1. **ST works only inside function blocks** in this build (0 errors, 1 warning "unreferenced FB body"). Plan on ladder for the main program and ST FBs for logic.
2. **DM range depends on CPU type**: E = D0 to D1499, S = D0 to D6999, N = D0 to D14999 (shot 06). **D1000 to D2100 is not valid on E type** (D2100 > D1499). It needs S or N. Confirm what CP2E-N30 really gives you before fixing the map.
3. **PIDAT does not do bumpless start**: the help says bumpless operation is not performed when the execution condition turns ON, and the first cycle uses initial values (shot 13). I found no initial-output option. Your takeover step must preload C+7/C+8 limits and the output word D yourself, or ramp.
4. **FDIV is missing**, so do float division in an ST function block (compiled fine for + and IF) or scale with integers. FLT (452) is available to convert INT to REAL.
5. **EasyBuilder defaults to FINS/TCP, IP 192.168.1.111, port 9600** with timeout, turn-around delay and resend count (shots 23, 24). COM2 on the cMT3072XH is RS-485 2W/4W (shot 21), which suits the ABB drive.

---

## PART 1: CX-PROGRAMMER

### Q1. Version, device type
- OBSERVED: Help > About CX-Programmer shows **Version 9.81**, CX-Server 5.1, CX-P.EXE 9.8.1.7, licence type Junior (shot 01; the licence registration number is blacked out in the image).
- OBSERVED: File > New (Ctrl+N) opens "Change PLC": device type **CP2E** is offered, default network type USB (shot 02 region). I created the project offline and did not connect.
- OBSERVED: device type CP2E > Settings > CPU Type list = **E, S** only (shot 02). **CP2E-N30 / N type: NOT FOUND.** I used E.
- Menu path: File > New > Device Type "Settings..." > CPU Type.

### Q2. Program types, ST
- OBSERVED: project tree has Symbols, Settings, Memory, Programs, Function Blocks (shot 04).
- OBSERVED: right-click a program > Insert Section adds a **ladder** section directly (no type choice). Right-click Section > no ST option. **ST section in programs: NOT FOUND.**
- OBSERVED: right-click **Function Blocks > Insert Function Block > Ladder / Structured Text / From File** (shot 03). Choosing Structured Text creates `FunctionBlock1`; double-click opens "[FB Structured Text]" with tabs Internals / Inputs / Outputs / In Out / Externals (shot 04).
- Steps for an ST FB: right-click Function Blocks > Insert Function Block > Structured Text > OK in the properties box > double-click the new FB.

### Q3. Memory areas
- OBSERVED (shot 06, PLC Settings > Startup/CPU Settings): "E type: Max 1500CH D0-D1499; S type: Max 7000CH D0-D6999; N type: Max 15000CH D0-D14999".
- OBSERVED: PLC Memory window (double-click Memory in the tree) lists areas **CIO, A, T, C, IR, DR, D, H, W** for "CP2E - E" (shot 08). D grid starts at D0000.
- Program size: E = 4K steps, S = 8K steps (shown in the CPU-type dialog when switching).
- **D1000 to D2100: invalid on E type** (max D1499). Valid on S/N by the text above. Free in a new project: UNSURE (the offline grid is empty; I did not scroll to D2100).
- **CIO, W, H, A sizes: NOT FOUND** in the screens I opened. Memory size is shown in PLC Settings and the Memory window; I did not open PLC Properties.

### Q4. PLC Setup tabs
- OBSERVED (double-click Settings in the tree): **Startup/CPU Settings, Timings, Input constant, Built-in RS-232C Port, Built-in Input** (shots 06, 07). Built-in Input tab has high-speed counters 0 to 5 and interrupt inputs IN2 to IN7.
- RS-232C tab: standard 9600 baud 7,2,E, mode "Host Link (Default)", Modbus slave address field.
- **Ethernet / FINS settings (IP, FINS node, FINS/TCP): NOT FOUND** on CP2E-E. They would be on an N-type setup, which I could not select.

### Q5. Instruction set
- Insert > Instruction... opens "New Instruction"; typing the mnemonic validates it (use this, the "i" shortcut did not work cleanly).
- OBSERVED available: **PIDAT(191)** "PID Control With Auto-Tuning" (shot 10), **APR(069)**, **SCL(194)** Scaling, **FLT(452)** 16 Bit to Floating, **MOV(021)**, **XFER(070)**. I did not place them in a rung.
- **FDIV: "Instruction is not available for current PLC"** (shot 17).
- The Instruction Help opens a "CP1E-Series PLC Instruction Set" file (shots 11 to 16).

**PIDAT(191)**: operands (shot 11)

| Operand | Description | Data type | Size |
|---|---|---|---|
| S | Input word | UINT | 1 |
| C | First parameter word | WORD | 41 |
| D | Output word | UINT | 1 |

C layout (shot 12): C = set value (SV); C+1 = proportional band (P); C+2 = integral constant (Tik); C+3 = derivative constant (Tdk); C+4 = sampling period; C+5 = bits for 2-PID parameter alpha, forward/reverse, PID constant update timing, manipulated-variable output setting; C+6 = input range, output range, integral/derivative unit, output limit control; C+7/C+8 = output lower/upper limit; C+9 = AT command bit (bit 15) and AT gain; C+10 = limit-cycle hysteresis; C+11 to C+40 = work area (not usable). PV and SV are unsigned binary, range set by input range in C+6 bits 8 to 11; output range in C+6 bits 0 to 3. Flags: P_ER (C out of range, sampling overrun, AT error), P_GT/P_LT (output above upper / below lower limit), P_CY (running).
- **Bumpless / initial output**: help text (shot 13) says parameters are read when the execution condition goes OFF to ON, "Bumpless operation is not performed at this time" and PID runs from initial values. **No initial-output or takeover option found: NOT FOUND.** There is a proportional-only option for output at PV = SV (0%, 50%, ...), not a bumpless start.

**APR(069)** (shots 15, 16): operands C control word (UINT), S source (WORD, 1), R result (WORD, 1).
- C = 0000: sine of S (S 0000 to 0900 BCD, 0 to 90 deg; R 0000 to 9999 BCD).
- C = 0001: cosine of S, same ranges.
- C = word address: **linear extrapolation**; the content of C gives the number of coordinates and the data form (BCD or binary, 16/32-bit, float), with the table starting at C. S/R accept BCD, unsigned/signed 16-bit, signed 32-bit or float.
- Full table-format detail below the visible part was not read.

### Q6. ST test
- OBSERVED: in `FunctionBlock1` (ST) I declared REAL `ra`, `rb`, `rc` (Insert Variable dialog; data type list: BOOL, INT, DINT, LINT, UINT, UDINT, ULINT, WORD, DWORD, LWORD, REAL, LREAL, COUNTER, TIMER, STRING, FUNCTION BLOCK) and typed:
  `rc := ra + rb;` / `IF rc > 10.0 THEN rc := 10.0; END_IF;`
- Compile (right-click FB > Compile, offline): **0 errors, 1 warning** "Unreferenced Function Block Body - FunctionBlock1" (shot 05).
- **Call of another function block from ST, and calling PIDAT/APR/SCL/FLT from ST: NOT DONE.** Which instructions ST can call: UNSURE.

### Q7. Symbols / export
- OBSERVED: variables for a function block are defined in the Insert Variable dialog (Name, Data Type, Usage, Initial Value). Global/program symbols at addresses such as D1000: **NOT DONE**.
- Symbol export: **NOT DONE** (file dialogs blocked).

### Q8. Program export
- OBSERVED: File menu has New, Open, Close, Save, Save As, Reusable File, Function Block, Load/Save Comment/Program, Compare Program, Page Setup, Print Preview, Print, Exit. There is no "Export" item.
- OBSERVED: **Save As > Save as type** offers: CX-Programmer Project Files (*.cxp), **Text Files (*.cxt)**, **diagram text file (*.cxt)**, Password Project Files (*.cxps), All Files. So .cxt export is via Save As.
- Exporting a sample and printing to PDF: **NOT DONE** (file dialog blocked).

### Q9. Simulator
- OBSERVED: a **Simulation** menu exists with: Start PLC-PT Integrated Simulation, Work Online Simulator (Ctrl+Shift+W), Exit Simulator, PLC Error Simulator, Debug (shot 09). I did not click any of them.
- Whether it runs fully offline without a real PLC, and whether it is licensed in CX-One Lite: UNSURE (the menu is present on a Junior licence).

### Q10. First-cycle flag, AD041, expansion
- **I/O Table and Unit Setup is greyed out** (shot 18); "Expansion Instructions" also greyed. So the CIO 2 to 5 / CIO 102/103 AD041 settings are **NOT FOUND**.
- A200.11 first-cycle flag: NOT CHECKED. How expansion units are added: UNSURE (no I/O-table route on CP2E-E).

---

## PART 2: EASYBUILDER PRO

### Q11. Version, models
- OBSERVED: splash "Version 6.10.02" (shot 19); title bar **V6.10.02.497**.
- OBSERVED: New project model list (shot 20). The cMT X Series Advanced group has an entry **"cMT3072XH / cMT3072XH2 / cMT3072XH2 (V2) / cMT3072XHT / ..."**, so **cMT3072XH is offered** (shot 21). It shows 1024 x 600, COM1 RS-232, COM2 RS-485 2W/4W, COM3 RS-232 / RS-485 2W, Ethernet LAN1/LAN2, CAN yes, SD NA, USB host yes.
- A project `EBProject1` was created in memory only. **It was never saved.**

### Q12. Omron over Ethernet
- OBSERVED: System Parameter Settings opened automatically on the **Device** tab (shot 22). Tabs: Device, Model, General, System, Remote, Security, Extended Memory, Cellular Data Network, Time Sync./DST, e-Mail, FTP.
- OBSERVED: **New Device/Server...** opens Device Settings with default **OMRON CJ/CS/CP (Ethernet - FINS/TCP)**, Device ID 157, V.2.20, driver OMRON_CJ1_ETHERNET.c33, I/F Ethernet, a "Use UDP" checkbox, block pack interval 5, max read 256 and max write 114 words (shot 23).
- OBSERVED: IP and port are under the **Settings...** button: IP address, **Port no. 9600**, timeout (sec), turn-around delay (ms), resending commands (shot 24). Default IP 192.168.1.111.
- Which PLC type to choose for a CP2E: **UNSURE.** I could not scroll the long vendor menu to check for a CP2E/CP1E entry, so the CJ/CS/CP FINS/TCP default is only what the dialog offers. **FINS node / station setting: NOT FOUND** in this dialog (the main window has a "Station no." field, Default).

### Q13. Modbus RTU on COM2 for ABB ACS560
- **NOT DONE.** The vendor menu starts with "ABB" but I could not open a sub-list. Baud/parity/stop bits/address locations: NOT FOUND.

### Q14. Tag import from CX-Programmer
- The Tool tab has: Find Overlapping Objects, Convert to Combo Button, Data/Event Log Converter, Address Viewer, Easy Watch, Administrator Tools, [System Setting] Editor, Recipe Database Editor, cMT Viewer, cMT Diagnoser, CODESYS (shot 27). **PLC_import_tools: NOT FOUND** there. Expected file and CX-P export: UNSURE (the CX-P side would be a symbol export, which was blocked).

### Q15. Numeric object and simulator
- OBSERVED: Object tab > Input > **Numeric** then click the canvas opens "New Numeric": tabs General, Data Entry, Format, Trigger Action Setting, Security, Shape, Font. "Allow input" is ticked, so one object does input and display. Read/Write device Local HMI, address LW 0 (shot 29). A PLC address like D1000 needs a PLC device added first.
- OBSERVED: Project tab has Compile, Online Simulation, **Offline Simulation**, Download (PC->HMI), Build Download Files, Reboot HMI (shot 28). I did not click Online Simulation, Download or Reboot.
- Offline Simulation prompted Save As defaulting to C:\EBpro\project, which I cancelled. **EasySimulator was NOT run.**

### Q16. Alarm, event log, permissions
- OBSERVED: Data/History tab > Event/Alarm group: **Event (Alarm) Log, Alarm Bar, Alarm Display, Event Display, Event Bar Chart**; also Operation Log Settings/View/Printing (shot 26).
- OBSERVED: **System Parameters > Security** tab: General mode vs Enhanced security mode, user table (user1 to ... with Enable, Secret user, password, Class A to ...), Administrator, Control address (PLW 8950), USB auto login, CMTP file password (shot 25). The admin password field was masked and I did not read or change it.

---

## State left behind
- Nothing was saved in CX-Programmer or EasyBuilder Pro. Both applications still have an unsaved new project open; close them with "No/Don't save".
- No existing project file was touched (kiln_practice.cmtp and mt_iE_demo.emtp were only listed in the start page).
- No online, transfer, download, force or mode-change control was clicked.
- The output folder `learning/plc-explore/` held only the screenshots and this file; the file now lives here in `project/`.
