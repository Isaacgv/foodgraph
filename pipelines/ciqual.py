#!/usr/bin/env python
"""Extract per-100 g nutrient profiles for the seed ingredients from the CIQUAL 2025 table (Anses, Licence Ouverte / Etalab 2.0).

Values that CIQUAL gives as '-' (not available) stay empty; 'traces' and '< x' are kept as text in *_text columns and
treated as MISSING for sums (never as zero). Output: data/processed/nutrition.csv
"""
from __future__ import annotations

import csv
import json
import re
import warnings
from pathlib import Path

import openpyxl

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
FIELDS = {"kcal": r"^Energie, Règlement UE N° 1169 2011 \(kcal", "protein_g": r"^Protéines, N x 6.25", "carbs_g": r"^Glucides", "fat_g": r"^Lipides",
          "sugars_g": r"^Sucres \(g", "fiber_g": r"^Fibres alimentaires", "saturated_fat_g": r"^AG saturés", "salt_g": r"^Sel chlorure de sodium"}


def num(v) -> tuple[float | None, str]:
    t = re.sub(r"\s+", " ", str(v or "")).strip()
    if t in ("", "-"):
        return None, ""
    try:
        return float(t.replace(",", ".")), ""
    except ValueError:
        return None, t        # 'traces', '< 0,5': kept as text, not a number


def main() -> int:
    ings = json.loads((ROOT / "data/seed/ingredients.json").read_text())["ingredients"]
    wb = openpyxl.load_workbook(ROOT / "data/raw/ciqual_2025.xlsx", read_only=True)
    rows = list(wb[wb.sheetnames[0]].iter_rows(values_only=True))
    head = [re.sub(r"\s+", " ", str(h or "")) for h in rows[0]]
    col = {k: next(i for i, h in enumerate(head) if re.search(rx, h)) for k, rx in FIELDS.items()}
    by_code = {str(r[6]): r for r in rows[1:]}
    out = []
    for ing in ings:
        r = by_code[ing["ciqual"]]
        rec = {"ingredient_id": ing["id"], "ciqual_code": ing["ciqual"], "ciqual_name": re.sub(r"\s+", " ", str(r[7])), "basis_g": 100, "preparation_state": "as listed in CIQUAL"}
        for k, i in col.items():
            v, txt = num(r[i])
            rec[k], rec[k + "_text"] = ("" if v is None else v), txt
        out.append(rec)
    with open(ROOT / "data/processed/nutrition.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    missing = [(o["ingredient_id"], k) for o in out for k in FIELDS if o[k] == ""]
    print(f"{len(out)} profiles; missing/non-numeric values: {len(missing)}", missing[:12])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
