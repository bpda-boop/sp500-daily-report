"""
Builds the daily S&P 500 sector movers site in docs/ (served by GitHub Pages).

    docs/index.html                 latest report (top gainers / losers per sector, 1D 1W 1M 1Y)
    docs/reports/YYYY-MM-DD.html    one copy per trading day (history)
    docs/archive.html               list of all daily reports
    docs/charts/*.png               sector timelines of the latest day
    docs/data/YYYY-MM-DD.csv        the numbers behind each report

Run locally:   py build_site.py
GitHub Actions runs it every weekday after the close (see .github/workflows/daily.yml).
Data: Wikipedia (S&P 500 list) + Yahoo Finance (prices). Educational, not investment advice.
"""
import os
import sys

import matplotlib

matplotlib.use("Agg")
import sector_movers as sm  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "docs")
TOP = 10


def build():
    for sub in ("reports", "charts", "data"):
        os.makedirs(os.path.join(DOCS, sub), exist_ok=True)

    print("S&P 500 list from Wikipedia...")
    sp = sm.get_sp500()
    print("Prices from Yahoo Finance...")
    closes = sm.get_prices(sp["yahoo"].tolist())
    rets, last_day, starts = sm.compute_returns(closes)
    df = sp.merge(rets, on="yahoo")
    if len(df) < 400:
        sys.exit(f"Only {len(df)} stocks came back from Yahoo: not publishing a broken report.")
    day = f"{last_day:%Y-%m-%d}"
    print(f"  {len(df)} stocks, latest trading day {day}")

    timeline = sm.sector_timelines(closes, df, last_day, starts)
    report = os.path.join(DOCS, "reports", f"{day}.html")
    sm.write_html(df, last_day, starts, TOP, report, timeline)
    with open(report, encoding="utf-8") as fh:
        page = fh.read()
    link = ('<p style="font-family:system-ui,sans-serif;text-align:center;margin:2rem 0">'
            '<a href="archive.html">Reportes anteriores y gráficos por sector</a></p>\n')
    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(page.replace("</body>", link + "</body>", 1) if "</body>" in page else page + "\n" + link)
    df[["symbol", "name", "sector", "price", "1D", "1W", "1M", "1Y"]].to_csv(
        os.path.join(DOCS, "data", f"{day}.csv"), index=False, float_format="%.6f")
    sm.plot_timelines(timeline, os.path.join(DOCS, "charts"))
    write_archive()
    print(f"Built report for {day}")
    return day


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
