# pid-to-instrument-index

A Claude skill that drafts an **instrument index, I/O summary and loop list** (Excel)
from P&IDs. It builds on [pid-to-kg](https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph)
by Scott Duncan, which turns P&ID PDFs into a process knowledge graph.

```
P&ID PDFs ──pid-to-kg──▶ graph.json ──pid-to-instrument-index──▶ instrument_index.xlsx
```

The workbook has four tabs:

| Tab | What's in it |
|---|---|
| Instrument Index | Every instrument and tagged loop valve: role, location, what it measures, loop, I/O type, system, sheet |
| IO Summary | AI / AO / DI / DO counts per control system, plus the list of I/O points |
| Loop List | Every control and interlock loop with sensors, controllers, relays and final elements |
| Needs Review | Everything the rules couldn't classify, with the page and region to check |
| Drawn vs Inferred | Only when `io_boxes.json` exists: the I/O boxes drawn on each page against what the graph implied |

> **This is a draft for an engineer to review, not a finished deliverable.**
> It counts only what is drawn on the P&IDs.

## Install

1. Install and run [pid-to-kg](https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph) on your P&IDs first.
2. Copy this folder to `~/.claude/skills/pid-to-instrument-index/`.
3. `pip install -r scripts/requirements.txt`

## Use

In Claude Code: *"Draft the instrument index for work/pahala."*

Or directly:

```bash
python scripts/build_index.py work/pahala/kg --spare 0.2
```

## Drawn I/O boxes

Some drawing sets draw every I/O point as a small AI/AO/DI/DO box. pid-to-kg doesn't
capture those, so the skill has an extra step: the agent lists the boxes in
`work/<plant>/io_boxes.json` ([references/io_boxes.md](references/io_boxes.md)), and
the script counts them on those pages instead of inferring.

## How I/O is counted

An I/O point is a drawn signal line that crosses between the field and a control
system. Transmitters are AI, switches are DI, control valves are AO, on/off valves
are DO. The full rules and known limits are in
[references/io_rules.md](references/io_rules.md).

## Tests

```bash
pip install pytest openpyxl
pytest tests/
```

## Credits

Built on [pid-to-kg](https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph) by
Scott Duncan (MIT). Test drawings from his
[public chemical manufacturing datasets](https://github.com/ScottDuncanAI/public-chemical-manufacturing-datasets) list.

## Validation: Pahala WWTP (17 P&ID sheets)

Drawings: Pahala Wastewater Treatment Plant design/build P&IDs, prepared by Brown and Caldwell, published by the U.S. EPA (pages 9–25).

| Result | Value |
|---|---|
| Instruments indexed | 181 (161 read from tags pid-to-kg couldn't parse: 6-digit / dotted loop numbers) |
| I/O from drawn AI/AO/DI/DO boxes (pages 10–19) | 100: 15 AI, 7 AO, 56 DI, 22 DO |
| I/O inferred on sheets without boxes (pages 9, 20–25) | 20, flagged for review |
| Hand-checked sheets | 10, 11, 16, 22 and one of 14/18: all matched |
| Page 10, graph alone vs drawn boxes | 9 of 21 → 21 of 21 |

The output is a draft for an engineer to review, not a design deliverable.

MIT
