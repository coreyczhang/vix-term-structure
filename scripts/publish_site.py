"""Rebuild the tool pages inside the shared site shell and publish them to GitHub Pages.

The private project repo holds the page bodies (`web/*.html`). Each one is a fragment: its own
style block and markup, no masthead and no footer. This script wraps every fragment in the shared
shell below, which is what makes the set read as one site rather than a folder of standalone
files. Edit the shell here, not in the fragments, so the chrome cannot drift between pages.

The public repo `es-position-sizing` serves the result at
https://coreyzhang76.github.io/es-position-sizing.

    uv run python scripts/publish_site.py                # rebuild, copy, commit, push public repo
    uv run python scripts/publish_site.py --no-push      # rebuild + copy only (inspect first)
    uv run python scripts/publish_site.py --pages-repo PATH
"""
from __future__ import annotations

import argparse
import os
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(REPO, "web")
DEFAULT_PAGES = os.path.join(os.path.dirname(REPO), "es-position-sizing")

CODE = "https://github.com/CoreyZhang76/vix-term-structure"

# The primary navigation, in order. Every page carries the same one.
NAV = [
    ("index.html", "Overview"),
    ("term_structure.html", "VIX term structure"),
    ("sizing.html", "Position sizing"),
    ("forecaster.html", "Volatility forecaster"),
    ("review.html", "Research note"),
]

# The hero band is shell-owned, so the title and the line under it live here rather than in the
# fragment. Keeping them together is what stops the five pages opening in five different ways.
# (fragment, repo copy, live filename, <title>, nav key, hero heading, hero lede)
PAGES = [
    ("summary.html", "summary_standalone.html", "index.html",
     "Hull Tactical Research | Forecasting and trading volatility", "index.html",
     "Forecasting and trading volatility",
     "How wide the range of outcomes is in the S&amp;P 500, from the order book at seconds out to "
     "the VIX term structure at months."),
    ("summary.html", "summary_standalone.html", "summary.html",
     "Hull Tactical Research | Forecasting and trading volatility", "index.html",
     "Forecasting and trading volatility",
     "How wide the range of outcomes is in the S&amp;P 500, from the order book at seconds out to "
     "the VIX term structure at months."),
    ("sizing.html", "sizing_standalone.html", "sizing.html",
     "Position sizing with a volatility forecast | Hull Tactical Research", "sizing.html",
     "Position sizing",
     "One signal, sized two ways. Volatility targeting trades a little return for a much smaller "
     "drawdown."),
    ("forecaster.html", "forecaster_standalone.html", "forecaster.html",
     "Busy-window volatility forecaster | Hull Tactical Research", "forecaster.html",
     "Busy-window forecaster",
     "The estimated chance that the next ten seconds is busy, read from the order flow as it "
     "stands."),
    ("term_structure.html", "term_structure_standalone.html", "term_structure.html",
     "The VIX term structure trade | Hull Tactical Research", "term_structure.html",
     "The VIX term structure trade",
     "Short the front of the VIX curve and hold a later month against it. Drag the hedge to watch "
     "the crash come out."),
    ("review.html", "review_standalone.html", "review.html",
     "The VIX calendar spread | Hull Tactical Research", "review.html",
     "The VIX calendar spread",
     "Premium, crash exposure and where to set the hedge ratio. Front against second month VIX "
     "futures, 2013 to 2026, out of sample."),
]

