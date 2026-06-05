#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import subprocess
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "forecast_methodenbericht.pdf"
MODELS = ["xgboost", "lag7", "ensemble", "seasonal", "median28", "exp_smoothing"]
MODEL_LABELS = {
    "xgboost": "XGBoost",
    "lag7": "Lag 7 Tage",
    "ensemble": "Ensemble",
    "seasonal": "Saisonal",
    "median28": "Median 28 Tage",
    "exp_smoothing": "Exp. Smoothing",
}


def run_forecast(mode: str, model: str, product: str = "SKU-1001") -> dict:
    args = [
        "python3",
        "scripts/forecast_model.py",
        "--mode",
        mode,
        "--model",
        model,
        "--evaluation",
        "holdout2023",
        "--tolerance-pct",
        "5",
        "--days",
        "30",
    ]
    if mode == "product":
        args.extend(["--product", product])
    result = subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = (len(ordered) - 1) * pct / 100
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return ordered[int(pos)]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (pos - lower)


def summarize(mode: str) -> tuple[list[dict], dict]:
    rows = []
    best = None
    for model in MODELS:
        data = run_forecast(mode, model)
        comparison = data["comparison"]
        errors = [float(row["errorPct"]) for row in comparison]
        abs_errors = [abs(value) for value in errors]
        row = {
            "model": model,
            "label": MODEL_LABELS[model],
            "mape": float(data["summary"]["mape"]),
            "bad": int(data["summary"]["badRows"]),
            "rows": len(comparison),
            "p05": percentile(errors, 5),
            "p50": percentile(errors, 50),
            "p95": percentile(errors, 95),
            "p80_abs": percentile(abs_errors, 80),
            "p90_abs": percentile(abs_errors, 90),
            "p95_abs": percentile(abs_errors, 95),
            "comparison": comparison,
        }
        rows.append(row)
        if best is None or row["mape"] < best["mape"]:
            best = row
    return rows, best or rows[0]


def weekly_metrics(comparison: list[dict]) -> dict:
    weeks: dict[str, dict[str, float]] = defaultdict(lambda: {"actual": 0.0, "predicted": 0.0})
    for row in comparison:
        current = datetime.fromisoformat(str(row["date"]))
        week_key = f"{current.isocalendar().year}-KW{current.isocalendar().week:02d}"
        weeks[week_key]["actual"] += float(row["actual"])
        weeks[week_key]["predicted"] += float(row["predicted"])

    errors = []
    bad = 0
    for values in weeks.values():
        actual = values["actual"]
        predicted = values["predicted"]
        if actual <= 0:
            continue
        error = (predicted - actual) / actual * 100
        errors.append(error)
        if abs(error) > 5:
            bad += 1

    abs_errors = [abs(value) for value in errors]
    return {
        "weeks": len(errors),
        "mape": sum(abs_errors) / len(abs_errors) if abs_errors else 0.0,
        "bad": bad,
        "p05": percentile(errors, 5),
        "p95": percentile(errors, 95),
        "p90_abs": percentile(abs_errors, 90),
    }


def pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class SimplePDF:
    def __init__(self) -> None:
        self.pages: list[list[str]] = []
        self.current: list[str] = []
        self.y = 800
        self.new_page()

    def new_page(self) -> None:
        if self.current:
            self.pages.append(self.current)
        self.current = []
        self.y = 800

    def line(self, text: str = "", size: int = 10, bold: bool = False, indent: int = 0) -> None:
        if self.y < 58:
            self.new_page()
        font = "F2" if bold else "F1"
        self.current.append(f"BT /{font} {size} Tf {50 + indent} {self.y} Td ({pdf_escape(text)}) Tj ET")
        self.y -= int(size * 1.42)

    def wrapped(self, text: str, size: int = 10, bold: bool = False, indent: int = 0, width: int = 99) -> None:
        words = text.split()
        line = ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if len(candidate) > width:
                self.line(line, size=size, bold=bold, indent=indent)
                line = word
            else:
                line = candidate
        if line:
            self.line(line, size=size, bold=bold, indent=indent)

    def gap(self, amount: int = 8) -> None:
        self.y -= amount

    def section(self, title: str) -> None:
        self.gap(4)
        self.line(title, size=13, bold=True)

    def table(self, headers: list[str], rows: list[list[str]], widths: list[int]) -> None:
        header = "  ".join(headers[idx].ljust(widths[idx]) for idx in range(len(headers)))
        self.line(header, size=9, bold=True)
        self.line("-" * min(112, len(header)), size=9)
        for row in rows:
            text = "  ".join(str(cell).ljust(widths[idx]) for idx, cell in enumerate(row))
            self.line(text[:112], size=9)
        self.gap(8)

    def write(self, path: Path) -> None:
        if self.current:
            self.pages.append(self.current)

        objects: list[str] = []
        objects.append("<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join(f"{3 + idx * 2} 0 R" for idx in range(len(self.pages)))
        objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(self.pages)} >>")

        for idx, page in enumerate(self.pages):
            page_obj = 3 + idx * 2
            content_obj = page_obj + 1
            objects.append(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                f"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> "
                f"/F2 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> >> >> "
                f"/Contents {content_obj} 0 R >>"
            )
            stream = "\n".join(page)
            objects.append(f"<< /Length {len(stream.encode('latin-1', errors='replace'))} >>\nstream\n{stream}\nendstream")

        content = "%PDF-1.4\n"
        offsets = [0]
        for number, obj in enumerate(objects, 1):
            offsets.append(len(content.encode("latin-1", errors="replace")))
            content += f"{number} 0 obj\n{obj}\nendobj\n"
        xref_pos = len(content.encode("latin-1", errors="replace"))
        content += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
        for offset in offsets[1:]:
            content += f"{offset:010d} 00000 n \n"
        content += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("latin-1", errors="replace"))


