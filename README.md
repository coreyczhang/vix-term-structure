# Order flow improves short-horizon ES volatility forecasts; the next step needs peer data

## Recommendation

Continue this as a firm-owned side project in the hft-features lab. It delivers a usable ES
volatility forecast today and a measured read on what order flow adds. To go further I need the
NQ, VIX, and ZN front months loaded into the store, the same ingest we already run for ES.
Owner and effort: [name], about [rough estimate].

## 1. The forecast is usable now

On 14 days of real ES, out of sample, it sorts the next window as calm or busy at AUC 0.83 to
0.89. Most of that is the HAR benchmark, the standard volatility model, which alone reaches 0.83
to 0.89; the order-flow work adds to it rather than creating it. Used for execution timing,
trading in the forecast-calm windows cuts the volatility you trade through by about 28%, with a
fold-level band of 22% to 33%. Not yet converted to basis points.

## 2. Order flow is a real but modest addition

Order flow adds a small, clean gain over HAR at the short horizons, driven by trade and quote
intensity.

| horizon | HAR AUC | HAR+flow AUC | AUC gain |
|---------|---------|--------------|----------|
| 1s  | 0.826 | 0.845 | +0.019 |
| 5s  | 0.878 | 0.883 | +0.005 |
| 10s | 0.886 | 0.892 | +0.006 |
| 30s | 0.874 | 0.880 | +0.006 |

The AUC gain is order flow minus HAR, same model on both sides. It clears its error bar at 1s
and 10s and is positive but not significant at 5s and 30s. In variance-explained terms the R2
gain is +0.05 at 1s and +0.04 at 10s, same pattern.

## Why believe it

Same model on the baseline and the test, so the gain is the features and not the model. Error
bars are across days. The target is forward only and every feature is backward, so there is no
leakage. The kill rule was fixed before running. An explicit market-regime label was also tested
and added nothing, which confirms the model already uses those features.

## Next

Load NQ, VIX, and ZN and test cross-asset flow, since VIX is a volatility instrument and the
natural place to look. Then an impact model to turn the 28% into basis points. The approach grew
out of variance thinking from my poker engine, as origin only.

## Details

Method, full tables, and run instructions are in the repo, in [METHOD.md](METHOD.md) and
[FINDINGS.md](FINDINGS.md).