# Shell styles only. Everything inside .wrap belongs to the page fragment. The fragment's own
# style block is emitted after this one, so a page rule beats a shell rule at equal specificity;
# the shell overrides deliberately, through a descendant selector, where it has to.
SHELL_CSS = """
  :root{
    --bg:#edf0f1;--surface:#ffffff;--line:#d7dde1;
    --ink:#012643;--ink-2:#5a5a5a;--ink-3:#8a9096;--accent:#009cde;
    /* Montserrat for headings and Roboto for text, matching hulltacticalfunds.com. Both fall
       back to the system stack, so the pages hold their shape if the webfont never arrives. */
    --display:"Montserrat","Helvetica Neue",Arial,system-ui,sans-serif;
    --sans:"Roboto","Helvetica Neue",Arial,system-ui,sans-serif;
    --mono:"Roboto","Helvetica Neue",Arial,system-ui,sans-serif;
  }
  *{box-sizing:border-box}
  html{-webkit-text-size-adjust:100%}
  body{margin:0;background:var(--bg);color:var(--ink-2);font-family:var(--sans);line-height:1.6;
    -webkit-font-smoothing:antialiased;display:flex;flex-direction:column;min-height:100vh}
  main{display:block;flex:1}

  .sitebar{position:sticky;top:0;z-index:30;background:var(--surface);
    border-bottom:1px solid var(--line);box-shadow:0 1px 2px #0126430a}
  .sitebar-in{max-width:1000px;margin:0 auto;padding:0 22px;display:flex;align-items:center;
    justify-content:space-between;gap:10px 26px;flex-wrap:wrap;min-height:58px}
  .brand{display:flex;align-items:baseline;gap:9px;text-decoration:none;padding:11px 0 9px}
  .brand-name{font-size:19px;font-weight:700;color:var(--ink);letter-spacing:-.015em}
  .brand-sub{font-size:10px;letter-spacing:.17em;text-transform:uppercase;color:var(--ink-3)}
  .sitenav{display:flex;flex-wrap:wrap;gap:0 22px}
  .sitenav a{font-size:12px;letter-spacing:.06em;text-transform:uppercase;font-weight:600;
    color:var(--ink-3);text-decoration:none;padding:7px 0 6px;border-bottom:2px solid transparent;
    white-space:nowrap}
  .sitenav a:hover{color:var(--ink)}
  .sitenav a.on{color:var(--ink);border-bottom-color:var(--accent)}

  /* margin:0 because a page fragment may style bare <section>, and the hero is one. */
  .hero{margin:0;background:linear-gradient(155deg,#012643 0%,#023a63 60%,#02507f 100%);color:#fff}
  .hero-in{max-width:1000px;margin:0 auto;padding:46px 22px 42px}
  .hero h1{font-family:var(--display);font-size:clamp(25px,4.1vw,42px);font-weight:600;
    text-transform:uppercase;letter-spacing:.005em;line-height:1.14;margin:0;color:#fff}
  .hero p{margin:15px 0 0;max-width:66ch;font-size:15.5px;line-height:1.65;color:#c8dcea}

  main>.wrap{padding-top:34px}
  main .wrap>h1{display:none}

  /* Section headings in the house style: uppercase, accent, no rule underneath. Scoped to
     section-level headings, so a heading that labels a control panel keeps the page own style. */
  main section>h2{font-family:var(--display);font-size:clamp(16px,2.3vw,21px);font-weight:600;
    text-transform:uppercase;letter-spacing:.01em;color:var(--accent);
    margin:0 0 15px;padding:0;border:0}
  main section{margin-top:40px}
  main p{font-size:15px;line-height:1.72}
  /* One plain sentence under a section heading, saying what the section establishes before the
     reader decides whether to read the detail under it. */
  main .lead{font-size:16.5px;line-height:1.62;color:var(--ink);font-weight:500;
    margin:0 0 17px;max-width:66ch}
  main li{font-size:15px;line-height:1.72}

  .sitefoot{border-top:1px solid var(--line);background:var(--surface);margin-top:34px}
  .sitefoot-in{max-width:1000px;margin:0 auto;padding:20px 22px 28px;display:flex;flex-wrap:wrap;
    gap:6px 30px;justify-content:space-between;font-size:12.5px;color:var(--ink-3)}
  .sitefoot p{margin:0;max-width:62ch}
  .sitefoot a{color:var(--accent);text-decoration:none;font-weight:600}
  .sitefoot a:hover{text-decoration:underline}

  @media(max-width:620px){
    .sitebar-in{padding:0 16px;min-height:0}
    .sitenav{gap:0 15px;padding-bottom:7px}
    .sitenav a{font-size:11px;letter-spacing:.04em}
    .brand{padding:10px 0 6px}
  }
"""


def shell_nav(current: str) -> str:
    items = "\n".join(
        '      <a href="%s"%s>%s</a>' % (href, ' class="on"' if href == current else "", label)
        for href, label in NAV
    )
    return items


def wrap(src: str, title: str, current: str, heading: str, lede: str) -> str:
    body = open(os.path.join(WEB, src), encoding="utf-8").read()
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700&family=Roboto:wght@400;500;700&display=swap">
<style>{SHELL_CSS}</style>
</head>
<body>
<header class="sitebar">
  <div class="sitebar-in">
    <a class="brand" href="index.html">
      <span class="brand-name">Hull Tactical</span><span class="brand-sub">Research</span>
    </a>
    <nav class="sitenav">
{shell_nav(current)}
    </nav>
  </div>
</header>

<section class="hero">
  <div class="hero-in">
    <h1>{heading}</h1>
    <p>{lede}</p>
  </div>
</section>

<main>
{body}
</main>

<footer class="sitefoot">
  <div class="sitefoot-in">
    <p>Out-of-sample results on real market data. Research prototypes, not live strategies.</p>
    <p><a href="{CODE}">Code and method</a></p>
  </div>
</footer>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pages-repo", default=DEFAULT_PAGES)
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    for src, standalone, target, title, current, heading, lede in PAGES:
        doc = wrap(src, title, current, heading, lede)
        open(os.path.join(WEB, standalone), "w", encoding="utf-8").write(doc)          # repo copy
        open(os.path.join(args.pages_repo, target), "w", encoding="utf-8").write(doc)  # live site
        print("built", target)

    if args.no_push:
        print("skipped push (--no-push)")
        return
    subprocess.run(["git", "-C", args.pages_repo, "add", "-A"], check=True)
    st = subprocess.run(["git", "-C", args.pages_repo, "status", "--porcelain"],
                        capture_output=True, text=True).stdout.strip()
    if not st:
        print("public site already up to date")
        return
    subprocess.run(["git", "-C", args.pages_repo, "commit", "-m",
                    "Update interactive tools from source"], check=True)
    subprocess.run(["git", "-C", args.pages_repo, "push"], check=True)
    print("pushed to public Pages repo")


if __name__ == "__main__":
    main()
