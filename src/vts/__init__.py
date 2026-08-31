"""Vol term structure: the shared pieces for the VIX-curve work.

`cboe.py` and `yahoo.py` pull the free public data (no vendor key), `curve.py` rebuilds the
point-in-time VX curve from per-expiry settlements, `stats.py` scores a return stream.
"""
