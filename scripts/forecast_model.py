#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
LOCAL_PYTHON = ROOT / ".python"
if LOCAL_PYTHON.exists():
    sys.path.insert(0, str(LOCAL_PYTHON))

TOTAL_XLSX_PATH = ROOT / "data" / "kolies_ausgang_fake.xlsx"
PRODUCT_XLSX_PATH = ROOT / "data" / "produkt_kolies_fake.xlsx"
NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
MODEL_CHOICES = ["xgboost", "lag7", "ensemble", "seasonal", "median28", "exp_smoothing"]
MODEL_LABELS = {
    "xgboost": "XGBoost",
    "lag7": "Lag 7 Tage",
    "ensemble": "Ensemble",
    "seasonal": "Saisonal",
    "median28": "Median 28 Tage",
    "exp_smoothing": "Exp. Smoothing",
}

try:
    import numpy as np
    import xgboost as xgb
except ImportError:
    np = None
    xgb = None


def parse_cell(cell: ET.Element) -> str:
    if cell.attrib.get("t") == "inlineStr":
        text = cell.find("x:is/x:t", NS)
        return text.text if text is not None and text.text is not None else ""
    value = cell.find("x:v", NS)
    return value.text if value is not None and value.text is not None else ""


def read_xlsx(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"{path} fehlt. Fuehre zuerst npm run generate:data aus.")

    with zipfile.ZipFile(path) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml")

    root = ET.fromstring(xml)
    rows = []
    for row in root.findall(".//x:sheetData/x:row", NS):
        rows.append([parse_cell(cell) for cell in row.findall("x:c", NS)])

    headers = rows[0]
    return [dict(zip(headers, values)) for values in rows[1:]]


def total_records() -> list[dict[str, object]]:
    return [
        {"date": str(row["Datum"]), "kolies": int(float(row["Kolies_Ausgang"]))}
        for row in read_xlsx(TOTAL_XLSX_PATH)
    ]


def product_rows() -> list[dict[str, object]]:
    rows = []
    for row in read_xlsx(PRODUCT_XLSX_PATH):
        rows.append({
            "date": str(row["Datum"]),
            "sku": str(row["SKU"]),
            "product": str(row["Produkt"]),
            "category": str(row["Kategorie"]),
            "kolies": int(float(row["Kolies_Ausgang"])),
            "promo": int(float(row["Promo_Aktiv"])),
            "discount": int(float(row["Rabatt_Prozent"])),
        })
    return rows


def product_records(sku: str) -> list[dict[str, object]]:
    rows = []
    for row in product_rows():
        if row["sku"] == sku:
            rows.append({
                "date": row["date"],
                "kolies": row["kolies"],
                "promo": row["promo"],
                "discount": row["discount"],
                "sku": row["sku"],
                "product": row["product"],
                "category": row["category"],
            })
    return rows


def list_products() -> dict[str, object]:
    products = {}
    for row in product_rows():
        products[str(row["sku"])] = {
            "sku": str(row["sku"]),
            "name": str(row["product"]),
            "category": str(row["category"]),
        }
    return {"products": sorted(products.values(), key=lambda item: item["sku"])}


def moving_median(values: list[float], window: int) -> list[float]:
    output = []
    for idx in range(len(values)):
        start = max(0, idx - window)
        sample = values[start:idx] or values[max(0, idx - 1):idx + 1] or [values[idx]]
        output.append(statistics.median(sample))
    return output


def clean_values(records: list[dict[str, object]], use_promo_cleanup: bool) -> list[float]:
    values = [float(row["kolies"]) for row in records]
    if not use_promo_cleanup:
        return values

    prelim = moving_median(values, 28)
    return [
        prelim[idx] if int(row.get("promo", 0)) == 1 else values[idx]
        for idx, row in enumerate(records)
    ]


