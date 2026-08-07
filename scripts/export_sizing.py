"""Build the daily ES series behind the position-sizing tool and bake it into web/sizing.html.

The tool (web/sizing.html) is self-contained: the daily data is embedded as a `var DATA=...;`
line. Re-run this after refreshing the data to regenerate that line in place.

Data: last N_FILES daily closes from ES_minute (one close per day), close-to-close log returns,
a momentum signal is computed in the page itself, and a causal EWMA vol forecast (the thing this
project forecasts, at a coarser horizon) is what sizing scales against. Nothing here peeks forward.
"""
import glob
import json
import os
import re

import numpy as np
import pandas as pd

ES_DIR = r"F:\data\databento\ES_minute"
HTML = os.path.join(os.path.dirname(__file__), "..", "web", "sizing.html")
N_FILES = None   # None = full history; the risk-control result is robust across regimes


def build():
    fs = sorted(glob.glob(os.path.join(ES_DIR, "*.parquet")))
    if N_FILES:
        fs = fs[-N_FILES:]
    closes, dates = [], []
    for f in fs:
        try:
            c = pd.read_parquet(f, columns=["close"])["close"]
        except Exception:
            continue
        if len(c):
            closes.append(float(c.iloc[-1]))
            dates.append(os.path.basename(f).split(".")[0])
    close = pd.Series(closes, index=dates, dtype="float64")
    r = np.log(close / close.shift(1)).dropna()
    sigma = np.sqrt((r**2).ewm(halflife=20).mean())   # causal daily vol forecast
    return {"dates": r.index.tolist(),
            "r": [round(float(x), 6) for x in r.to_numpy()],
            "sigma": [round(float(x), 6) for x in sigma.to_numpy()]}


def main():
    data = build()
    blob = "var DATA=" + json.dumps(data, separators=(",", ":")) + ";"
    html = open(HTML, encoding="utf-8").read()
    # replace the embedded data line in place (falls back to the build marker on first run)
    if re.search(r"^var DATA=.*;$", html, flags=re.M):
        html = re.sub(r"^var DATA=.*;$", blob, html, count=1, flags=re.M)
    else:
        html = html.replace("/*__DATA__*/", blob)
    open(HTML, "w", encoding="utf-8").write(html)
    print(f"baked {len(data['r'])} days ({data['dates'][0]}..{data['dates'][-1]}) into {HTML}")


if __name__ == "__main__":
    main()
