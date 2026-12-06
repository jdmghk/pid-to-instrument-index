#!/usr/bin/env python3
"""Draft an instrument index, I/O summary and loop list from a pid-to-kg graph.

Reads the graph.json written by pid-to-kg (Scott Duncan, MIT) and writes one
Excel workbook with four tabs:

    Instrument Index   one row per instrument and tagged loop valve
    IO Summary         AI / AO / DI / DO counts per control system
    Loop List          every control and interlock loop
    Needs Review       anything the rules could not classify with confidence

How I/O is counted: an I/O point is a drawn, non-software signal line that
crosses between the field and a control system (DCS, PLC, SIS...). Field to
system is an input, system to field is an output. See references/io_rules.md.

This is a draft for an engineer to check, not a finished deliverable.

Usage:
    python build_index.py work/pahala/kg                 # a kg/ directory or graph.json
    python build_index.py work/pahala/kg --out index.xlsx --spare 0.2
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:  # pragma: no cover
    sys.exit("openpyxl is missing: pip install openpyxl")

# ---------------------------------------------------------------- vocabularies
# Locations that own I/O cards. Panel locations are counted as their own "system".
SYSTEM_LOCATIONS = {"dcs", "plc", "sis", "scada", "computer", "main_panel", "local_panel", "behind_panel"}
FIELD_LOCATIONS = {"field"}
ANALOG_FINALS = {"control_valve"}
DISCRETE_FINALS = {"on_off_valve", "solenoid_valve", "motor_operated_valve"}
INPUT_ANALOG_ROLES = {"transmitter", "element"}
INPUT_DISCRETE_ROLES = {"switch", "hand_switch"}
LOCAL_ONLY_ROLES = {"gauge", "indicator", "recorder", "totalizer", "alarm"}
PANEL_LOCATIONS = {"main_panel", "local_panel", "behind_panel"}
DISCRETE_VARIABLES = set("HKXYZ")   # hand, time, unclassified, event/state, position: on/off by nature
DRIVE_PREFIXES = ("VFD", "VSD", "ASD")   # drives drawn as tagged bubbles, e.g. VFD-040121
LOW_CONFIDENCE = 0.7

# ---------------------------------------------------------------- fallback ISA reading
# pid-to-kg only accepts loop numbers of up to 5 digits with no dots. Many real
# drawing sets use 6-digit (LT-040101) or dotted (FIT-100.002) numbers; those
# instruments arrive with role "other" and no ISA letters. We read the letters
# straight from the tag instead. The role logic mirrors pid-to-kg's isa.py (MIT).
_LETTERS = re.compile(r"^(?:[0-9][0-9A-Z]*-)?(?P<letters>[A-Z]{1,6})[- ]?[A-Z]?\d")
ISA_MEASURED = {
    "A": "analysis", "B": "burner/flame", "C": "conductivity", "D": "density", "E": "voltage",
    "F": "flow", "G": "gauging/position", "H": "hand", "I": "current", "J": "power", "K": "time",
    "L": "level", "M": "moisture", "P": "pressure", "Q": "quantity", "R": "radiation",
    "S": "speed/frequency", "T": "temperature", "U": "multivariable", "V": "vibration",
    "W": "weight/force", "X": "unclassified", "Y": "event/state", "Z": "position",
}
ISA_VARIABLE_MODIFIERS = {"D": "differential", "F": "ratio", "J": "scan", "K": "rate of change",
                          "Q": "integrate/totalize"}


def _role_from_functions(fn: str) -> str:
    if fn.endswith("V") or fn.endswith("Z"):
        return "final_element"
    for letter, role in (("Y", "relay"), ("C", "controller"), ("T", "transmitter"), ("S", "switch"),
                         ("E", "element"), ("G", "gauge"), ("I", "indicator"), ("R", "recorder"),
                         ("Q", "totalizer"), ("A", "alarm")):
        if letter in fn:
            return role
    return "controller" if fn.endswith("K") else "other"


def read_tag(tag: str):
    """Return (letters, variable, role) read from a tag, or None if it has no ISA letters."""
    if not tag:
        return None
    t = tag.upper().strip()
    if t.startswith(DRIVE_PREFIXES):
        return None
    m = _LETTERS.match(t)
    if not m:
        return None
    letters = m.group("letters")
    first, rest = letters[0], letters[1:]
    if first not in ISA_MEASURED:
        return None
    variable = ISA_MEASURED[first]
    if rest and rest[0] in ISA_VARIABLE_MODIFIERS and len(rest) > 1:
        variable = f"{ISA_VARIABLE_MODIFIERS[rest[0]]} {variable}"
        rest = rest[1:]
    if first in "XYZ" and len(rest) >= 2 and rest[-1] in "OC" and rest[-2] in "IS":
        rest = rest[:-1]  # ZSO / ZSC open-closed state
    role = _role_from_functions(rest)
    if first == "H" and role in ("switch", "controller", "indicator", "other"):
        role = "hand_switch"
    return letters, variable, role


class Graph:
    def __init__(self, data: dict):
        self.data = data
        self.nodes = {n["id"]: n for n in data["nodes"]}
        self.out = defaultdict(list)
        self.inc = defaultdict(list)
        for e in data["edges"]:
            self.out[e["source"]].append(e)
            self.inc[e["target"]].append(e)

    def attr(self, nid: str, key: str, default=None):
        return (self.nodes.get(nid, {}).get("attributes") or {}).get(key, default)

    def location(self, nid: str) -> str:
        n = self.nodes[nid]
        if n["type"] == "Instrument":
            if self.is_drive(nid):
                return "field"  # a VFD sits in the motor circuit (MCC/panel), not in the control system
            return (self.attr(nid, "location") or "unknown").lower()
        return "field"  # valves, equipment and pipes live in the field

    def role(self, nid: str) -> str:
        role = self.attr(nid, "role") or self.nodes[nid].get("kind") or "other"
        if role == "other" and self.nodes[nid]["type"] == "Instrument":
            if self.is_drive(nid):
                return "drive"
            read = read_tag(self.nodes[nid].get("tag") or self.nodes[nid].get("label"))
            if read:
                return read[2]
        return role

    def letters(self, nid: str) -> str:
        letters = self.attr(nid, "isa_letters")
        if letters:
            return letters
        read = read_tag(self.nodes[nid].get("tag") or self.nodes[nid].get("label"))
        return read[0] if read else ""

    def variable(self, nid: str) -> str:
        var = self.attr(nid, "variable")
        if var:
            return var
        read = read_tag(self.nodes[nid].get("tag") or self.nodes[nid].get("label"))
        return read[1] if read else ""

    def read_from_tag(self, nid: str) -> bool:
        """True when the role came from our fallback reading, not from pid-to-kg."""
        return (self.attr(nid, "role") in (None, "other") and self.nodes[nid]["type"] == "Instrument"
                and read_tag(self.nodes[nid].get("tag") or self.nodes[nid].get("label")) is not None)

    def is_drive(self, nid: str) -> bool:
        n = self.nodes[nid]
        tag = (n.get("tag") or n.get("label") or "").upper()
        return tag.startswith(DRIVE_PREFIXES) or (n.get("kind") or "") in ("vfd", "variable_frequency_drive")

    def edges_out(self, nid: str, etype: str):
        return [e for e in self.out[nid] if e["type"] == etype]

    def edges_in(self, nid: str, etype: str):
        return [e for e in self.inc[nid] if e["type"] == etype]

    def label(self, nid: str) -> str:
        n = self.nodes.get(nid)
        return n["label"] if n else nid

    def first_page(self, nid: str):
        prov = self.nodes[nid].get("provenance") or []
        return prov[0].get("page") if prov else None


def describe_target(g: Graph, nid: str) -> str:
    """Human-readable 'what it measures / where it sits'."""
    n = g.nodes[nid]
    if n["type"] == "PipeSegment":
        return f"line {g.attr(nid, 'line_number') or n['label']}"
    name = n.get("name")
    return f"{n['label']} ({name})" if name and name != n["label"] else n["label"]


def service(g: Graph, nid: str) -> str:
    meas = g.edges_out(nid, "MEASURES")
    if meas:
        return ", ".join(describe_target(g, e["target"]) for e in meas)
    if g.nodes[nid]["type"] == "Component":  # a valve: report the line it sits on
        lines = {g.attr(e["source"], "line_number") for e in g.edges_in(nid, "FLOWS_TO")
                 if g.nodes.get(e["source"], {}).get("type") == "PipeSegment"}
        lines.discard(None)
        if lines:
            return "line " + ", ".join(sorted(lines))
    if g.role(nid) == "relay":
        finals = final_elements_behind(g, nid)
        if finals:
            return "drives " + ", ".join(describe_target(g, f) for f in finals)
    acts = g.edges_out(nid, "ACTUATES")
    if acts:
        return "acts on " + ", ".join(describe_target(g, e["target"]) for e in acts)
    return ""


def final_elements_behind(g: Graph, nid: str, seen=None) -> list[str]:
    """Follow signals from a relay (e.g. FY, XY) to the valve or equipment it moves."""
    seen = seen or set()
    if nid in seen:
        return []
    seen.add(nid)
    finals = []
    for e in g.edges_out(nid, "SIGNAL_TO") + g.edges_out(nid, "ACTUATES"):
        t = e["target"]
        if g.nodes[t]["type"] in ("Component", "Equipment") or g.is_drive(t):
            finals.append(t)
        elif g.role(t) == "relay":
            finals += final_elements_behind(g, t, seen)
    return finals


# ---------------------------------------------------------------- I/O points
def classify_points(g: Graph):
    """Return (points, review). A point crosses between field and a control system."""
    points, review = [], []
    for e in g.data["edges"]:
        if e["type"] != "SIGNAL_TO":
            continue
        a, b = e["source"], e["target"]
        attrs = e.get("attributes") or {}
        stype, purpose = attrs.get("signal_type", "unknown"), attrs.get("purpose", "unknown")
        if stype == "software":
            continue  # internal to the control system, no I/O card
        la, lb = g.location(a), g.location(b)
        if "unknown" in (la, lb):
            other = a if la == "unknown" else b
            review.append(row_review(g, other, "check",
                                     f"signal {g.label(a)} → {g.label(b)} touches an instrument with unknown location; "
                                     "can't tell whether it is an I/O point"))
            continue
        if la in FIELD_LOCATIONS and lb in SYSTEM_LOCATIONS:          # input
            role = g.role(a)
            if role == "element":
                io = "AI"
                review.append(row_review(g, a, "check",
                                         f"primary element {g.label(a)} is wired straight to {lb.upper()}; counted as AI "
                                         "(RTD/thermocouple). Some elements, such as leak or moisture probes, give an on/off signal (DI)"))
            elif role in INPUT_ANALOG_ROLES:
                io = "AI"
            elif role in INPUT_DISCRETE_ROLES or purpose == "status":
                io = "DI"
            else:
                io = None
            points.append(dict(field=a, system=lb.upper(), io=io, direction="in", signal=stype, purpose=purpose,
                               path=f"{g.label(a)} → {g.label(b)}", finals=[]))
        elif la in PANEL_LOCATIONS and g.role(a) == "hand_switch" and lb in FIELD_LOCATIONS:
            review.append(row_review(g, a, "info",
                                     f"panel hand switch {g.label(a)} → {g.label(b)} is hardwired control, not counted as "
                                     "control-system I/O; its position may still need a DI (e.g. a 'remote' status)"))
        elif la in SYSTEM_LOCATIONS and lb in FIELD_LOCATIONS:        # output
            node = g.nodes[b]
            if node["type"] in ("Component", "Equipment"):
                finals = [b]
            elif g.is_drive(b):
                finals = [b] + final_elements_behind(g, b)  # show what the drive runs
            else:
                finals = final_elements_behind(g, b)
            kinds = {g.nodes[f].get("kind") for f in finals}
            io = None
            if kinds & ANALOG_FINALS:
                io = "AO"
            elif kinds & DISCRETE_FINALS:
                io = "DO"
            elif any(g.nodes[f]["type"] == "Equipment" or g.is_drive(f) for f in finals):
                has_drive = any(g.is_drive(f) or "VFD" in str(g.attr(f, "driver") or "").upper()
                                or "VSD" in str(g.attr(f, "driver") or "").upper() for f in finals)
                is_speed = g.letters(a).startswith("S")
                if purpose == "control" and (has_drive or is_speed):
                    io = "AO"  # speed reference to a drive
                else:
                    io = "DO"  # start/stop or trip
                    if (purpose == "control" and g.role(a) == "controller"
                            and g.letters(a)[:1] not in DISCRETE_VARIABLES):
                        review.append(row_review(g, a, "check",
                                                 f"controller output {g.label(a)} → {g.label(b)} goes to equipment with no "
                                                 "drive drawn; counted as DO (start/stop). Check whether it is a speed reference (AO)"))
            elif purpose == "trip":
                io = "DO"
            path = " → ".join([g.label(a), g.label(b)] + [g.label(f) for f in finals if f != b])
            points.append(dict(field=b, system=la.upper(), io=io, direction="out", signal=stype, purpose=purpose,
                               path=path, finals=finals))
        # field-to-field (pneumatic loops, hardwired trips) and system-to-system carry no system I/O
        elif la in FIELD_LOCATIONS and lb in FIELD_LOCATIONS and purpose == "trip":
            review.append(row_review(g, a, "info",
                                     f"hardwired trip {g.label(a)} → {g.label(b)} with no control-system I/O drawn; "
                                     "confirm whether the control system also needs a DI"))
    # A transmitter drawn to two soft functions (FIR and FAL, say) is still one wire.
    merged = {}
    for p in points:
        key = (p["field"], p["system"], p["io"], p["direction"],
               p["path"].split(" → ")[0] if p["direction"] == "out" else None)
        if key in merged:
            m = merged[key]
            m["path"] += " + " + p["path"].split(" → ", 1)[1]
            m["purpose"] = ", ".join(sorted(set(m["purpose"].split(", ")) | {p["purpose"]}))
        else:
            merged[key] = dict(p)
    points = list(merged.values())

    for p in points:
        if p["io"] is None:
            review.append(row_review(g, p["field"], "check",
                                     f"signal {p['path']} crosses into {p['system']} but the I/O type isn't clear"))

    # Hints for I/O that is implied but not drawn as a line
    has_signal_in = {e["target"] for e in g.data["edges"] if e["type"] in ("SIGNAL_TO", "ACTUATES")}
    for nid, n in g.nodes.items():
        if n["type"] == "Instrument" and g.location(nid) in SYSTEM_LOCATIONS - PANEL_LOCATIONS \
                and g.letters(nid)[:1] in ("Y", "Z") and g.role(nid) in ("indicator", "alarm") \
                and nid not in has_signal_in:
            review.append(row_review(g, nid, "info",
                                     f"{g.location(nid).upper()} status point with no signal line drawn; it probably comes "
                                     "from a motor starter or vendor panel as a DI. Confirm and add it to the I/O list"))
        if n["type"] == "Component" and (n.get("kind") in ANALOG_FINALS | DISCRETE_FINALS) and nid not in has_signal_in:
            review.append(row_review(g, nid, "info",
                                     f"{n.get('kind', 'valve').replace('_', ' ')} '{n.get('name') or n['label']}' has no "
                                     "signal line drawn; check whether a vendor package controls it or it needs an output"))
    return points, review


def row_review(g: Graph, nid: str, severity: str, reason: str) -> dict:
    n = g.nodes[nid]
    prov = (n.get("provenance") or [{}])[0]
    bbox = " ".join(f"{v:.3f}" for v in prov.get("bbox") or [])
    return dict(tag=n["label"], severity=severity, reason=reason, sheets=", ".join(n.get("sheets", [])),
                page=g.first_page(nid), bbox=bbox)


# ---------------------------------------------------------------- index rows
def index_rows(g: Graph, points: list[dict], review: list[dict]):
    by_field = defaultdict(list)
    via_final = defaultdict(list)
    for p in points:
        by_field[p["field"]].append(p)
        for f in p["finals"]:
            if f != p["field"]:
                via_final[f].append(p)

    loops = {}
    for e in g.data["edges"]:
        if e["type"] == "MEMBER_OF":
            loops.setdefault(e["source"], []).append(g.nodes.get(e["target"], {}))

    rows = []
    for nid, n in g.nodes.items():
        is_inst = n["type"] == "Instrument"
        is_loop_valve = n["type"] == "Component" and n.get("tag") and g.attr(nid, "isa_letters")
        if not (is_inst or is_loop_valve):
            continue
        role, loc = g.role(nid), g.location(nid)
        own = by_field.get(nid, [])
        if own:
            io = ", ".join(sorted({p["io"] or "?" for p in own}))
            system = ", ".join(sorted({p["system"] for p in own}))
        elif nid in via_final:
            io = "via " + ", ".join(sorted({f"{g.label(p['field'])} ({p['io'] or '?'})" for p in via_final[nid]}))
            system = ", ".join(sorted({p["system"] for p in via_final[nid]}))
        elif loc in PANEL_LOCATIONS:
            io, system = "panel, hardwired", loc.upper()
        elif loc in SYSTEM_LOCATIONS:
            io, system = f"soft ({loc.upper()})", loc.upper()
        elif role in LOCAL_ONLY_ROLES:
            io, system = "local only", ""
        elif any((e.get("attributes") or {}).get("purpose") == "trip" for e in g.edges_out(nid, "SIGNAL_TO")):
            io, system = "hardwired trip", ""
        elif role == "element" and g.edges_out(nid, "SIGNAL_TO"):
            io, system = "via transmitter", ""
        else:
            io, system = "—", ""
            if role in INPUT_ANALOG_ROLES | INPUT_DISCRETE_ROLES and loc in FIELD_LOCATIONS:
                if not any(r["tag"] == n["label"] for r in review):
                    review.append(row_review(g, nid, "check",
                                             f"field {role} with no signal line to a control system; "
                                             "check the drawing for a missing line, or mark it local"))
        if role == "other":
            review.append(row_review(g, nid, "check", "tag doesn't parse as ISA-5.1; check the tag and its role"))
        if (n.get("confidence") or 1.0) < LOW_CONFIDENCE:
            review.append(row_review(g, nid, "check", f"low read confidence ({n.get('confidence')}); re-read on the drawing"))
        if loc == "unknown" and is_inst and not any(r["tag"] == n["label"] and "unknown location" in r["reason"] for r in review):
            review.append(row_review(g, nid, "check", "instrument location unknown (field, DCS, PLC...?)"))

        lp = loops.get(nid, [])
        rows.append(dict(
            tag=n["label"],
            item="Valve" if n["type"] == "Component" else "Instrument",
            letters=g.letters(nid),
            variable=g.variable(nid),
            role_source="read from tag" if g.read_from_tag(nid) else ("drive tag" if role == "drive" else "pid-to-kg"),
            role=role,
            location=loc,
            service=service(g, nid),
            loop=", ".join(l.get("label", "") for l in lp),
            loop_type=", ".join(l.get("kind") or "" for l in lp),
            signal=", ".join(sorted({p["signal"] for p in own})),
            io=io,
            system=system,
            fail=g.attr(nid, "fail_position") or "",
            sheets=", ".join(n.get("sheets", [])),
            page=g.first_page(nid),
            confidence=n.get("confidence"),
        ))
    rows.sort(key=lambda r: (r["loop"] or "~", r["tag"]))
    return rows


def loop_rows(g: Graph):
    out = []
    for nid, n in g.nodes.items():
        if n["type"] != "ControlLoop":
            continue
        a = n.get("attributes") or {}
        lab = lambda ids: ", ".join(g.label(i) for i in ids or [])
        out.append(dict(loop=n["label"], type=n.get("kind") or a.get("loop_type", ""), variable=a.get("variable", ""),
                        sensors=lab(a.get("sensors")), controllers=lab(a.get("controllers")),
                        relays=lab(a.get("relays")), finals=lab(a.get("final_elements")),
                        description=a.get("description", ""), sheets=", ".join(n.get("sheets", []))))
    return sorted(out, key=lambda r: r["loop"])


# ---------------------------------------------------------------- workbook
HEAD_FILL = PatternFill("solid", fgColor="0A0A0A")
HEAD_FONT = Font(bold=True, color="FFFFFF")
REVIEW_FILL = PatternFill("solid", fgColor="FDECEC")


def write_sheet(ws, headers: list[str], rows: list[list], widths: list[int], highlight=None):
    ws.append(headers)
    for c in ws[1]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(vertical="center")
    for r in rows:
        ws.append(r)
        if highlight and highlight(r):
            for c in ws[ws.max_row]:
                c.fill = REVIEW_FILL
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


# ---------------------------------------------------------------- drawn I/O boxes
IO_TYPES = ("AI", "AO", "DI", "DO")


def load_io_boxes(path: Path) -> dict:
    """io_boxes.json: {"pages": [{"page": 10, "boxes_drawn": true, "boxes": [...]}, ...]}"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {int(pg["page"]): pg for pg in data.get("pages", [])}


