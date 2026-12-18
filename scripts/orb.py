"""
Opening-range breakouts (ORB) for the six instruments, on two session opens:

  - London:   08:00 UK,  range = the first 15 minutes (08:00, 08:05, 08:10 bars)
  - New York: 09:30 ET,  range = the first 15 minutes (09:30, 09:35, 09:40 bars)

Range high = highest high of the range bars, range low = lowest low.
A breakout is the first COMPLETED 5-minute bar after the range that CLOSES
above the range high (UP) or below the range low (DOWN), reported at that
bar's close time. If price later closes back through the other side of the
range, the break is marked as failed.

Bars come from the same Yahoo feeds as the Band Read (futures about 15 minutes
delayed). Gold is GC=F and NAS100 is NQ=F, so their levels are in futures
terms, not spot. A rule check, not a signal: it is not part of the score.
"""
import os, json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA_DIR = os.path.join(ROOT, "data")
NY, UK = ZoneInfo("America/New_York"), ZoneInfo("Europe/London")
FEEDS = {"Gold": "GC=F", "NAS100": "NQ=F", "SPX500": "ES=F", "US2000": "RTY=F", "EURUSD": "EURUSD=X", "USDJPY": "JPY=X"}
DECIMALS = {"Gold": 2, "NAS100": 1, "SPX500": 1, "US2000": 1, "EURUSD": 5, "USDJPY": 3}
OR_MINUTES = 15
BAR = timedelta(minutes=5)
# (key, label, zone, open, last bar that may trigger)
SESSIONS = [
    ("london", "London", UK, (8, 0), (16, 30)),
    ("newyork", "New York", NY, (9, 30), (16, 0)),
]


def _at(day, zone, hm):
    return datetime(day.year, day.month, day.day, hm[0], hm[1], tzinfo=zone)


def evaluate(bars, zone, open_hm, end_hm, now):
    """bars: DataFrame indexed by tz-aware bar START times, with Open/High/Low/Close.
    now: tz-aware time the data was read. Returns a dict for today's session in `zone`."""
    day = now.astimezone(zone).date()
    t_open = _at(day, zone, open_hm)
    t_or_end = t_open + timedelta(minutes=OR_MINUTES)
    t_end = _at(day, zone, end_hm)
    out = {"open_time": t_open.isoformat(timespec="minutes"),
           "open_uk": t_open.astimezone(UK).strftime("%H:%M")}

    if now.weekday() >= 5:
        return {**out, "status": "CLOSED", "note": "weekend"}
    if now < t_or_end + BAR:
        return {**out, "status": "PENDING",
                "note": f"first bar after the range closes at {(t_or_end + BAR).astimezone(UK):%H:%M} UK"}

    idx = bars.index.tz_convert(zone)
    b = bars.copy()
    b.index = idx
    b = b.dropna(subset=["High", "Low", "Close"])
    # only bars on the 5-minute grid, and only complete ones (start + 5 min <= now)
    b = b[(b.index.minute % 5 == 0) & (b.index.second == 0)]
    b = b[[t + BAR <= now for t in b.index]]

    rng = b[(b.index >= t_open) & (b.index < t_or_end)]
    if len(rng) < OR_MINUTES // 5:
        return {**out, "status": "NO DATA", "note": f"only {len(rng)} of {OR_MINUTES // 5} range bars"}
    hi, lo = float(rng["High"].max()), float(rng["Low"].min())
    after = b[(b.index >= t_or_end) & (b.index <= t_end)]
    out.update({"range_high": hi, "range_low": lo})
    if len(after) == 0:
        return {**out, "status": "INSIDE", "note": "no completed bar after the range yet"}

    last = float(after["Close"].iloc[-1])
    out.update({"price": last, "as_of_uk": (after.index[-1] + BAR).astimezone(UK).strftime("%H:%M")})

    brk = None
    for t, c in after["Close"].items():
        c = float(c)
        if brk is None:
            if c > hi:
                brk = {"side": "UP", "time_uk": (t + BAR).astimezone(UK).strftime("%H:%M"), "close": c,
                       "beyond_pct": round((c - hi) / hi * 100, 3)}
            elif c < lo:
                brk = {"side": "DOWN", "time_uk": (t + BAR).astimezone(UK).strftime("%H:%M"), "close": c,
                       "beyond_pct": round((lo - c) / lo * 100, 3)}
        elif (brk["side"] == "UP" and c < lo) or (brk["side"] == "DOWN" and c > hi):
            brk["failed_uk"] = (t + BAR).astimezone(UK).strftime("%H:%M")
            break

    if brk is None:
        return {**out, "status": "INSIDE"}
    status = brk["side"] + (" FAILED" if "failed_uk" in brk else "")
    return {**out, "status": status, "break": brk,
            "expired": now > t_end + BAR}


def run():
    import yfinance as yf
    now = datetime.now(UK)
    out = {}
    for instr, ticker in FEEDS.items():
        try:
            bars = yf.download(ticker, period="2d", interval="5m", progress=False, multi_level_index=False)
            if bars.empty:
                raise ValueError(f"no intraday data from {ticker}")
            if bars.index.tz is None:
                bars.index = bars.index.tz_localize("UTC")
            res = {key: evaluate(bars, zone, o, e, now) for key, _, zone, o, e in SESSIONS}
        except Exception as ex:
            res = {"error": str(ex)}
        res["feed"] = ticker
        out[instr] = res
        print(f"  {instr}: " + (res.get("error") or
              " · ".join(f"{lbl} {res[k]['status']}" for k, lbl, *_ in SESSIONS)))

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(os.path.join(DATA_DIR, "orb.json"), "w") as f:
        json.dump({"generated": now.isoformat(timespec="minutes"), "or_minutes": OR_MINUTES,
                   "sessions": [{"key": k, "label": l} for k, l, *_ in SESSIONS],
                   "instruments": out}, f, indent=2)
    return any("error" not in v for v in out.values())


if __name__ == "__main__":
    run()
