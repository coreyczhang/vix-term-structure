# Pulling the VIX futures data (Databento)

The cross-asset step uses VIX futures from Databento. This is the recipe.

## Feed

- Dataset: `XCBF.PITCH`, the Cboe Futures Exchange (CFE) primary PITCH feed. History from 2018.
- Root: `VX` (VIX futures). Mini is `VXM`.
- Continuous symbology, calendar roll: `VX.c.0` is the front month, `VX.c.1` is the next. Pass
  `stype_in="continuous"`.
- Access: an API key in `DATABENTO_API_KEY`. Requests are paid, so pull deliberately.

## Schemas we pull

- `definition`: contract expiries, so we can compute days-to-expiry.
- `ohlcv-1s`: 1-second bars, used for the level (close), front and next.
- `trades` and `mbp-1` (optional): the VX order flow, front month, for the peer flow features.

`scripts/pull_vix_databento.py` pulls these over the ES store's date range.

## Building the two peer signals

1. Constant-maturity VIX level. Take the front and next levels and their days-to-expiry, and
   blend them to a fixed 30-day horizon with `ofv.peer.constant_maturity_level`. That gives a
   single continuous level series.
2. VX order flow. Compute the same flow features we use on ES (intensity, imbalance, VPIN) on
   the VX front month.

## Aligning to ES

Both signals are put onto ES event times with a backward-looking as-of join,
`ofv.align.asof_align`: for each ES event at time t, take the latest VX value at or before t.
This keeps the peer feature causal, so an ES prediction never uses VX data from after t. VX and
ES trade on different venues and hours, so only the overlapping session is kept.

## Then

Add the aligned peer signals to the HAR baseline and run the same benchmark used for ES, so the
peer gain is measured against HAR the same way. Report the constant-maturity level and the VX
flow separately, so we can see which one helps.
