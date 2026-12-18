# Market Dashboard

Daily market dashboard, options levels tracker, and Telegram brief for **Gold, NAS100, S&P 500, Russell 2000, EUR/USD and USD/JPY**.
One pipeline, one scoring model, and every output reads the same data files.

- Dashboard: https://kenjtradez.github.io/Market-Dashboard/
- Options tracker: https://kenjtradez.github.io/Market-Dashboard/tracker/

## Schedule (weekdays)

| UK time | What runs |
|---|---|
| 06:41 | Full build + Telegram brief |
| 10:09 | Full build, no Telegram. Captures the 10:00 London Band Read checkpoint |
| 12:41 | Full build + Telegram brief |
| 19:23 BST / 18:23 GMT | Full build, no Telegram. Captures option open interest, which Yahoo only publishes during US hours |
| 08:43 | Full build + Telegram **opening-range breakout** alert for the London open |
| 10:13 New York (15:13 GMT / 14:13 BST) | Full build + Telegram **opening-range breakout** alert for the New York open |

Pushes to `main` rebuild and deploy without sending Telegram. Use **Actions → Build Market Dashboard → Run workflow** to run it by hand, and tick *Send the Telegram brief* if you want the message too.

GitHub cron is UTC-only. Each brief has a BST cron and a GMT cron, and the first workflow step skips whichever one doesn't match the current UK offset.

## Pipeline (`scripts/run_all.py`)

| Step | Script | Source |
|---|---|---|
| Macro | `fetch_fred.py` | FRED (yields, breakevens, VIX/VXN/GVZ, Fed funds, broad USD) and Yahoo (DXY, SKEW). Also writes the 90-day history the tracker's Macro tab uses |
| Options levels | `fetch_options_yf.py` | Yahoo option chains for GLD / QQQ / FXE: highest-OI expiry within 3–45 days, scaled to XAU/USD, NDX and EUR/USD. Thin or pre-market chains are rejected and the last good snapshot is kept. FXE is too thin to pass, so EUR/USD positioning scores 0 |
| COT | `fetch_cot.py` | CFTC public API, queried by contract code, with 3 years of weekly history |
| Vol & range | `calc_vol_range.py` | 75-day realised ranges (same as the KenJTradez indicator) from GC=F / NQ=F / 6E=F / 6J=F (inverted to USD/JPY). Gold, NAS100 and EUR/USD are calibrated to the Vol & Range Pine script; USD/JPY isn't yet |
| Band Read | `band_read.py` | Today's position against the vol bands, looked up in `calibration/band_tables.json` (see below) |
| Opening-range breakouts | `orb.py` | Yahoo 5-minute bars (same feeds as Band Read). London (08:00 UK) and New York (09:30 ET) opens, see below |
| Calendar | `fetch_events.py` | ForexFactory weekly feed, shown in UK time |
| Headlines | `fetch_geopolitical.py`, `fetch_sentiment.py` | BBC, CNBC and FXStreet RSS. Display only, not scored |
| Score | `compute_scores.py` | See below |
| Build | `build_dashboard.py` | Writes `index.html`. `tracker/index.html` is static and reads `data/*.json` |
| Telegram | `send_telegram.py` | One consolidated brief. `--dry-run` prints it instead of sending |

`data/` and `index.html` are generated (git-ignored) and carried between runs by the Actions cache.

## Scoring model

| Component | Range | Rule |
|---|---|---|
| Positioning | ±4 | PCR vs that ETF's own daily history: bottom 20% → +2, top 20% → −2, scored once 20 days are logged (`data/pcr_history.json`) · ATM IV skew ±5% → ±1 · magnet above/below spot → ±1. Scores 0 without a usable snapshot (≤ 96 h old) |
| Macro | ±5 | Instrument vol index (GVZ / VXN / VIX / RVX; EUR/USD and USD/JPY have none) · DXY < 100 / > 107 · 2s10s ±0.5% · SKEW > 145 / < 120 · 5Y breakeven > 3% / < 1.5%. Stale series are skipped |
| COT | ±2 | Extremes only, contrarian: speculator net % of OI ranked against 3 years. ≥ 90th pct → −1, ≥ 97th → −2, mirrored at the low end |

**Signal:** LONG or SHORT only when |total| ≥ 2 (out of ±11), otherwise NEUTRAL. "High-probability" needs components that agree *and* |total| ≥ 4.

This is a heuristic model. It is not backtested and not financial advice.

## Daily bias (Claude)

