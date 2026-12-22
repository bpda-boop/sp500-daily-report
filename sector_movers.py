"""
Top 10 gainers and losers per S&P 500 sector over 1 day, 1 week, 1 month, 1 year.

Free data, no API key:
  - Company list + sector (GICS): Wikipedia "List of S&P 500 companies"
  - Prices: Yahoo Finance through the yfinance library

How each period is measured (adjusted close, so splits/dividends are handled):
  1 day   = last trading day's close vs the trading day before
  1 week  = last close vs last close on or before 7 calendar days earlier
  1 month = last close vs last close on or before 1 calendar month earlier
  1 year  = last close vs last close on or before 1 calendar year earlier

Usage:
  py sector_movers.py            -> prints the lists, writes sector_movers.csv and sector_movers.html
  py sector_movers.py --top 5    -> top 5 instead of top 10
"""

import argparse
import io
import json
import os
import sys

import numpy as np
import pandas as pd
import requests
import yfinance as yf

WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
PERIODS = [("1D", "1 day"), ("1W", "1 week"), ("1M", "1 month"), ("1Y", "1 year")]
try:
    HERE = os.path.dirname(os.path.abspath(__file__))
except NameError:  # Jupyter notebooks have no __file__: use the notebook's folder
    HERE = os.getcwd()


def get_sp500():
    """Return a table of symbol, name, sector for the S&P 500."""
    resp = requests.get(WIKI_URL, timeout=30,
                        headers={"User-Agent": "Mozilla/5.0 (sector-movers script)"})
    resp.raise_for_status()
    table = pd.read_html(io.StringIO(resp.text), attrs={"id": "constituents"})[0]
    table = table.rename(columns={"Symbol": "symbol", "Security": "name",
                                  "GICS Sector": "sector"})[["symbol", "name", "sector"]]
    # Yahoo writes class shares with a dash: BRK.B -> BRK-B
    table["yahoo"] = table["symbol"].str.replace(".", "-", regex=False)
    return table


def get_prices(symbols):
    """Adjusted daily closes for ~13 months, one column per symbol."""
    data = yf.download(symbols, period="13mo", interval="1d", auto_adjust=True,
                       progress=False, threads=True, group_by="column")
    closes = data["Close"]
    # Retry, one at a time, any symbol that came back empty (Yahoo hiccups, cache locks)
    empty = [s for s in symbols if s not in closes.columns or closes[s].dropna().empty]
    for sym in empty:
        try:
            one = yf.download(sym, period="13mo", interval="1d", auto_adjust=True,
                              progress=False, threads=False)["Close"]
            one = one[sym] if isinstance(one, pd.DataFrame) else one
            if not one.dropna().empty:
                closes[sym] = one
        except Exception as exc:  # keep going; the symbol is reported as missing
            print(f"  retry failed for {sym}: {exc}")
    return closes.dropna(how="all")


def close_on_or_before(series, when):
    s = series.loc[:when].dropna()
    return s.iloc[-1] if len(s) else float("nan")


def compute_returns(closes):
    last_day = closes.index[-1]
    starts = {
        "1W": last_day - pd.DateOffset(days=7),
        "1M": last_day - pd.DateOffset(months=1),
        "1Y": last_day - pd.DateOffset(years=1),
    }
    rows = []
    for sym in closes.columns:
        s = closes[sym].dropna()
        if len(s) < 2 or s.index[-1] != last_day:
            continue  # no price on the latest day: skip rather than mix dates
        last = s.iloc[-1]
        row = {"yahoo": sym, "price": last, "1D": last / s.iloc[-2] - 1}
        for key, when in starts.items():
            base = close_on_or_before(s, when)
            # 1Y needs real history back to a year ago (new listings have none)
            if key == "1Y" and s.index[0] > when + pd.Timedelta(days=5):
                base = float("nan")
            row[key] = last / base - 1
        rows.append(row)
    return pd.DataFrame(rows), last_day, starts


STEP = {"1W": "day", "1M": "week", "1Y": "month"}


def _checkpoints(index, start, last_day, period):
    """Dates on the timeline: the base close, then each day (1W), week (1M) or month end (1Y)."""
    def snap(d):  # last trading day on or before d
        s = index[index <= d]
        return s[-1] if len(s) else None
    base = snap(start)
    after = index[(index > start) & (index <= last_day)]
    if period == "1W":
        pts = list(after)
    elif period == "1M":
        pts, d = [], last_day
        while d > start:
            pts.append(snap(d))
            d -= pd.Timedelta(days=7)
    else:
        month_ends = pd.date_range(start, last_day, freq="ME")
        pts = [snap(d) for d in month_ends if d > start] + [last_day]
    pts = sorted({p for p in pts if p is not None and p > base})
    return [base] + pts


