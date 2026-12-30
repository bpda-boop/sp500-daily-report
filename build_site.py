"""
Builds the daily S&P 500 sector movers site in docs/ (served by GitHub Pages).

    docs/index.html                 latest report (top gainers / losers per sector, 1D 1W 1M 1Y)
    docs/reports/YYYY-MM-DD.html    one copy per trading day (history)
    docs/archive.html               list of all daily reports
    docs/charts/*.png               sector timelines of the latest day
    docs/data/YYYY-MM-DD.csv        the numbers behind each report

Run locally:   py build_site.py
GitHub Actions runs it several times after each close (see .github/workflows/daily.yml).
Each run publishes every recent trading day that has no report yet, so a day that Yahoo
delivers late, or a run that GitHub skips, is filled in by the next run.
Data: Wikipedia (S&P 500 list) + Yahoo Finance (prices). Educational, not investment advice.
"""
import os
import sys

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import sector_movers as sm  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "docs")
TOP = 10
LOOKBACK = 10          # trading days to check for missing reports
MIN_STOCKS = 400       # fewer prices than this: Yahoo's day is incomplete, wait for the next run


def finished_days(closes, now=None):
    """Recent trading days whose session is over (16:30 New York) and whose prices are complete."""
    now = now or pd.Timestamp.now(tz="America/New_York")
    cutoff = now.normalize().tz_localize(None)
    if now.hour * 60 + now.minute < 16 * 60 + 30:
        cutoff -= pd.Timedelta(days=1)          # today's bar is still moving: leave it out
    counts = closes.notna().sum(axis=1)
    days = []
    for d in closes.index[-LOOKBACK:]:
        if d.tz_localize(None).normalize() > cutoff:
            continue
        if counts[d] < MIN_STOCKS:
            print(f"  {d:%Y-%m-%d}: only {counts[d]} prices, skipped for now")
            continue
        days.append(d)
    return days


def build():
    for sub in ("reports", "charts", "data"):
        os.makedirs(os.path.join(DOCS, sub), exist_ok=True)

    print("S&P 500 list from Wikipedia...")
    sp = sm.get_sp500()
    print("Prices from Yahoo Finance...")
    closes = sm.get_prices(sp["yahoo"].tolist())
    days = finished_days(closes)
    if not days:
        sys.exit("Yahoo returned no complete trading day: not publishing a broken report.")
    path = lambda d: os.path.join(DOCS, "reports", f"{d:%Y-%m-%d}.html")
    # never before the first published report: this fills gaps, it does not invent an older history
    have = sorted(f[:-5] for f in os.listdir(os.path.join(DOCS, "reports")) if f.endswith(".html"))
    missing = [d for d in days if not os.path.exists(path(d)) and (not have or f"{d:%Y-%m-%d}" > have[0])]
    if not have:
        missing = days[-1:]
    print(f"  latest complete day {days[-1]:%Y-%m-%d}; to publish: "
          f"{', '.join(f'{d:%Y-%m-%d}' for d in missing) or 'nothing new'}")
    for d in missing:
        publish(sp, closes.loc[:d], path(d), latest=d == days[-1])
    if missing:
        write_archive()
    return [f"{d:%Y-%m-%d}" for d in missing]


def publish(sp, closes, report, latest):
    """One day's report, using only prices up to that day. The newest day is also the home page."""
    rets, last_day, starts = sm.compute_returns(closes)
    df = sp.merge(rets, on="yahoo")
    day = f"{last_day:%Y-%m-%d}"
    timeline = sm.sector_timelines(closes, df, last_day, starts)
    sm.write_html(df, last_day, starts, TOP, report, timeline)
    df[["symbol", "name", "sector", "price", "1D", "1W", "1M", "1Y"]].to_csv(
        os.path.join(DOCS, "data", f"{day}.csv"), index=False, float_format="%.6f")
    if latest:
        with open(report, encoding="utf-8") as fh:
            page = fh.read()
        link = ('<p style="font-family:system-ui,sans-serif;text-align:center;margin:2rem 0">'
                '<a href="archive.html">Reportes anteriores y gráficos por sector</a></p>\n')
        with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as fh:
            fh.write(page.replace("</body>", link + "</body>", 1) if "</body>" in page else page + "\n" + link)
        sm.plot_timelines(timeline, os.path.join(DOCS, "charts"))
    print(f"Built report for {day} ({len(df)} stocks)")


def write_archive():
    days = sorted((f[:-5] for f in os.listdir(os.path.join(DOCS, "reports")) if f.endswith(".html")),
                  reverse=True)
    items = "\n".join(f'    <li><a href="reports/{d}.html">{d}</a> &middot; '
                      f'<a href="data/{d}.csv">csv</a></li>' for d in days)
    charts = sorted(f for f in os.listdir(os.path.join(DOCS, "charts")) if f.endswith(".png"))
    imgs = "\n".join(f'  <img src="charts/{c}" alt="{c}" style="max-width:100%;margin:8px 0">' for c in charts)
    html = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>S&amp;P 500 sector movers: archivo</title>
<style>body{{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;line-height:1.5}}</style>
</head><body>
  <h1>S&amp;P 500: reporte diario por sector</h1>
  <p><a href="index.html">Último reporte</a>. Datos: Wikipedia y Yahoo Finance. Material educativo, no es recomendación de inversión.</p>
  <h2>Reportes anteriores</h2>
  <ul>
{items}
  </ul>
  <h2>Evolución por sector (último día)</h2>
{imgs}
</body></html>
"""
    with open(os.path.join(DOCS, "archive.html"), "w", encoding="utf-8") as fh:
        fh.write(html)


if __name__ == "__main__":
    build()
