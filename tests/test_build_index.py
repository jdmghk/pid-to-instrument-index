"""Tests against a small hand-made graph in pid-to-kg's format.

sample_graph.json follows pid-to-kg's two-sheet test plant (TK-100, P-101,
FT-101/FIC-101/FY-101/FV-101, LT-200/LIC-200 cascade, SIC-101) plus a few extra
items that exercise the DO, DI and review paths. It is not real pid-to-kg output.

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
    assert summary["io"] == {"DCS AI": 2, "DCS AO": 2, "DCS DI": 2, "DCS DO": 1}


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
    assert rows[1][0] == "DCS" and rows[1][-1] == 11   # 3 + 3 + 3 + 2


def test_sample_is_valid_shape():
    g = json.loads(SAMPLE.read_text())
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
