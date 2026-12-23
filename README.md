<div align="center">

<a href="https://aparijit05072004.github.io/assay-gold-forecast/"><img src="gallery/hero.webp" alt="Assay: gold forecasts that show their working. The dashboard on desktop and on a phone." width="100%"></a>

<br><br>

[![CI](https://github.com/aparijit05072004/assay-gold-forecast/actions/workflows/ci.yml/badge.svg)](https://github.com/aparijit05072004/assay-gold-forecast/actions/workflows/ci.yml)
[![Demo site](https://github.com/aparijit05072004/assay-gold-forecast/actions/workflows/pages.yml/badge.svg)](https://github.com/aparijit05072004/assay-gold-forecast/actions/workflows/pages.yml)
![Python 3.10 to 3.13](https://img.shields.io/badge/Python-3.10–3.13-d9a441?labelColor=17120c)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-d9a441?labelColor=17120c)
![LightGBM](https://img.shields.io/badge/LightGBM-quantiles-d9a441?labelColor=17120c)
![Next.js 16](https://img.shields.io/badge/Next.js-16-d9a441?labelColor=17120c)

### [Open the live demo](https://aparijit05072004.github.io/assay-gold-forecast/) &nbsp;·&nbsp; [Browse the gallery](gallery/README.md) &nbsp;·&nbsp; [Run it locally](#run-it-locally)

</div>

Assay forecasts the price of gold 1, 7 and 30 days ahead, in US dollars per ounce and rupees per
10 grams. Each forecast is a range with a stated 80% target, not a single number. Every one is kept and
scored when its date arrives, including the ones that miss.

> [!NOTE]
> The demo is a static site running on a **made-up market**, so you can explore every page without
> installing anything. Its prices are not real gold rates. Run the project locally to use real data.

## What you get

| | |
|---|---|
| **Forecast fan** | Low, median and high prices for three horizons, drawn on the price chart |
| **Drivers** | Which inputs push the forecast up or down: the dollar, real yields, momentum, volatility, Indian festive seasons and more |
| **Track record** | Every past forecast against the actual close, with hit rate, error and band coverage |
| **India rates** | 24K, 22K and 18K per 10 g with import duty and GST, plus a full unit and purity converter |
| **Price alerts** | Checked on every tick, delivered only to you, in the browser and optionally by e-mail |
| **Operations page** | Data freshness, model versions, drift checks and pipeline history |

<table>
<tr>
<td width="50%"><img src="gallery/forecast.webp" alt="Forecast page with the price chart, 7-day fan and the median, low and high prices"><br><sub><b>Forecast.</b> A full range for each horizon.</sub></td>
<td width="50%"><img src="gallery/track-record.webp" alt="Track record page with hit rate, band coverage and error over 30 days, 90 days and all time"><br><sub><b>Track record.</b> Scored, never rewritten.</sub></td>
</tr>
<tr>
<td><img src="gallery/converter.webp" alt="Converter page showing the price of 10 grams of 22K gold with duty and GST broken out"><br><sub><b>Converter.</b> What a piece of gold costs in India.</sub></td>
<td><img src="gallery/themes.webp" alt="The dashboard in six colour themes, four dark and two light"><br><sub><b>Six themes.</b> Colours, type, opacity and density adjust too.</sub></td>
</tr>
</table>

## Run it locally

You need Python 3.10–3.13 and Node.js 20.9 or newer.

```bash
git clone https://github.com/aparijit05072004/assay-gold-forecast.git
cd assay-gold-forecast
npm run setup
npm run dev
```

Open <http://localhost:3000>. The first start loads 12 years of prices and trains the models, which takes
a few minutes; the System page shows progress. Later starts take seconds.

If Yahoo Finance or FRED can't be reached, Assay starts on the synthetic market and labels it on every page.
It moves to real data on a later start, once that is available.

More: [setup and troubleshooting](docs/setup.md) · [deploying with Docker](docs/deployment.md)

## How it works

```mermaid
flowchart LR
    Y[Yahoo Finance<br>FRED] --> I[Ingestion<br>closed sessions only]
    S[Synthetic market<br>offline fallback] -.-> I
    I --> D[(SQLite or<br>TimescaleDB)]
    D --> M[LightGBM quantiles<br>+ simple baseline]
    M --> C[Calibrated<br>80% band]
    C --> D
    D --> A[FastAPI]
    T[Live ticker<br>+ alerts] --> A
    A -->|REST + WebSocket| W[Next.js<br>dashboard]
```

Once a day, after the New York close, the pipeline loads the new bar, scores forecasts that have matured,
issues new ones and checks for drift. It retrains when recent error rises well above the backtest, or
after 30 days.

- [Architecture](docs/architecture.md): components, data model and API
- [Modelling](docs/modelling.md): features, validation, calibration and full results

## How good are the forecasts?

**On real gold: not measured yet.** The figures below come from six simulated markets that were not used to
choose the method. They show that the method behaves as intended. They say nothing about real gold prices.

| Horizon | Error compared with assuming no change | Direction right | Actual price inside the 80% band |
|---|---:|---:|---:|
| 1 day | 0.4% lower | 53% | 79% |
| 7 days | 0.3% lower | 53% | 76% |
| 30 days | 1.0% lower | 50% | 82% |

Those gains are small, and gold is hard to predict. Two design choices follow from that:

- **The ML model has to earn its place.** At any horizon where it hasn't beaten a simple baseline, it gets
  zero weight and the site says so. In these tests that was every 7-day forecast.
- **The band matters more than the median.** It is calibrated on past out-of-sample errors, and the Track
  record page shows how often it really holds.

With real data, your own Track record page shows the results for actual gold.

## Limits to know about

- "Spot" gold is the COMEX futures price (`GC=F`), the closest free source. It can differ from true spot.
- Rupee forecasts convert the dollar forecast at today's exchange rate, so the band leaves out currency risk.
- Duty and GST are settings with defaults of 6% and 3%. Check the current rates. Jewellers' prices will differ.
- Yahoo Finance is an unofficial source and sometimes limits requests.

## Project layout

```
backend/    FastAPI service, data ingestion, models, daily pipeline, tests
frontend/   Next.js dashboard and the static demo mode
gallery/    screenshots of every page
docs/       setup, architecture, modelling and deployment guides
scripts/    setup, dev server and demo build
```

Run the tests with `npm test`. To contribute, open an issue or a pull request; both the tests and the website
build run on every change.

---

<sub>**Not investment advice.** Forecasts are statistical estimates for information and education only. They can
be wrong by a wide margin. Speak to a registered adviser before making financial decisions.</sub>
