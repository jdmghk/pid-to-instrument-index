"""Tests against a small hand-made graph in pid-to-kg's format.

sample_graph.json follows pid-to-kg's two-sheet test plant (TK-100, P-101,
FT-101/FIC-101/FY-101/FV-101, LT-200/LIC-200 cascade, SIC-101) plus extra items
that exercise the DO, DI and review paths, and Pahala-style tags with 6-digit or
dotted loop numbers (LT-040101, FIT-100.002) that pid-to-kg leaves unparsed.
It is not real pid-to-kg output.

Run:  pytest tests/
"""

import json
import sys
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import build_index  # noqa: E402

SAMPLE = HERE / "sample_graph.json"


def run(tmp_path, spare=0.0):
    out = tmp_path / "index.xlsx"
    summary = build_index.build(SAMPLE, out, spare)
    return summary, load_workbook(out)


def index_row(wb, tag):
    ws = wb["Instrument Index"]
    head = [c.value for c in ws[1]]
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[0] == tag:
            return dict(zip(head, r))
    raise KeyError(tag)


def test_io_counts(tmp_path):
    summary, _ = run(tmp_path)
    assert summary["io"] == {"DCS AI": 3, "DCS AO": 3, "DCS DI": 3, "DCS DO": 2}


def test_transmitter_is_ai(tmp_path):
    _, wb = run(tmp_path)
    assert index_row(wb, "FT-101")["I/O type"] == "AI"
    assert index_row(wb, "LT-200")["System"] == "DCS"


def test_control_valve_ao_through_relay(tmp_path):
    _, wb = run(tmp_path)
    assert index_row(wb, "FY-101")["I/O type"] == "AO"
    assert index_row(wb, "FV-101")["I/O type"] == "via FY-101 (AO)"


def test_on_off_valve_do_and_limit_switch_di(tmp_path):
    _, wb = run(tmp_path)
    assert index_row(wb, "XY-201")["I/O type"] == "DO"
    assert index_row(wb, "ZSC-201")["I/O type"] == "DI"


def test_soft_and_local_items_have_no_io(tmp_path):
    _, wb = run(tmp_path)
    assert index_row(wb, "FIC-101")["I/O type"] == "soft (DCS)"
    assert index_row(wb, "PI-102")["I/O type"] == "local only"


def test_review_catches_problems(tmp_path):
    _, wb = run(tmp_path)
    reasons = {(r[0], r[2]) for r in wb["Needs Review"].iter_rows(min_row=2, values_only=True)}
    tags = {t for t, _ in reasons}
    assert "PT-205" in tags            # transmitter with no signal line
    assert "TT-206" in tags            # unknown location, low confidence
    assert "LSLL-201" in tags          # hardwired trip, info
    assert "P02.OPC1" in tags          # pid-to-kg QA warning passed through


def test_spare_rounds_up_per_type(tmp_path):
    _, wb = run(tmp_path, spare=0.2)
    rows = list(wb["IO Summary"].iter_rows(values_only=True))
    col = [i for i, h in enumerate(rows[0]) if h and str(h).startswith("Total +")][0]
    assert rows[1][0] == "DCS" and rows[1][col] == 15   # 4 + 4 + 4 + 3


def test_sample_is_valid_shape():
    g = json.loads(SAMPLE.read_text())
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])


def test_unparsed_tags_are_read_from_the_tag(tmp_path):
    _, wb = run(tmp_path)
    lt = index_row(wb, "LT-040101")
    assert lt["Role"] == "transmitter" and lt["I/O type"] == "AI" and lt["Role source"] == "read from tag"
    assert index_row(wb, "LSH-040103")["I/O type"] == "DI"
    assert index_row(wb, "FIT-100.002")["ISA letters"] == "FIT"


def test_controller_to_vfd_is_ao(tmp_path):
    _, wb = run(tmp_path)
    assert index_row(wb, "VFD-040121")["I/O type"] == "AO"


def test_controller_to_pump_without_drive_is_flagged(tmp_path):
    _, wb = run(tmp_path)
    rows = [r for r in wb["Needs Review"].iter_rows(min_row=2, values_only=True) if r[0] == "LCH-001"]
    assert rows and "no drive drawn" in rows[0][2]


def test_parsed_fallback_tags_are_not_flagged_as_non_isa(tmp_path):
    _, wb = run(tmp_path)
    tags = {r[0] for r in wb["Needs Review"].iter_rows(min_row=2, values_only=True)
            if "doesn't parse" in (r[2] or "")}
    assert "LT-040101" not in tags


def test_read_tag_handles_real_world_numbering():
    assert build_index.read_tag("LIT-100.114A")[2] == "transmitter"
    assert build_index.read_tag("LDAH-100.124")[1] == "differential level"
    assert build_index.read_tag("ZSC-040101")[2] == "switch"
    assert build_index.read_tag("VFD-040121") is None


def test_one_wire_per_transmitter_even_with_two_soft_functions(tmp_path):
    summary, wb = run(tmp_path)
    points = [r for r in wb["IO Summary"].iter_rows(values_only=True) if r[0] == "LT-040101"]
    assert len(points) == 1 and "LAL-040101" in points[0][6]


def test_drive_in_a_panel_still_gets_its_speed_reference(tmp_path):
    _, wb = run(tmp_path)
    assert index_row(wb, "VFD-040121")["I/O type"] == "AO"


def test_panel_hand_switch_is_hardwired_not_io(tmp_path):
    summary, wb = run(tmp_path)
    assert "MAIN_PANEL DO" not in summary["io"]
    reasons = [r[2] for r in wb["Needs Review"].iter_rows(min_row=2, values_only=True) if r[0] == "HS-040111"]
    assert reasons and "hardwired" in reasons[0]


def test_status_point_without_a_line_is_hinted(tmp_path):
    _, wb = run(tmp_path)
    reasons = [r[2] for r in wb["Needs Review"].iter_rows(min_row=2, values_only=True) if r[0] == "YI-040111A"]
    assert reasons and "motor starter" in reasons[0]


def test_drawn_boxes_replace_inference_on_their_page(tmp_path):
    boxes = tmp_path / "io_boxes.json"
    boxes.write_text(json.dumps({"pages": [{"page": 2, "boxes_drawn": True, "boxes": [
        {"io": "AI", "tag": "LIR-040101", "device": "LT-040101", "system": "DCS", "description": "Level"},
        {"io": "DI", "tag": "YI-040111A", "device": "", "system": "DCS", "description": "Mixer running"},
        {"io": "AO", "tag": "FIC-040121", "device": "VFD-040121", "system": "DCS", "description": "Pump speed", "count": 2},
    ]}]}))
    out = tmp_path / "index.xlsx"
    summary = build_index.build(SAMPLE, out, 0.0, boxes)
    wb = load_workbook(out)
    assert summary["pages_using_drawn_boxes"] == [2]
    # page 1 keeps its inferred points; page 2 now counts only the drawn boxes
    assert summary["io"]["DCS AO"] == 2 + 2          # FY-101 and P-101 on page 1, plus 2 drawn (typical x2)
    detail = [r for r in wb["Drawn vs Inferred"].iter_rows(values_only=True)]
    statuses = {(r[2], r[7]) for r in detail if r and r[7]}
    assert ("YI-040111A", "drawn only (graph missed it)") in statuses
    assert ("LIR-040101", "also inferred") in statuses
