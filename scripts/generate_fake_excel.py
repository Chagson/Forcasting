#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import random
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TOTAL_XLSX_PATH = DATA_DIR / "kolies_ausgang_fake.xlsx"
TOTAL_JSON_PATH = DATA_DIR / "kolies_ausgang_fake.json"
PRODUCT_XLSX_PATH = DATA_DIR / "produkt_kolies_fake.xlsx"
PRODUCT_JSON_PATH = DATA_DIR / "produkt_kolies_fake.json"

TOTAL_HEADERS = ["Datum", "Kolies_Ausgang"]
PRODUCT_HEADERS = [
    "Datum",
    "SKU",
    "Produkt",
    "Kategorie",
    "Kolies_Ausgang",
    "Promo_Aktiv",
    "Rabatt_Prozent",
]

PRODUCTS = [
    {"sku": "SKU-1001", "name": "Bio Limonade Mix", "category": "Getraenke", "base": 7600, "amp": 0.20, "peak": 30},
    {"sku": "SKU-1002", "name": "Snack Display", "category": "Snacks", "base": 6400, "amp": 0.14, "peak": 50},
    {"sku": "SKU-1003", "name": "Frische Aktionsware", "category": "Frische", "base": 7200, "amp": 0.24, "peak": 25},
    {"sku": "SKU-1004", "name": "Kaffee Palette", "category": "Haltbar", "base": 5600, "amp": 0.12, "peak": 47},
    {"sku": "SKU-1005", "name": "Drogerie Mischkarton", "category": "Nonfood", "base": 4800, "amp": 0.08, "peak": 12},
]

YEARS = 3


def seasonal_multiplier(week: int, peak: int, amplitude: float) -> float:
    return 1 + amplitude * math.cos((week - peak) / 52 * 2 * math.pi)


def build_product_rows() -> list[dict[str, object]]:
    random.seed(11)
    rows: list[dict[str, object]] = []
    start = date(2021, 1, 1)
    days = 365 * YEARS
    weekday_factors = [0.76, 0.86, 0.98, 1.08, 1.18, 0.9, 0.72]

    for idx in range(days):
        current = start + timedelta(days=idx)
        week = current.isocalendar().week
        weekday = weekday_factors[current.weekday()]
        holiday_push = 1.24 if week in [12, 13, 14, 49, 50, 51] else 1.0
        trend = 1 + idx / days * 0.08

        for product in PRODUCTS:
            season = seasonal_multiplier(week, int(product["peak"]), float(product["amp"]))
            promo_active = random.random() < 0.055
            discount = random.choice([10, 15, 20, 25, 30, 35]) if promo_active else 0
            lift = 1 + discount / 100 * (1.55 if season >= 1 else 1.15)
            noise = random.uniform(0.94, 1.06)
            value = float(product["base"]) * season * weekday * holiday_push * trend * lift * noise

            rows.append({
                "Datum": current.isoformat(),
                "SKU": product["sku"],
                "Produkt": product["name"],
                "Kategorie": product["category"],
                "Kolies_Ausgang": int(round(max(0, value))),
                "Promo_Aktiv": 1 if promo_active else 0,
                "Rabatt_Prozent": discount,
            })

    return rows


def build_total_rows(product_rows: list[dict[str, object]]) -> list[dict[str, object]]:
    totals: dict[str, int] = defaultdict(int)
    for row in product_rows:
        totals[str(row["Datum"])] += int(row["Kolies_Ausgang"])
    return [{"Datum": key, "Kolies_Ausgang": totals[key]} for key in sorted(totals)]


def column_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def cell_xml(row: int, col: int, value: object) -> str:
    ref = f"{column_name(col)}{row}"
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>'


def sheet_xml(rows: list[dict[str, object]], headers: list[str]) -> str:
    all_rows = [headers] + [[row[h] for h in headers] for row in rows]
    xml_rows = []
    for row_idx, values in enumerate(all_rows, 1):
        cells = "".join(cell_xml(row_idx, col_idx, value) for col_idx, value in enumerate(values, 1))
        xml_rows.append(f'<row r="{row_idx}">{cells}</row>')
    dimension = f"A1:{column_name(len(headers))}{len(all_rows)}"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="{dimension}"/><sheetData>{"".join(xml_rows)}</sheetData></worksheet>'
    )


def write_xlsx(path: Path, sheet_name: str, rows: list[dict[str, object]], headers: list[str]) -> None:
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>'
        ),
        "xl/worksheets/sheet1.xml": sheet_xml(rows, headers),
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)


def main() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    product_rows = build_product_rows()
    total_rows = build_total_rows(product_rows)

    write_xlsx(TOTAL_XLSX_PATH, "Kolies_Gesamt", total_rows, TOTAL_HEADERS)
    write_xlsx(PRODUCT_XLSX_PATH, "Produkt_Kolies", product_rows, PRODUCT_HEADERS)

    TOTAL_JSON_PATH.write_text(json.dumps(total_rows, indent=2), encoding="utf-8")
    PRODUCT_JSON_PATH.write_text(json.dumps(product_rows, indent=2), encoding="utf-8")
    print(json.dumps({
        "total_xlsx": str(TOTAL_XLSX_PATH),
        "product_xlsx": str(PRODUCT_XLSX_PATH),
        "total_rows": len(total_rows),
        "product_rows": len(product_rows),
    }))


if __name__ == "__main__":
    main()
