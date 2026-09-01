"""Rebuild the standalone tool pages and publish them to the public GitHub Pages repo.

The private project repo holds the source (web/sizing.html, web/forecaster.html). The public repo
`es-position-sizing` serves them at https://coreyzhang76.github.io/es-position-sizing. Run this
after editing either source page to update the live site, so the site never drifts from the code.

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

# (source fragment, repo standalone copy, filename in the public site, <title>)
# The summary/overview is the landing page (index.html); it links to the two tools.
PAGES = [
    ("summary.html", "summary_standalone.html", "index.html",
     "Order-flow & volatility research — Hull Tactical"),
    ("summary.html", "summary_standalone.html", "summary.html",
     "Order-flow & volatility research — Hull Tactical"),
    ("sizing.html", "sizing_standalone.html", "sizing.html",
     "Position sizing with a volatility forecast — Hull Tactical"),
    ("forecaster.html", "forecaster_standalone.html", "forecaster.html",
     "ES short-term volatility forecaster — Hull Tactical"),
    ("term_structure.html", "term_structure_standalone.html", "term_structure.html",
     "The VIX term structure trade — Hull Tactical"),
    ("review.html", "review_standalone.html", "review.html",
     "VIX term structure: what I tested and what held up — Hull Tactical"),
]


def wrap(src: str, title: str) -> str:
    body = open(os.path.join(WEB, src), encoding="utf-8").read()
    return (f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{title}</title>\n</head>\n<body>\n{body}\n</body>\n</html>\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pages-repo", default=DEFAULT_PAGES)
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    for src, standalone, target, title in PAGES:
        doc = wrap(src, title)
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
