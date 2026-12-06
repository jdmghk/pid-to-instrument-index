# Reading the I/O boxes drawn on a P&ID

Many drawing sets draw the I/O explicitly: a small square (often with a diamond
inside) labelled **AI**, **AO**, **DI** or **DO**, sitting on a horizontal line that
names a panel or system (`MBR PLC`, `REMOTE I/O CABINET 2`, `MCP`…). Each box is one
I/O point. pid-to-kg does not record these boxes, so this step lists them, and
`build_index.py` uses them as the count on every page where they appear.

## Output

Write one file, `work/<plant>/io_boxes.json` (next to the `kg/` folder):

```json
{
  "pages": [
    {"page": 9, "boxes_drawn": false, "boxes": []},
    {"page": 10, "boxes_drawn": true, "boxes": [
      {"io": "AO", "tag": "FIC-040121", "device": "VFD-040121", "system": "MBR PLC",
       "description": "Recycle pump speed", "count": 2},
      {"io": "DI", "tag": "YI-040121", "device": "VFD-040121", "system": "MBR PLC",
       "description": "Recycle pump running", "count": 2},
      {"io": "AI", "tag": "LIR-040101", "device": "LT-040101", "system": "REMOTE I/O CABINET 2",
       "description": "Basin level", "count": 1}
    ]}
  ]
}
```

| Field | What to write |
|---|---|
| `page` | PDF page number, the same numbering pid-to-kg uses |
| `boxes_drawn` | `false` for a page with no I/O boxes. The script then keeps its own inferred count for that page |
| `io` | `AI`, `AO`, `DI` or `DO`, exactly as printed in the box. Use `?` if you can't read it, never a guess |
| `tag` | The tag of the screen or system bubble the box connects **up** to (e.g. `FIC-040121`) |
| `device` | The device at the other end of the line, **down** toward the field or MCC (e.g. `VFD-040121`, `LT-040101`). Empty string if there is no tagged device |
| `system` | The name of the horizontal line the box sits on |
| `description` | The short label printed above the screen tag (e.g. `SPEED`, `RUNNING`, `HIGH LEVEL`) |
| `count` | How many real points this one box stands for. `1` normally. If the box sits under a `TYPICAL FOR 2 PUMPS` bracket, write `2` |

## Procedure

1. Use the page images pid-to-kg already rendered in the work folder. Zoom in with
   pid-to-kg's `crop.py`; the box labels are small.
2. Go along each system line from left to right and list every box once.
3. Check each `TYPICAL FOR N` bracket: only boxes inside the bracket get `count: N`.
4. Record pages without boxes as `"boxes_drawn": false` so they are not left out.
5. Re-count the boxes on each page and compare with your list before saving.

## Rules

- Write only what is drawn. Don't add boxes for points you think should exist.
- One box is one entry, even if two screen tags share it.
- If a label is unreadable, use `?` and say so in `description`.