On each brief run (06:41 and 12:41 UK), `scripts/daily_bias.py` sends everything the pipeline collected to Claude Opus 5: scores, Band Read, COT, macro, options levels, vol ranges, calendar and headlines. Claude writes a short bias per instrument (Up / Mild up / Neutral / Mild down / Down, with a confidence level, reasons and levels to watch). It's shown at the top of the dashboard, in the tracker's Brief tab and at the start of the Telegram brief.

- The instructions tell Claude to use only the supplied data and to default to Neutral / Low confidence when the evidence is mixed, because none of the inputs is a backtested signal.
- It uses server-side refusal fallbacks (`fallbacks: "default"`).
- Cost: about $0.10 per run, roughly $4–5 a month on weekdays.
- Without the `ANTHROPIC_API_KEY` secret, the step is skipped and nothing else changes.
- To preview the data it sends without calling the API: `python scripts/daily_bias.py --dry-run`

## Band Read

For each instrument it shows where price sits against today's bands and what 10 years of minute data say happens next. It's display only and isn't part of the score.

- **Session:** 17:00 New York to 17:00 New York. **Bands:** the session open ± the median and 75th-percentile up/down move of the last 75 sessions (the indicator default).
- **10:00 London checkpoint:** "extended" means price was at least 75% of the way to a median band at 10:00 London, and further than toward the other side.
- **Odds:** P(reaching the next band before the session ends), given the time of day and where price is now, with a 95% range and the base rate for a normal day at the same time. There's also P(today's extreme on that side is already in).
- **Finding from the history:** once you know where price is now, extended days behave almost exactly like any other day. The 10:00 extension adds context, not an edge.
- **Intraday feed:** Yahoo 5-minute bars, about 15 minutes delayed for futures. Gold is rescaled to spot; NAS100 is shown in NQ futures terms.

The tables come from local minute data that isn't in this repo. To refresh them:

```bash
python scripts/build_band_calibration.py "C:/Users/KIMMETIS/Desktop/vshub/data/raw data"
git add calibration/band_tables.json && git commit -m "Refresh Band Read tables"
```

## Opening-range breakouts

`scripts/orb.py` writes `data/orb.json`, shown as an **Opening range** card under each Band Read and as one line per instrument in the brief.

- **Sessions:** London open 08:00 UK and New York open 09:30 ET. **Range:** the first 15 minutes (three 5-minute bars), high = highest high, low = lowest low.
- **Breakout:** the first completed 5-minute bar to **close** above the high (UP) or below the low (DOWN), timed at that bar's close. If price later closes through the opposite side, it's marked **FAILED**. Bars after 16:30 UK (London) or 16:00 ET (New York) don't count.
- **Alerts:** a separate Telegram message at 08:43 UK and 10:13 New York time. Run one by hand with **Run workflow → orb_alert**, or `python scripts/send_telegram.py --orb=london --dry-run`.
- **Feeds:** Gold is GC=F and NAS100 is NQ=F, so their ranges are in futures terms. Futures bars are about 15 minutes delayed.
- A rule check, not a signal: not backtested and not part of the score.

## S&P 500 and Russell 2000

- **Options:** SPY and IWM, the deepest options chains of all six instruments.
- **COT:** Leveraged Funds in the CME E-mini S&P 500 (13874A) and Russell E-mini (239742).
- **Vol index:** VIX, and RVX from FRED. RVX runs higher, so its fear levels are 18/32.
- **Walls and magnet** only consider strikes within 10% of spot, because index ETFs carry huge deep hedge puts.
- **Vol range and Band Read** use ES=F / RTY=F. They aren't calibrated to the Pine script yet.

## USD/JPY

- No options scoring: FXY options are too thin, so positioning is always 0.
- COT uses CME yen futures, inverted: crowded long yen counts as bullish for USD/JPY.
- The DXY point is inverted too, since a strong dollar is bullish for USD/JPY.

## Secrets

| Secret | Used by |
|---|---|
| `FRED_API_KEY` | Macro step |
| `ANTHROPIC_API_KEY` | Daily bias (Claude), on brief runs only |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram brief |

The tracker's live candles use a Twelve Data key that you enter in the page. It's stored in your browser and sent only to Twelve Data.

## Local run

```bash
pip install -r requirements.txt
export FRED_API_KEY=your_key            # optional; FRED-only series are skipped without it
python scripts/run_all.py
python scripts/send_telegram.py --dry-run
python -m http.server 8000              # then open http://localhost:8000/
```

`scripts/backtest_reversal.py` (manual workflow **Reversal Backtest**) is a separate research script and isn't part of the scheduled build.