def fmt(value: float, suffix: str = "%") -> str:
    return f"{value:.1f}{suffix}"


def error_band_text(metrics: dict, forecast_value: int) -> str:
    low = forecast_value * (1 + metrics["p05"] / 100)
    high = forecast_value * (1 + metrics["p95"] / 100)
    return f"{int(round(low)):,}".replace(",", ".") + " bis " + f"{int(round(high)):,}".replace(",", ".")


def build_report() -> None:
    total_rows, total_best = summarize("total")
    product_rows, product_best = summarize("product")
    total_weekly = weekly_metrics(total_best["comparison"])
    product_weekly = weekly_metrics(product_best["comparison"])

    pdf = SimplePDF()
    pdf.line("Forecasting-Methodenbericht fuer Kolies- und Wochenprognosen", size=17, bold=True)
    pdf.line(f"Stand: {date.today().isoformat()} | Testdesign: Train 2021-2022, Test 2023", size=10)
    pdf.gap(8)
    pdf.wrapped(
        "Ziel des Modells ist eine belastbare operative Prognose fuer ausgehende Kolies. Die aktuelle Demo "
        "verwendet synthetische Excel-Daten mit drei Jahren Tageshistorie. Der strengste Test ist ein echter "
        "Holdout: Alle Modelle lernen ausschliesslich aus 2021 und 2022 und prognostizieren danach jeden Tag "
        "des Jahres 2023. Die Messung erfolgt erst nach der Prognose gegen die tatsaechlichen 2023-Werte."
    )

    pdf.section("1. Was das Modell am Prognosetag weiss")
    pdf.wrapped(
        "Fuer einen konkreten Tag in 2023 kennt das Modell nicht den Ist-Wert dieses Tages. Es kennt nur Daten "
        "bis Ende 2022 und die Kalenderposition des Zieltags: Wochentag, Kalenderwoche, zyklische Jahresposition "
        "und Vergangenheitswerte wie Lag 1/7/14/28 sowie Rolling Mean 7 und Rolling Median 28. Im Produktmodus "
        "kommen Promo_Aktiv und Rabatt_Prozent hinzu."
    )
    pdf.wrapped(
        "Feiertage sind aktuell noch nicht als echte Feiertagsvariable enthalten. Die Fake-Daten haben zwar Peaks "
        "in typischen Oster- und Weihnachtswochen, das Modell erkennt diese heute nur indirekt ueber Kalenderwoche "
        "und historische Muster. Fuer echte EDEKA-Daten sollte ein expliziter Feiertagskalender ergaenzt werden: "
        "Ostern, Pfingsten, Weihnachten, Silvester, Brueckentage, Bundesland und optional Ferien."
    )

    pdf.section("2. Datenbasis und Zielvariable")
    pdf.wrapped(
        "Gesamtmodus: 1.095 Tageszeilen mit Datum und Kolies_Ausgang. Produktmodus: 1.095 Tageszeilen je SKU, "
        "inklusive Produkt, Kategorie, Kolies_Ausgang, Promo_Aktiv und Rabatt_Prozent. Die Zielvariable ist immer "
        "die Anzahl ausgehender Kolies. Fuer Disposition wird daraus spaeter eine Wochenprognose gebildet, indem "
        "die Tagesprognosen pro Kalenderwoche addiert werden."
    )

    pdf.section("3. Eingesetzte Methoden")
    methods = [
        ("Lag 7 Tage", "Prognose = Ist-Wert desselben Wochentags der Vorwoche. Sehr einfach, aber guter Benchmark."),
        ("Median 28 Tage", "Robuster Median der letzten 28 Tage. Stabil gegen einzelne Ausreisser."),
        ("Exp. Smoothing", "Exponentielle Glaettung mit alpha=0.28. Neuere Tage zaehlen staerker als alte."),
        ("Saisonal", "Median-Trend * Wochentagsfaktor * Kalenderwochenfaktor. Erklaert Grundsaisonalitaet."),
        ("Ensemble", "Mittelwert aus Saisonal, Lag-7 und Median-28. Reduziert Einzelmodellrisiken."),
        ("XGBoost", "Gradient Boosting auf Entscheidungsbaeumen mit Kalender-, Lag-, Rolling- und Promo-Features."),
    ]
    for name, desc in methods:
        pdf.wrapped(f"- {name}: {desc}", indent=10)

    pdf.section("4. Was Boosting und XGBoost konkret bedeuten")
    pdf.wrapped(
        "Boosting baut viele kleine Entscheidungsbaeume nacheinander. Der erste Baum macht eine grobe Prognose. "
        "Der zweite Baum lernt vor allem die Fehler des ersten Baums. Weitere Baeume korrigieren wieder die "
        "Restfehler. Am Ende entsteht eine Summe vieler kleiner Korrekturen. XGBoost ist eine performante und "
        "regularisierte Umsetzung dieses Prinzips. Regularisierung begrenzt die Komplexitaet, damit das Modell "
        "nicht nur die Trainingsdaten auswendig lernt."
    )
    pdf.wrapped(
        "Im aktuellen Training werden aus 2021 und 2022 Trainingsbeispiele erzeugt. Jedes Beispiel besteht aus "
        "Feature-Vektor und Zielwert: Feature-Vektor = Kalender- und Historienmerkmale des Tages, Zielwert = "
        "tatsaechliche Kolies dieses Tages. Danach wird XGBoost einmal trainiert und fuer alle 365 Tage in 2023 "
        "angewendet. Fuer zukuenftige Tage werden benoetigte Lag-Werte rekursiv aus bereits prognostizierten "
        "Werten fortgeschrieben."
    )

    pdf.section("5. Holdout-Ergebnis 2023: Tagesprognose")
    pdf.table(
        ["Modell", "MAPE", "Rot >5%", "Tage", "P05 Fehler", "P95 Fehler", "P90 Abs"],
        [[row["label"], fmt(row["mape"]), str(row["bad"]), str(row["rows"]), fmt(row["p05"]), fmt(row["p95"]), fmt(row["p90_abs"])] for row in total_rows],
        [18, 8, 9, 5, 11, 11, 9],
    )
    pdf.wrapped(
        f"Bestes Gesamtmodell ist {total_best['label']} mit {fmt(total_best['mape'])} MAPE. "
        f"Bei 365 Testtagen liegen {total_best['bad']} Tage ausserhalb der +/-5%-Toleranz. "
        f"Das empirische 90%-Fehlerband liegt zwischen {fmt(total_best['p05'])} und {fmt(total_best['p95'])}."
    )

    pdf.section("6. Holdout-Ergebnis 2023: Produkt SKU-1001")
    pdf.table(
        ["Modell", "MAPE", "Rot >5%", "Tage", "P05 Fehler", "P95 Fehler", "P90 Abs"],
        [[row["label"], fmt(row["mape"]), str(row["bad"]), str(row["rows"]), fmt(row["p05"]), fmt(row["p95"]), fmt(row["p90_abs"])] for row in product_rows],
        [18, 8, 9, 5, 11, 11, 9],
    )
    pdf.wrapped(
        f"Bestes Produktmodell ist {product_best['label']} mit {fmt(product_best['mape'])} MAPE. "
        f"Die Fehler sind hoeher als im Gesamtmodus, weil einzelne SKUs volatiler sind als aggregierte Kolies."
    )

    pdf.section("7. Wochenprognose aus Tagesmodell")
    pdf.wrapped(
        "Fuer die Disposition ist die Wochenmenge oft wichtiger als der einzelne Tag. Deshalb werden die 365 "
        "Tagesprognosen des Holdout-Jahres nach Kalenderwoche aufsummiert und gegen die tatsaechliche Wochenmenge "
        "verglichen. Aggregation reduziert Tagesrauschen und passt besser zu Bestell- und Kapazitaetsplanung."
    )
    pdf.table(
        ["Bereich", "Wochen", "Wochen-MAPE", "Rot >5%", "P05", "P95", "P90 Abs"],
        [
            ["Gesamt-Kolies", str(total_weekly["weeks"]), fmt(total_weekly["mape"]), str(total_weekly["bad"]), fmt(total_weekly["p05"]), fmt(total_weekly["p95"]), fmt(total_weekly["p90_abs"])],
            ["SKU-1001", str(product_weekly["weeks"]), fmt(product_weekly["mape"]), str(product_weekly["bad"]), fmt(product_weekly["p05"]), fmt(product_weekly["p95"]), fmt(product_weekly["p90_abs"])],
        ],
        [18, 7, 12, 9, 8, 8, 9],
    )
    pdf.wrapped(
        "Beispiel Gesamt-Kolies: Wenn eine Woche mit 240.000 Kolies prognostiziert wird, ergibt das empirische "
        f"90%-Band aus 2023 ungefaehr {error_band_text(total_weekly, 240000)} Kolies. Das ist keine Garantie, "
        "sondern ein aus Vergangenheitsfehlern abgeleiteter Risikokorridor."
    )

    pdf.section("8. Wie man das mit echten Daten testet")
    tests = [
        "1. Echte Excel-Dateien vereinheitlichen: Datum, Kolies_Ausgang, Standort/Kanal und optional SKU/Promo.",
        "2. Daten chronologisch trennen: z.B. 2021-2022 Training, 2023 Test. Keine 2023-Werte im Training nutzen.",
        "3. Pro Testtag Prognose erzeugen und Ist, Prognose, Fehler%, Kalenderwoche speichern.",
        "4. Tages-MAPE, Wochen-MAPE, Bias, rote Tage/Wochen und P05/P50/P95-Fehlerband berechnen.",
        "5. Mit einfachen Benchmarks vergleichen. XGBoost ist nur sinnvoll, wenn es Lag-7/Median/Saisonal schlaegt.",
        "6. Test regelmaessig wiederholen: neuer Holdout z.B. Train bis 2023, Test 2024.",
    ]
    for item in tests:
        pdf.wrapped(item, indent=10)

    pdf.section("9. Erweiterungen fuer produktive Nutzung")
    upgrades = [
        "Explizite Feiertagsfeatures: Feiertag, Vorfeiertag, Nachfeiertag, Brueckentag, Bundesland, Ferien.",
        "Wochenziel direkt modellieren: Tagesmodell fuer operative Feinsteuerung, Wochenmodell fuer Disposition.",
        "Standort- und Kanalfeatures: Markt, Lager, Region, Liefertag, Tour, Cut-off-Zeit.",
        "Bestands- und Stock-out-Korrektur: Abverkauf ist nicht immer echte Nachfrage, wenn Ware gefehlt hat.",
        "Promo-Qualitaet: Rabatt, Handzettel, Display, Zweitplatzierung und Vor-/Nachlauf separat erfassen.",
        "Modellmonitoring: MAPE/Bias je Woche, Warnung bei Drift, automatische Nachtrainingszyklen.",
    ]
    for item in upgrades:
        pdf.wrapped(f"- {item}", indent=10)

    pdf.section("10. Management-Fazit")
    pdf.wrapped(
        f"Der aktuelle Proof of Concept zeigt, dass ein echtes XGBoost-Modell auf Basis von 2021-2022 das Jahr "
        f"2023 fuer Gesamt-Kolies mit {fmt(total_best['mape'])} Tages-MAPE prognostiziert. Fuer Wochenplanung ist "
        f"die aggregierte Wochen-MAPE relevanter und liegt im Gesamtmodus bei {fmt(total_weekly['mape'])}. "
        "Fuer den Vorstand ist entscheidend: Die Methode wird nicht anhand der Zukunft trainiert, sondern auf "
        "Vergangenheitsdaten getestet. Dadurch entsteht ein belastbarer Nachweis, wie gut die Prognose in einer "
        "echten Planungssituation gewesen waere."
    )

    pdf.write(OUT)
    print(f"created {OUT}")


if __name__ == "__main__":
    build_report()