def _tags_in(path: str) -> set:
    return {t.strip().upper() for t in re.split(r" → | \+ | ← ", path or "") if t.strip()}


def apply_io_boxes(g: Graph, inferred: list, boxes_by_page: dict):
    """On pages where the designer drew I/O boxes, the boxes are the count; other pages keep inferred points.

    Returns (points, comparison_rows, detail_rows)."""
    drawn_pages = {pg for pg, d in boxes_by_page.items() if d.get("boxes_drawn", True) and d.get("boxes")}
    label_to_id = {}
    for nid, n in g.nodes.items():
        for key in (n.get("tag"), n.get("label")):
            if key:
                label_to_id.setdefault(key.upper(), nid)

    kept, replaced = [], []
    for p in inferred:
        p.update(page=g.first_page(p["field"]), source="inferred", count=1)
        (replaced if p["page"] in drawn_pages else kept).append(p)

    drawn = []
    for page in sorted(drawn_pages):
        for b in boxes_by_page[page]["boxes"]:
            io = str(b.get("io", "?")).upper()
            tag, device = (b.get("tag") or "").strip(), (b.get("device") or "").strip()
            drawn.append(dict(
                field=label_to_id.get(device.upper()) or label_to_id.get(tag.upper()),
                label=device or tag or "(untagged)", tag=tag, device=device,
                system=(b.get("system") or "?").upper(), io=io if io in IO_TYPES else None,
                direction="in" if io in ("AI", "DI") else "out", signal="drawn box",
                purpose=b.get("description", ""), path=" ← ".join(x for x in (tag, device) if x),
                finals=[], count=max(1, int(b.get("count", 1) or 1)), source="drawn", page=page))

    comparison = []
    for page in sorted(drawn_pages):
        for io in IO_TYPES:
            d = sum(p["count"] for p in drawn if p["page"] == page and p["io"] == io)
            i = sum(p["count"] for p in replaced if p["page"] == page and p["io"] == io)
            if d or i:
                comparison.append([page, io, d, i, i - d])

    detail = []
    for b in drawn:
        keys = {k.upper() for k in (b["tag"], b["device"]) if k}
        hit = next((p for p in replaced if p["page"] == b["page"] and keys & _tags_in(p["path"])), None)
        detail.append([b["page"], b["io"], b["tag"], b["device"], b["count"], b["system"], b["purpose"],
                       "also inferred" if hit else "drawn only (graph missed it)"])
    for p in replaced:
        if not any(b["page"] == p["page"] and ({k.upper() for k in (b["tag"], b["device"]) if k} & _tags_in(p["path"]))
                   for b in drawn):
            detail.append([p["page"], p["io"], "", g.label(p["field"]), 1, p["system"], p["path"],
                           "inferred only (no box drawn)"])
    detail.sort(key=lambda r: (r[0], r[7], r[1] or "", r[2]))
    return kept + drawn, comparison, detail


