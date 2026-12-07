# I/O rules

How `build_index.py` decides what is an I/O point and what type it is. Edit the
vocabularies at the top of the script to change them, and record the change here.

## What counts as an I/O point

A point is a **drawn signal line** (`SIGNAL_TO` edge) that crosses between the field
and a control system:

| From | To | Point |
|---|---|---|
| field | DCS / PLC / SIS / SCADA / panel | **input** |
| DCS / PLC / SIS / SCADA / panel | field (instrument, valve or equipment) | **output** |
| field | field | none (pneumatic loop, hardwired trip) |
| system | system | none (software link, e.g. a cascade) |

- Lines with `signal_type: software` are skipped: they live inside the control system.
- **One wire per device.** A transmitter drawn to two soft functions in the same
  system (say `FIR` and `FAL`) is one physical input, so it counts once.
- **Drives count as field.** A VFD bubble is often drawn as panel-mounted, but the
  drive sits in the motor circuit (MCC or panel), not in the control system. The
  control system's speed reference to it is an AO.
- **Panel hand switches are hardwired.** A hand switch on a main or local panel
  wired straight to equipment is not control-system I/O (Needs Review, info).
- Valves, equipment and pipes count as field.
- If either end has location `unknown`, the line goes to **Needs Review** and is not counted.
- Panel locations (`main_panel`, `local_panel`, `behind_panel`) are counted as their
  own "system" so they don't inflate the DCS count.

## Input type

| Field end | I/O |
|---|---|
| role `transmitter` (…T) | AI |
| role `element` wired straight to the system (RTD, thermocouple) | AI, plus a Needs Review row: some elements (leak or moisture probes) are on/off (DI) |
| role `switch` or `hand_switch` (…S, ZSO/ZSC, HS) | DI |
| signal purpose `status` | DI |
| anything else | `?` → Needs Review |

## Output type

The script follows the signal through relays (FY, XY…) to the final element:

| Final element | I/O |
|---|---|
| `control_valve` | AO |
| `on_off_valve`, `solenoid_valve`, `motor_operated_valve` | DO |
| a drive (tag starting VFD, VSD or ASD), or equipment with a VFD driver, purpose `control` | AO (speed reference) |
| equipment, from a speed controller (SIC/SC), purpose `control` | AO (speed reference) |
| equipment with no drive, from a controller on an analog variable (F, L, P, T…), purpose `control` | DO (start/stop) **and** a Needs Review row |
| equipment with no drive, from an on/off controller (`YC`, `HC`…), purpose `control` | DO |
| equipment, any other case (start/stop, trip) | DO |
| no final element, purpose `trip` | DO |
| anything else | `?` → Needs Review |

## Tags pid-to-kg can't parse

pid-to-kg only accepts loop numbers of up to 5 digits with no dots. Real drawing
sets often use 6-digit numbers (`LT-040101`) or dotted ones (`FIT-100.002`,
`LIT-100.114A`). pid-to-kg keeps those instruments but gives them role `other` and
no ISA letters.

When that happens, the script reads the ISA letters straight from the tag, using
the same letter tables and role logic as pid-to-kg. The **Role source** column in
the index says `read from tag` for these rows, so an engineer can see which roles
came from the fallback. Tags that still don't parse (no ISA letters at all) go to
Needs Review.

## Not I/O, but still in the index

| Case | I/O column |
|---|---|
| Instrument located in DCS/PLC/SIS (controllers, soft alarms, soft switches) | `soft (DCS)` |
| Field gauge, indicator, recorder, totalizer or alarm with no signal | `local only` |
| Primary element feeding a transmitter | `via transmitter` |
| Loop valve moved through a relay | `via FY-101 (AO)` |
| Field transmitter or switch with no signal line | `—` and a Needs Review row |

## Other Needs Review triggers

- Read confidence below 0.7.
- Tag that doesn't parse as ISA-5.1 (role `other`).
- Hardwired field-to-field trip (info): confirm whether the DCS/SIS also needs a DI.
- Every `error` and `warning` from pid-to-kg's own QA.
- Status points in the control system (`YI`, `YA`, `ZA`…) with no signal line drawn
  (info): they usually come from a motor starter or vendor panel as a DI that the
  P&ID doesn't draw.
- Solenoid, on/off or control valves with no signal line drawn (info): check whether
  a vendor package controls them or they need an output.

## Known limits

- Only drawn signal lines are counted. Smart-device extras (HART, valve position
  feedback that isn't drawn) are missed.
- Motor control I/O (run status, start/stop, fault) usually lives on the electrical
  drawings and motor schedules, not on the P&ID, so it is under-counted.
- Spare capacity is a project decision. `--spare 0.2` adds 20% per I/O type, rounded up.
