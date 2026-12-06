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
- Valves, equipment and pipes count as field.
- If either end has location `unknown`, the line goes to **Needs Review** and is not counted.
- Panel locations (`main_panel`, `local_panel`, `behind_panel`) are counted as their
  own "system" so they don't inflate the DCS count.

## Input type

| Field end | I/O |
|---|---|
| role `transmitter` (…T) | AI |
| role `element` wired straight to the system (RTD, thermocouple) | AI |
| role `switch` or `hand_switch` (…S, ZSO/ZSC, HS) | DI |
| signal purpose `status` | DI |
| anything else | `?` → Needs Review |

## Output type

The script follows the signal through relays (FY, XY…) to the final element:

| Final element | I/O |
|---|---|
| `control_valve` | AO |
| `on_off_valve`, `solenoid_valve`, `motor_operated_valve` | DO |
| equipment, from a speed controller (SIC/SC) with purpose `control` | AO (speed reference) |
| equipment, any other case (start/stop, trip) | DO |
| no final element, purpose `trip` | DO |
| anything else | `?` → Needs Review |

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

## Known limits

- Only drawn signal lines are counted. Smart-device extras (HART, valve position
  feedback that isn't drawn) are missed.
- Motor control I/O (run status, start/stop, fault) usually lives on the electrical
  drawings and motor schedules, not on the P&ID, so it is under-counted.
- Spare capacity is a project decision. `--spare 0.2` adds 20% per I/O type, rounded up.
