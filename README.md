# pid-to-instrument-index

An agent skill that reads P&ID drawings and drafts the **instrument index**, **I/O list** and **loop list** as an Excel workbook. It works in Claude Code or Codex.

It builds on [pid-to-kg](https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph) by Scott Duncan, which turns P&ID PDFs into a process knowledge graph.

```
P&ID PDFs ──pid-to-kg──▶ graph.json ──pid-to-instrument-index──▶ instrument_index.xlsx
```

> **This is a draft for an engineer to review, not a finished deliverable.** It counts only what is drawn on the P&IDs.

## What it does

Before a plant's control system can be designed, engineers list every instrument on the P&IDs and count every signal wire going into and out of the control system. This skill drafts that work:

- **Reads every instrument tag**, including plant-specific numbering that pid-to-kg can't parse (6-digit or dotted loop numbers such as `LT-040101` or `FIT-100.002`).
- **Counts the I/O per control system**: analog inputs (AI), analog outputs (AO), digital inputs (DI) and digital outputs (DO).
- **Reads the I/O boxes** when the designer has drawn them (small AI/AO/DI/DO boxes on PLC or I/O cabinet lines), including `TYPICAL FOR N` brackets.
- **Flags anything uncertain** in a review list, with the page and drawing region to check.

## The workbook

| Tab | What's in it |
|---|---|
| Instrument Index | Every instrument and tagged loop valve: role, location, what it measures, loop, I/O type, system, sheet |
| IO Summary | AI / AO / DI / DO counts per control system, plus the list of I/O points |
| Loop List | Every control and interlock loop with sensors, controllers, relays and final elements |
| Needs Review | Everything the rules couldn't classify, with the page and region to check |
| Drawn vs Inferred | Only when `io_boxes.json` exists: the I/O boxes drawn on each page against what the graph implied |

## Install

1. Install and run [pid-to-kg](https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph) on your P&IDs first.
2. Install the skill using the instructions below.
3. Install its Python dependency: `python3 -m pip install -r skills/pid-to-instrument-index/scripts/requirements.txt`

## Install the skill

### Claude Code

For a local install, copy `skills/pid-to-instrument-index/` into
`~/.claude/skills/pid-to-instrument-index/`. To install through Claude's plugin
marketplace, add this repository as a marketplace and install the
`pid-to-instrument-index` plugin.

### Codex

For this repository only, Codex can load the skill directly from
`.agents/skills/pid-to-instrument-index/`. This repository currently has no
repo-local Codex entry, so install it personally by copying
`skills/pid-to-instrument-index/` into `~/.agents/skills/pid-to-instrument-index/`
and restart Codex. This matches the standard Codex personal skill directory.

The skill requires Python 3.10+ and `openpyxl`; install dependencies with:

```bash
python3 -m pip install -r skills/pid-to-instrument-index/scripts/requirements.txt
```

## Use

1. **Build the graph** with pid-to-kg, e.g. into `work/pahala/`.
2. **If the P&IDs draw I/O boxes,** ask the agent to list them in `work/<plant>/io_boxes.json` by following [references/io_boxes.md](references/io_boxes.md).
3. **Build the workbook**, either by asking the agent (*"Draft the instrument index for work/pahala."*) or directly:

```bash
python scripts/build_index.py work/pahala/kg --spare 0.2
```

The script picks up `io_boxes.json` automatically. On pages with drawn boxes, it counts the boxes. On other pages, it works out the I/O from the graph.

## How I/O is counted

On pages without drawn boxes, an I/O point is a drawn signal line that crosses between the field and a control system. Transmitters are AI, switches are DI, control valves and drive speed references are AO, and on/off valves and run commands are DO. One device counts as one wire, however many screen tags it feeds. The full rules and known limits are in [references/io_rules.md](references/io_rules.md).

## Example: Pahala WWTP (17 P&ID sheets)

Drawings: Pahala Wastewater Treatment Plant design/build P&IDs, prepared by Brown and Caldwell, published by the U.S. EPA (PDF pages 9–25).

| Result | Value |
|---|---|
| Instruments indexed | 181 |
| I/O from drawn boxes (pages 10–19) | 100: 15 AI, 7 AO, 56 DI, 22 DO |
| I/O inferred on sheets without boxes (pages 9, 20–25) | 20, flagged for review |
| Sheets checked by hand | 10, 11, 14, 16: every count matched; 22 confirmed to have no boxes |

## Tests

```bash
pip install pytest openpyxl
pytest tests/
```

## Credits

Built on [pid-to-kg](https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph) by Scott Duncan (MIT). Test drawings from his [public chemical manufacturing datasets](https://github.com/ScottDuncanAI/public-chemical-manufacturing-datasets) list.

## License

MIT
