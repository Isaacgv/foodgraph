#!/usr/bin/env python
"""Compact searchable index of ALL CIQUAL 2025 foods (name, group, nutrient values) for on-demand discovery. Same licence as the table (Etalab 2.0)."""
from __future__ import annotations

import json
import re
import sys
import warnings
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ciqual import FIELDS, num  # noqa: E402

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    wb = openpyxl.load_workbook(ROOT / "data/raw/ciqual_2025.xlsx", read_only=True)
    rows = list(wb[wb.sheetnames[0]].iter_rows(values_only=True))
    head = [re.sub(r"\s+", " ", str(h or "")) for h in rows[0]]
    col = {k: next(i for i, h in enumerate(head) if re.search(rx, h)) for k, rx in FIELDS.items()}
    out = []
    for r in rows[1:]:
        vals, texts = {}, {}
        for k, i in col.items():
            v, t = num(r[i])
            if v is not None:
                vals[k] = v
            elif t:
                texts[k] = t
        out.append({"code": str(r[6]), "name": re.sub(r"\s+", " ", str(r[7])), "sci": re.sub(r"\s+", " ", str(r[8] or "")).strip(), "group": re.sub(r"\s+", " ", str(r[4] or r[3] or "")), "values": vals, "texts": texts})
    (ROOT / "data/processed/ciqual_index.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(len(out), "foods indexed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