def sector_timelines(closes, df, last_day, starts):
    """
    For 1W / 1M / 1Y: the median return of each sector (and of all stocks) at each day / week /
    month of the period. 'cum' = since the start of the period, 'step' = that step only.
    Uses the same stocks and base close as the lists. Values in percent.
    """
    sector_of = df.set_index("yahoo")["sector"]
    cols = [c for c in sector_of.index if c in closes.columns]
    px = closes[cols]
    out = {}
    for p, start in starts.items():
        pts = _checkpoints(px.index, start, last_day, p)
        snap = px.ffill().loc[pts]
        base = snap.iloc[0]
        if p == "1Y":  # same rule as the list: needs a real price a year ago
            first = px.apply(lambda s: s.first_valid_index())
            base = base.where(first <= start + pd.Timedelta(days=5))
        cum = snap.div(base) - 1
        step = snap.div(snap.shift(1)) - 1
        groups = {"All S&P 500": cols, **{s: list(sector_of[sector_of == s].index)
                                          for s in sorted(sector_of.unique())}}
        out[p] = {
            "step": STEP[p],
            "dates": [d.strftime("%Y-%m-%d") for d in pts],
            "cum": {g: [None if pd.isna(v) else round(float(v) * 100, 2)
                        for v in cum[c].median(axis=1)] for g, c in groups.items()},
            "stepret": {g: [None if pd.isna(v) else round(float(v) * 100, 2)
                            for v in step[c].median(axis=1)] for g, c in groups.items()},
        }
        out[p]["stepret"] = {g: [None] + v[1:] for g, v in out[p]["stepret"].items()}
    return out


def _in_notebook():
    try:
        from IPython import get_ipython
        return get_ipython() is not None and "IPKernelApp" in get_ipython().config
    except Exception:
        return False


def plot_timelines(tl, folder=None, show=None):
    """One chart per period: a small panel per sector (sector median vs all S&P 500 median)."""
    import matplotlib
    if not _in_notebook():
        matplotlib.use("Agg")
    import matplotlib.dates  # noqa: F401  (date tick formatting)
    import matplotlib.pyplot as plt
    folder = folder or HERE
    show = _in_notebook() if show is None else show
    paths = []
    for p, label in (("1W", "1 week, by day"), ("1M", "1 month, by week"), ("1Y", "1 year, by month")):
        t = tl[p]
        dates = pd.to_datetime(t["dates"])
        sectors = [s for s in t["cum"] if s != "All S&P 500"]
        # panels sorted by where each sector ended, best first
        sectors.sort(key=lambda s: -(t["cum"][s][-1] if t["cum"][s][-1] is not None else -1e9))
        allv = np.array([np.nan if v is None else v for v in t["cum"]["All S&P 500"]])
        vals = [np.array([np.nan if v is None else v for v in t["cum"][s]]) for s in sectors]
        lo = np.nanmin([np.nanmin(v) for v in vals] + [np.nanmin(allv), 0])
        hi = np.nanmax([np.nanmax(v) for v in vals] + [np.nanmax(allv), 0])
        pad = (hi - lo) * 0.12 or 1
        fig, axes = plt.subplots(3, 4, figsize=(15, 9.5), sharex=True, sharey=True)
        fmt = "%a %d" if p == "1W" else "%b %d" if p == "1M" else "%b %y"
        for ax, s, v in zip(axes.flat, sectors, vals):
            ax.axhline(0, color="#9aa29e", lw=0.8)
            ax.plot(dates, allv, color="#9aa29e", lw=1.4, ls="--")
            color = "#12784a" if v[-1] >= 0 else "#b8322a"
            ax.plot(dates, v, color=color, lw=2.2, marker="o", ms=3.5)
            ax.set_title(f"{s}  {v[-1]:+.1f}%", loc="left", fontsize=10.5, fontweight="bold")
            ax.set_ylim(lo - pad, hi + pad)
            ax.grid(alpha=0.25)
            ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter(fmt))
            ax.tick_params(axis="x", labelsize=7.5, rotation=45)
        last = axes.flat[len(sectors)]
        last.axis("off")
        last.text(0.02, 0.75, "How to read", fontsize=11, fontweight="bold", transform=last.transAxes)
        last.text(0.02, 0.62, f"Solid line: the sector's median return\nsince {dates[0]:%b %d, %Y}, "
                  f"at each {t['step']}.\nDashed grey: median of all S&P 500\nstocks. "
                  f"Green = sector ended up,\nred = ended down. Panels sorted\nbest to worst.",
                  fontsize=9.5, va="top", transform=last.transAxes)
        fig.suptitle(f"S&P 500 sector median return over {label} (to {dates[-1]:%b %d, %Y})",
                     x=0.01, ha="left", fontsize=14, fontweight="bold")
        fig.text(0.01, 0.005, "Prices from Yahoo Finance (adjusted). Median of the sector's stocks at each date. "
                 "For information only, not investment advice.", fontsize=7.5, color="#555")
        fig.tight_layout(rect=(0, 0.02, 1, 0.96))
        path = os.path.join(folder, f"sector_timeline_{p}.png")
        try:
            fig.savefig(path, dpi=120)
        except OSError:
            path = path.replace(".png", f"_{pd.Timestamp.now():%H%M%S}.png")
            fig.savefig(path, dpi=120)
        paths.append(path)
        if show:
            plt.show()
        else:
            plt.close(fig)
    return paths


