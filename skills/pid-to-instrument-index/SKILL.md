---
name: pid-to-instrument-index
description: Drafts an instrument index, I/O summary (AI/AO/DI/DO per control system) and loop list as an Excel workbook from a pid-to-kg knowledge graph. Use when the user wants an instrument index, I/O count, I/O list or loop list from P&IDs, or asks how many I/O points a plant needs.
---

# P&ID to instrument index

Turns the `graph.json` that the **pid-to-kg** skill builds from P&IDs into an Excel
workbook an instrumentation engineer can check: Instrument Index, IO Summary,
Loop List and Needs Review. The output is a **draft for engineer review**. Say so
whenever you report results.

## Before you start

1. Find the plant's pid-to-kg output folder, e.g. `work/<plant>/kg/`, containing `graph.json`.
2. If there is no graph yet, run the pid-to-kg skill on the P&IDs first, including
   its QA loop. Don't build the index on a graph that still has QA errors.
3. The script needs Python 3.10+ and openpyxl: `python3 -m pip install -r <this skill>/scripts/requirements.txt`.

## Workflow

```
- [ ] 0. Boxes:   if the P&IDs draw AI/AO/DI/DO boxes, list them in work/<plant>/io_boxes.json
                  (follow references/io_boxes.md)
- [ ] 1. Build:   python <this skill>/scripts/build_index.py work/<plant>/kg [--spare 0.2]
- [ ] 2. Review:  open the Needs Review tab; check every "check" row on the drawing
- [ ] 3. Fix:     correct the extraction in pid-to-kg, rebuild the graph, then rebuild the index
- [ ] 4. Report:  I/O counts per system, loop count, and what's still open
```

### 0. Drawn I/O boxes
Look at one P&ID page first. If it shows small boxes labelled AI, AO, DI or DO on
panel or PLC lines, the designer has drawn the I/O. Read `references/io_boxes.md`
and list every box in `work/<plant>/io_boxes.json`. The script picks the file up
automatically and uses the boxes as the count on those pages. The **Drawn vs
Inferred** tab then shows where the graph agreed and where it missed points.

### 2. Review
Each Needs Review row gives the sheet, page and the item's bbox. Look at that
region of the drawing before deciding anything. pid-to-kg's `crop.py` cuts a
zoomed view: `python <pid-to-kg>/scripts/crop.py work/<plant> --page N --bbox x0 y0 x1 y1`.

### 3. Fix at the source
If the drawing shows something the graph got wrong (a missing signal line, a
wrong location bubble, a misread tag), fix the sheet's extraction file and rebuild
the graph with pid-to-kg. **Never edit the workbook by hand to make the numbers
look right.** The next rebuild would overwrite it, and the fix wouldn't be traceable.

If a row is correct as drawn but the rules don't handle it, tell the user and
suggest a change to `references/io_rules.md` instead of working around it.

### 4. Report
One short summary: instruments indexed, I/O per system (AI/AO/DI/DO), loops, and
the number of open review items. Mention the known limits in
`references/io_rules.md` that apply, especially motor I/O, which usually lives on
the electrical drawings, not the P&IDs.

## Ground rules

- Count only what is drawn. Don't add I/O for devices or signals that aren't on the drawings.
- Keep every unresolved item in Needs Review. Don't drop rows to make the list shorter.
- The I/O rules are in `references/io_rules.md`. Read it before explaining why a point got its type.