def seasonal_prediction(train_records: list[dict[str, object]], target_date: datetime, use_promo_cleanup: bool) -> float:
    cleaned = clean_values(train_records, use_promo_cleanup)
    if not cleaned:
        return 1.0

    trend = statistics.median(cleaned[-28:] or cleaned)
    global_median = statistics.median(cleaned)
    weekday_buckets: dict[int, list[float]] = defaultdict(list)
    week_buckets: dict[int, list[float]] = defaultdict(list)

    for row, value in zip(train_records, cleaned):
        current = datetime.fromisoformat(str(row["date"]))
        weekday_buckets[current.weekday()].append(value / global_median)
        week_buckets[current.isocalendar().week].append(value / global_median)

    weekday_index = {key: statistics.median(val) for key, val in weekday_buckets.items()}
    week_index = {key: statistics.median(val) for key, val in week_buckets.items()}
    weekday_factor = weekday_index.get(target_date.weekday(), 1.0)
    season_factor = week_index.get(target_date.isocalendar().week, 1.0)
    return max(1.0, trend * weekday_factor * season_factor)


def lag7_prediction(train_records: list[dict[str, object]], _target_date: datetime, _use_promo_cleanup: bool) -> float:
    if len(train_records) >= 7:
        return float(train_records[-7]["kolies"])
    return statistics.median(float(row["kolies"]) for row in train_records) if train_records else 1.0


def moving_average_prediction(train_records: list[dict[str, object]], _target_date: datetime, use_promo_cleanup: bool) -> float:
    cleaned = clean_values(train_records, use_promo_cleanup)
    return statistics.median(cleaned[-28:] or cleaned or [1.0])


def exp_smoothing_prediction(train_records: list[dict[str, object]], _target_date: datetime, use_promo_cleanup: bool) -> float:
    cleaned = clean_values(train_records, use_promo_cleanup)
    if not cleaned:
        return 1.0
    alpha = 0.28
    level = cleaned[0]
    for value in cleaned[1:]:
        level = alpha * value + (1 - alpha) * level
    return max(1.0, level)


def feature_row(records: list[dict[str, object]], idx: int, target_date: datetime) -> list[float]:
    current_week = target_date.isocalendar().week
    values = [float(row["kolies"]) for row in records]

    def lag(days: int) -> float:
        pos = idx - days
        if pos >= 0:
            return values[pos]
        return statistics.median(values[:idx] or values or [1.0])

    recent = values[max(0, idx - 28):idx] or values[:idx] or values or [1.0]
    recent7 = values[max(0, idx - 7):idx] or recent
    return [
        float(target_date.weekday()),
        float(current_week),
        math.sin(2 * math.pi * target_date.weekday() / 7),
        math.cos(2 * math.pi * target_date.weekday() / 7),
        math.sin(2 * math.pi * current_week / 52),
        math.cos(2 * math.pi * current_week / 52),
        lag(1),
        lag(7),
        lag(14),
        lag(28),
        statistics.mean(recent7),
        statistics.median(recent),
        float(records[idx].get("promo", 0)) if idx < len(records) else 0.0,
        float(records[idx].get("discount", 0)) if idx < len(records) else 0.0,
    ]


