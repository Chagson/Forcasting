# Kolies Ausgang Forecasting Demo

Kleine Full-Stack-Demo fuer Forecasting auf logistischer Einheitsebene. Die Daten enthalten bewusst keine SKU-/Produktinformationen, sondern nur Datum und Anzahl ausgelieferter Kolies.

## Inhalt

- Fake-Excel: `data/kolies_ausgang_fake.xlsx`
- Produkt-Fake-Excel: `data/produkt_kolies_fake.xlsx`
- Python-Datengenerator: `scripts/generate_fake_excel.py`
- Python-Forecast-Modell: `scripts/forecast_model.py`
- Express-API: `server/index.js`
- React-UI: `src/main.jsx`

## Start

```bash
npm install
npm run generate:data
npm run dev
```

Danach laeuft die UI lokal. Wenn Standardports belegt sind, weicht Vite auf den naechsten freien Port aus.

```text
http://localhost:5184/
```

## Modelllogik

Die App hat zwei Modi:

- `Kolies gesamt`: Tagesdaten mit `Datum` und `Kolies_Ausgang`
- `Produktbasiert`: Tagesdaten mit SKU, Produkt, Kategorie, `Kolies_Ausgang`, Promo-Flag und Rabatt
- Fake-Datenbasis: 3 Jahre Tageshistorie

Beide Modi nutzen Wochentagsmuster, Kalenderwochenmuster und einen gleitenden Median-Trend. Der produktbasierte Modus bereinigt Promo-Tage bei der Baseline und berechnet einen einfachen historischen Promo-Lift.

Verfuegbare Modelle:

- `Ensemble`: Mittelwert aus Saisonal, Lag-7 und Median-28
- `XGBoost`: Gradient-Boosting-Regressor mit Kalender-, Lag- und Rolling-Features
- `Saisonal`: Wochentag + Kalenderwoche + Median-Trend
- `Lag 7 Tage`: gleicher Wochentag der Vorwoche
- `Median 28 Tage`: robuster Median der letzten 28 Tage
- `Exp. Smoothing`: einfache exponentielle Glaettung

Die UI bietet zwei Testarten:

- `Rolling Backtest`: Jeder historische Tag wird nur mit Daten vor diesem Tag prognostiziert.
- `Train 2021-2022, Test 2023`: Das Modell wird auf 2021 und 2022 trainiert und prognostiziert dann das komplette Jahr 2023.

Die UI zeigt je Modus:

- Forecast-Chart
- Ist-vs-Modell-Chart
- Tabelle mit tatsaechlichem Ausgang, Modellwert und Fehlerquote
- Datenquellen-Tabelle

Fehler werden ab der in der UI gesetzten Toleranz rot markiert.