def build(graph_path: Path, out: Path, spare: float, io_boxes: Path | None = None) -> dict:
    g = Graph(json.loads(graph_path.read_text(encoding="utf-8")))
    points, review = classify_points(g)
    comparison, detail = [], []
    if io_boxes:
        points, comparison, detail = apply_io_boxes(g, points, load_io_boxes(io_boxes))
    for p in points:
        p.setdefault("count", 1)
        p.setdefault("source", "inferred")
        p.setdefault("page", g.first_page(p["field"]) if p.get("field") else None)
        p.setdefault("label", g.label(p["field"]) if p.get("field") else "")
    rows = index_rows(g, [p for p in points if p.get("field")], review)

    # pid-to-kg's own QA errors and warnings belong in the review list too
    for iss in g.data.get("issues", []):
        if iss.get("severity") in ("error", "warning"):
            review.append(dict(tag=iss.get("node") or "", severity=f"pid-to-kg {iss['severity']}",
                               reason=f"{iss.get('code', '')}: {iss.get('message', '')}",
                               sheets=iss.get("sheet") or "", page=iss.get("page"),
                               bbox=" ".join(f"{v:.3f}" for v in iss.get("bbox") or [])))
    # one row per (tag, reason)
    seen, uniq = set(), []
    for r in review:
        k = (r["tag"], r["reason"])
        if k not in seen:
            seen.add(k); uniq.append(r)
    review = uniq

    counts = Counter()
    for p in points:
        counts[(p["system"], p["io"] or "?")] += p["count"]
    systems = sorted({s for s, _ in counts})
    types = ["AI", "AO", "DI", "DO"] + (["?"] if any(t == "?" for _, t in counts) else [])

    wb = Workbook()
    ws = wb.active; ws.title = "Instrument Index"
    write_sheet(ws, ["Tag", "Item", "ISA letters", "Variable", "Role", "Location", "Service", "Loop", "Loop type",
                     "Signal", "I/O type", "System", "Fail position", "Sheet(s)", "Page", "Confidence", "Role source"],
                [[r[k] for k in ("tag", "item", "letters", "variable", "role", "location", "service", "loop",
                                 "loop_type", "signal", "io", "system", "fail", "sheets", "page", "confidence",
                                 "role_source")]
                 for r in rows],
                [14, 11, 11, 16, 14, 12, 30, 12, 12, 11, 18, 10, 12, 14, 7, 11, 14],
                highlight=lambda r: r[10] in ("—",) or "?" in str(r[10]))

    ws = wb.create_sheet("IO Summary")
    head = ["System"] + types + ["Total"] + ([f"Total + {round(spare * 100)}% spare (rounded up per type)"] if spare else [])
    body = []
    for s in systems:
        vals = [counts.get((s, t), 0) for t in types]
        line = [s] + vals + [sum(vals)]
        if spare:
            line.append(sum(math.ceil(v * (1 + spare) - 1e-9) for v in vals))
        body.append(line)
    tot = [sum(r[i] for r in body) for i in range(1, len(head))]
    body.append(["All systems"] + tot)
    write_sheet(ws, head, body, [16] + [9] * (len(head) - 1))
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    ws.append([])
    ws.append(["I/O points"])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.append(["Field tag", "System", "I/O", "Direction", "Signal", "Purpose", "Path", "Count", "Page", "Source"])
    for c in ws[ws.max_row]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    for p in sorted(points, key=lambda p: (p["system"], p["io"] or "?", p["label"])):
        ws.append([p["label"], p["system"], p["io"] or "?", p["direction"], p["signal"], p["purpose"], p["path"],
                   p["count"], p["page"], p["source"]])
    ws.column_dimensions["G"].width = 40

    if io_boxes:
        ws = wb.create_sheet("Drawn vs Inferred")
        write_sheet(ws, ["Page", "I/O", "Boxes drawn", "Inferred from graph", "Difference"], comparison, [8, 8, 14, 20, 12])
        ws.append([])
        ws.append(["Page", "I/O", "Box tag", "Device", "Count", "System", "Description / path", "Status"])
        for c in ws[ws.max_row]:
            c.fill, c.font = HEAD_FILL, HEAD_FONT
        for r in detail:
            ws.append(r)
        for col, w in zip("ABCDEFGH", (8, 8, 16, 16, 8, 18, 40, 28)):
            ws.column_dimensions[col].width = w

    ws = wb.create_sheet("Loop List")
    loops = loop_rows(g)
    write_sheet(ws, ["Loop", "Type", "Variable", "Sensors", "Controllers", "Relays", "Final elements", "Description", "Sheet(s)"],
                [[r[k] for k in ("loop", "type", "variable", "sensors", "controllers", "relays", "finals", "description", "sheets")]
                 for r in loops],
                [12, 12, 14, 18, 16, 12, 18, 60, 16])

    ws = wb.create_sheet("Needs Review")
    review.sort(key=lambda r: (r["severity"] == "info", r["tag"]))
    write_sheet(ws, ["Tag", "Severity", "Reason", "Sheet(s)", "Page", "BBox (x0 y0 x1 y1)"],
                [[r["tag"], r["severity"], r["reason"], r["sheets"], r["page"], r["bbox"]] for r in review],
                [14, 16, 90, 14, 7, 26])

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return dict(out=str(out), instruments=len(rows), roles_read_from_tag=sum(r["role_source"] == "read from tag" for r in rows),
                io_points=sum(p["count"] for p in points),
                pages_using_drawn_boxes=sorted({r[0] for r in comparison}),
                io={f"{s} {t}": n for (s, t), n in sorted(counts.items())}, loops=len(loops), needs_review=len(review))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kg", type=Path, help="pid-to-kg output directory (kg/) or graph.json")
    ap.add_argument("--out", type=Path, help="output .xlsx (default: <kg>/instrument_index.xlsx)")
    ap.add_argument("--spare", type=float, default=0.0, help="spare fraction to add in the summary, e.g. 0.2")
    ap.add_argument("--io-boxes", type=Path,
                    help="io_boxes.json listing the AI/AO/DI/DO boxes drawn on each page "
                         "(default: <kg>/../io_boxes.json if it exists)")
    args = ap.parse_args()
    graph = args.kg / "graph.json" if args.kg.is_dir() else args.kg
    if not graph.exists():
        print(f"no graph.json at {graph}; run pid-to-kg first", file=sys.stderr)
        return 2
    out = args.out or graph.parent / "instrument_index.xlsx"
    boxes = args.io_boxes
    if boxes is None and (graph.parent.parent / "io_boxes.json").exists():
        boxes = graph.parent.parent / "io_boxes.json"
    print(json.dumps(build(graph, out, args.spare, boxes), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