def train_xgboost_model(train_records: list[dict[str, object]], use_promo_cleanup: bool):
    if xgb is None or np is None:
        return None
    if len(train_records) < 60:
        return None

    cleaned = clean_values(train_records, use_promo_cleanup)
    train = [dict(row) for row in train_records]
    for row, value in zip(train, cleaned):
        row["kolies"] = value

    start_idx = min(28, max(7, len(train) // 10))
    x_train = []
    y_train = []
    for idx in range(start_idx, len(train)):
        current = datetime.fromisoformat(str(train[idx]["date"]))
        x_train.append(feature_row(train, idx, current))
        y_train.append(float(train[idx]["kolies"]))

    if len(x_train) < 30:
        return None

    matrix = xgb.DMatrix(np.array(x_train), label=np.array(y_train))
    return xgb.train(
        {
            "objective": "reg:squarederror",
            "max_depth": 3,
            "eta": 0.08,
            "subsample": 0.9,
            "colsample_bytree": 0.9,
            "seed": 42,
            "nthread": 1,
        },
        matrix,
        num_boost_round=55,
        verbose_eval=False,
    )


def predict_xgboost_model(model, train_records: list[dict[str, object]], target_date: datetime, future_row: dict[str, object] | None = None) -> float:
    if model is None or xgb is None or np is None:
        return lag7_prediction(train_records, target_date, False)
    feature_records = train_records
    if future_row is not None:
        feature_records = [*train_records, future_row]
    target = feature_row(feature_records, len(train_records), target_date)
    return float(model.predict(xgb.DMatrix(np.array([target])))[0])


def xgboost_prediction(train_records: list[dict[str, object]], target_date: datetime, use_promo_cleanup: bool) -> float:
    model = train_xgboost_model(train_records, use_promo_cleanup)
    if model is None:
        return seasonal_prediction(train_records, target_date, use_promo_cleanup)
    return predict_xgboost_model(model, train_records, target_date)


def model_prediction(model: str, train_records: list[dict[str, object]], target_date: datetime, use_promo_cleanup: bool) -> float:
    predictions = {
        "seasonal": seasonal_prediction,
        "lag7": lag7_prediction,
        "median28": moving_average_prediction,
        "exp_smoothing": exp_smoothing_prediction,
        "xgboost": xgboost_prediction,
    }
    if model == "ensemble":
        values = [
            seasonal_prediction(train_records, target_date, use_promo_cleanup),
            lag7_prediction(train_records, target_date, use_promo_cleanup),
            moving_average_prediction(train_records, target_date, use_promo_cleanup),
        ]
        return statistics.mean(values)
    return predictions.get(model, seasonal_prediction)(train_records, target_date, use_promo_cleanup)


def compute_backtest(records: list[dict[str, object]], use_promo_cleanup: bool, model: str, tolerance_pct: float) -> list[dict[str, object]]:
    xgb_model = None
    for idx, row in enumerate(records):
        current = datetime.fromisoformat(str(row["date"]))
        train_records = records[:idx]
        if model == "xgboost":
            if idx < 60:
                predicted = lag7_prediction(train_records, current, use_promo_cleanup)
            else:
                if xgb_model is None or idx % 30 == 0:
                    xgb_model = train_xgboost_model(train_records, use_promo_cleanup)
                predicted = predict_xgboost_model(xgb_model, train_records, current)
        else:
            predicted = model_prediction(model, train_records, current, use_promo_cleanup)

        row["predicted"] = round(max(1.0, predicted), 1)
        row["baseline"] = row["predicted"]
        row["errorPct"] = round((float(row["kolies"]) - row["predicted"]) / max(1.0, float(row["kolies"])) * 100, 1)
        row["absErrorPct"] = abs(row["errorPct"])
        row["bad"] = row["absErrorPct"] > tolerance_pct
        row["weekday"] = current.strftime("%A")
        row["week"] = f"{current.isocalendar().year}-KW{current.isocalendar().week:02d}"
    return records


def compute_holdout(records: list[dict[str, object]], use_promo_cleanup: bool, model: str, tolerance_pct: float, test_year: int) -> list[dict[str, object]]:
    train_records = [
        dict(row)
        for row in records
        if datetime.fromisoformat(str(row["date"])).year < test_year
    ]
    test_records = [
        dict(row)
        for row in records
        if datetime.fromisoformat(str(row["date"])).year == test_year
    ]
    if not train_records or not test_records:
        raise ValueError(f"Holdout {test_year} braucht Trainingsdaten vor {test_year} und Testdaten in {test_year}.")

    working = [dict(row) for row in train_records]
    xgb_model = train_xgboost_model(working, use_promo_cleanup) if model == "xgboost" else None
    output = []

    for row in test_records:
        current = datetime.fromisoformat(str(row["date"]))
        future_row = {
            "date": row["date"],
            "kolies": statistics.median(float(item["kolies"]) for item in working[-28:]),
            "promo": row.get("promo", 0),
            "discount": row.get("discount", 0),
        }
        if model == "xgboost":
            predicted = predict_xgboost_model(xgb_model, working, current, future_row=future_row)
        else:
            predicted = model_prediction(model, working, current, use_promo_cleanup)

        predicted = max(1.0, predicted)
        row["predicted"] = round(predicted, 1)
        row["baseline"] = row["predicted"]
        row["errorPct"] = round((float(row["kolies"]) - row["predicted"]) / max(1.0, float(row["kolies"])) * 100, 1)
        row["absErrorPct"] = abs(row["errorPct"])
        row["bad"] = row["absErrorPct"] > tolerance_pct
        row["weekday"] = current.strftime("%A")
        row["week"] = f"{current.isocalendar().year}-KW{current.isocalendar().week:02d}"
        output.append(row)

        next_working_row = dict(row)
        next_working_row["kolies"] = round(predicted)
        working.append(next_working_row)

    return output


def future_baseline(records: list[dict[str, object]], days: int, model: str, use_promo_cleanup: bool) -> list[dict[str, object]]:
    last_date = datetime.fromisoformat(str(records[-1]["date"]))
    working = [dict(row) for row in records]

    rows = []
    for idx in range(1, days + 1):
        current = last_date + timedelta(days=idx)
        base = model_prediction(model, working, current, use_promo_cleanup)
        rows.append({
            "date": current.date().isoformat(),
            "week": f"{current.isocalendar().year}-KW{current.isocalendar().week:02d}",
            "baseline": round(base, 1),
        })
        working.append({"date": current.date().isoformat(), "kolies": round(base), "promo": 0, "discount": 0})
    return rows


def model_comparison(history: list[dict[str, object]]) -> list[dict[str, object]]:
    output = []
    for row in history:
        output.append({
            "date": row["date"],
            "actual": int(row["kolies"]),
            "predicted": float(row["predicted"]),
            "errorPct": float(row["errorPct"]),
            "bad": bool(row["bad"]),
        })
    return output


def source_preview(records: list[dict[str, object]], mode: str) -> list[dict[str, object]]:
    preview = []
    for row in records:
        item = {
            "Datum": row["date"],
            "Kolies_Ausgang": int(row["kolies"]),
        }
        if mode == "product":
            item["SKU"] = row.get("sku", "")
            item["Produkt"] = row.get("product", "")
            item["Kategorie"] = row.get("category", "")
            item["Promo_Aktiv"] = int(row.get("promo", 0))
            item["Rabatt_Prozent"] = int(row.get("discount", 0))
        preview.append(item)
    return preview


def average(values: list[float], fallback: float) -> float:
    return sum(values) / len(values) if values else fallback


def promo_lift(history: list[dict[str, object]]) -> float:
    lifts = [
        float(row["kolies"]) / max(1.0, float(row["baseline"]))
        for row in history
        if int(row.get("promo", 0)) == 1
    ]
    return round(max(1.05, min(2.8, average(lifts, 1.25))), 3)


def forecast(args: argparse.Namespace) -> dict[str, object]:
    mode = args.mode
    records = product_records(args.product) if mode == "product" else total_records()
    if not records:
        raise ValueError(f"Keine Daten fuer {args.product}")

    if args.evaluation == "holdout2023":
        history = compute_holdout(
            records,
            use_promo_cleanup=mode == "product",
            model=args.model,
            tolerance_pct=args.tolerance_pct,
            test_year=2023,
        )
    else:
        history = compute_backtest(
            records,
            use_promo_cleanup=mode == "product",
            model=args.model,
            tolerance_pct=args.tolerance_pct,
        )
    future = future_baseline(history, args.days, args.model, use_promo_cleanup=mode == "product")
    event_index = max(0, min(args.days - 1, args.event_day - 1))
    mean_baseline = statistics.mean(float(row["baseline"]) for row in history)
    comparison = model_comparison(history)
    mape = statistics.mean(abs(float(row["errorPct"])) for row in comparison)
    lift = promo_lift(history) if mode == "product" else 1.0

    for idx, row in enumerate(future):
        forecast_value = float(row["baseline"])
        label = "Baseline"
        is_high_season = forecast_value >= mean_baseline

        if idx == event_index:
            season_multiplier = 1.1 if is_high_season else 0.92
            forecast_value *= 1 + (args.event_uplift / 100 * season_multiplier)
            if mode == "product":
                forecast_value *= lift
                label = "Produkt-Promo"
            else:
                label = "Aktions-/Sondereffekt"
        elif idx in [event_index + 1, event_index + 2, event_index + 3]:
            dip = args.pull_forward * (0.68 if idx == event_index + 1 else 0.34 if idx == event_index + 2 else 0.18)
            forecast_value *= max(0.55, 1 - dip)
            label = "Nachlauf-Dip"

        row["forecast"] = round(forecast_value, 1)
        row["isHighSeason"] = is_high_season
        row["event"] = label

    if mode == "product":
        meta = {
            "name": str(history[0].get("product", args.product)),
            "unit": "Kolies",
            "sku": args.product,
            "category": str(history[0].get("category", "")),
            "modeLabel": "Produktbasiert",
        }
        excel_file = "/data/produkt_kolies_fake.xlsx"
    else:
        meta = {
            "name": "Kolies Ausgang gesamt",
            "unit": "Kolies",
            "modeLabel": "Kolies gesamt",
        }
        excel_file = "/data/kolies_ausgang_fake.xlsx"

    return {
        "mode": mode,
        "series": meta,
        "parameters": {
            "days": args.days,
            "eventDay": args.event_day,
            "eventUplift": args.event_uplift,
            "pullForward": args.pull_forward,
            "product": args.product,
            "model": args.model,
            "tolerancePct": args.tolerance_pct,
            "evaluation": args.evaluation,
        },
        "summary": {
            "meanBaseline": round(mean_baseline, 1),
            "lastActual": int(history[-1]["kolies"]),
            "mape": round(mape, 1),
            "badRows": sum(1 for row in comparison if row["bad"]),
            "tolerancePct": args.tolerance_pct,
            "promoLift": lift,
        },
        "history": history[-120:],
        "forecast": future,
        "comparison": comparison,
        "sourceRows": source_preview(history, mode),
        "excelFile": excel_file,
    }


def compare_models(args: argparse.Namespace) -> dict[str, object]:
    rows = []
    for model in MODEL_CHOICES:
        records = product_records(args.product) if args.mode == "product" else total_records()
        if args.evaluation == "holdout2023":
            history = compute_holdout(
                records,
                use_promo_cleanup=args.mode == "product",
                model=model,
                tolerance_pct=args.tolerance_pct,
                test_year=2023,
            )
        else:
            history = compute_backtest(
                records,
                use_promo_cleanup=args.mode == "product",
                model=model,
                tolerance_pct=args.tolerance_pct,
            )
        comparison = model_comparison(history)
        mape = statistics.mean(abs(float(row["errorPct"])) for row in comparison)
        bad_rows = sum(1 for row in comparison if row["bad"])
        rows.append({
            "model": model,
            "label": MODEL_LABELS[model],
            "mape": round(mape, 1),
            "badRows": bad_rows,
            "rows": len(comparison),
            "score": round(mape + bad_rows / max(1, len(comparison)) * 10, 2),
        })

    rows.sort(key=lambda row: (row["mape"], row["badRows"]))
    return {
        "mode": args.mode,
        "product": args.product,
        "tolerancePct": args.tolerance_pct,
        "evaluation": args.evaluation,
        "models": rows,
        "best": rows[0] if rows else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list-products", action="store_true")
    parser.add_argument("--compare-models", action="store_true")
    parser.add_argument("--mode", choices=["total", "product"], default="total")
    parser.add_argument("--product", default="SKU-1001")
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--event-day", type=int, default=14)
    parser.add_argument("--event-uplift", type=float, default=18)
    parser.add_argument("--pull-forward", type=float, default=0.12)
    parser.add_argument("--model", choices=MODEL_CHOICES, default="ensemble")
    parser.add_argument("--tolerance-pct", type=float, default=5)
    parser.add_argument("--evaluation", choices=["rolling", "holdout2023"], default="rolling")
    args = parser.parse_args()

    if args.list_products:
        result = list_products()
    elif args.compare_models:
        result = compare_models(args)
    else:
        result = forecast(args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