def timelines_csv(tl, path):
    rows = []
    for p, t in tl.items():
        for g in t["cum"]:
            for d, c, s in zip(t["dates"], t["cum"][g], t["stepret"][g]):
                rows.append({"period": p, "step": t["step"], "date": d, "group": g,
                             "median_since_start_pct": c, "median_this_step_pct": s})
    pd.DataFrame(rows).to_csv(path, index=False)


def print_lists(df, top):
    for key, label in PERIODS:
        print(f"\n{'=' * 70}\n{label.upper()}\n{'=' * 70}")
        for sector, grp in df.groupby("sector"):
            g = grp.dropna(subset=[key]).sort_values(key, ascending=False)
            up = ", ".join(f"{r.symbol} {r[key]:+.1%}" for _, r in g.head(top).iterrows())
            down = ", ".join(f"{r.symbol} {r[key]:+.1%}" for _, r in g.tail(top)[::-1].iterrows())
            print(f"\n{sector}\n  Gainers: {up}\n  Losers:  {down}")


def write_html(df, last_day, starts, top, path, timeline=None):
    records = [
        {"s": r.symbol, "n": r["name"], "sec": r.sector, "p": round(float(r.price), 2),
         **{k: (None if pd.isna(r[k]) else round(float(r[k]) * 100, 2)) for k, _ in PERIODS}}
        for _, r in df.iterrows()
    ]
    meta = {
        "asof": last_day.strftime("%Y-%m-%d"),
        "starts": {k: v.strftime("%Y-%m-%d") for k, v in starts.items()},
        "count": len(records),
        "top": top,
        "timeline": timeline or {},
    }
    template = open(os.path.join(HERE, "sector_movers_template.html"), encoding="utf-8").read()
    html = (template.replace("__DATA__", json.dumps(records, separators=(",", ":")))
                    .replace("__META__", json.dumps(meta)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--csv", default=os.path.join(HERE, "sector_movers.csv"))
    parser.add_argument("--html", default=os.path.join(HERE, "sector_movers.html"))
    args, _ = parser.parse_known_args()  # tolerate Jupyter's extra arguments

    print("Getting S&P 500 list and sectors from Wikipedia...")
    sp = get_sp500()
    print(f"  {len(sp)} companies in {sp['sector'].nunique()} sectors")

    print("Downloading prices from Yahoo Finance (about a minute)...")
    closes = get_prices(sp["yahoo"].tolist())
    rets, last_day, starts = compute_returns(closes)
    df = sp.merge(rets, on="yahoo")
    missing = sorted(set(sp["symbol"]) - set(df["symbol"]))
    print(f"  prices for {len(df)} companies, latest trading day {last_day:%Y-%m-%d}")
    if missing:
        print(f"  left out (no Yahoo price for {last_day:%Y-%m-%d}): {', '.join(missing)}")
    if df.empty:
        sys.exit("No price data came back from Yahoo. Try again in a few minutes.")

    print_lists(df, args.top)

    timeline = sector_timelines(closes, df, last_day, starts)
    out = df[["symbol", "name", "sector", "price", "1D", "1W", "1M", "1Y"]]
    out.to_csv(args.csv, index=False, float_format="%.6f")
    tl_csv = os.path.join(os.path.dirname(args.csv), "sector_timeline.csv")
    timelines_csv(timeline, tl_csv)
    write_html(df, last_day, starts, args.top, args.html, timeline)
    pngs = plot_timelines(timeline, os.path.dirname(args.csv))
    print(f"\nSaved {args.csv}\nSaved {tl_csv}\nSaved {args.html}")
    for p in pngs:
        print(f"Saved {p}")
    return {"returns": df, "timeline": timeline}


if __name__ == "__main__":
    main()
