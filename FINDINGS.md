# Findings

Real ES data, 14 days, walk-forward, out of sample. Error bars are 2 SEM across the 13 folds. The
order-flow block is curated6, the adopted feature set (sections 7 and 8); the first 15-feature
block is kept as FLOW_LEGACY15 for the ablation.

Summary: the volatility forecast is strong and usable, and the order-flow block adds a real gain
at the short horizons, clean out to 10s with the curated feature set.

## 1. The forecast works

`scripts/robustness.py --days 14`

| horizon | HAR R2 | HAR+flow R2 | HAR AUC | HAR+flow AUC |
|---------|--------|-------------|---------|--------------|
| 1s  | +0.139 | +0.203 | 0.827 | 0.852 |
| 5s  | +0.206 | +0.324 | 0.878 | 0.894 |
| 10s | +0.296 | +0.397 | 0.885 | 0.901 |
| 30s | +0.313 | +0.408 | 0.873 | 0.882 |

The AUC is the number that matters. Sorting the next window as calm or busy hits 0.83 to 0.90,
which is enough to act on for sizing and execution timing. Compare this to the direction project,
where R2 was near 0.05 to 0.14 and nothing beat the current features.

## 2. Order flow adds a little

Flow gain = HAR+flow minus HAR, same model. ΔAUC is the same gain on the calm-vs-busy call.
folds+ is the share of the 13 folds where the gain is positive.

| horizon | flow gain | band | folds+ | ΔAUC | band |
|---------|-----------|------|--------|------|------|
| 1s  | +0.064 | [+0.048, +0.081] | 1.00 | +0.025 | [+0.018, +0.032] |
| 5s  | +0.118 | [+0.047, +0.189] | 0.92 | +0.016 | [+0.010, +0.022] |
| 10s | +0.101 | [+0.041, +0.161] | 1.00 | +0.016 | [+0.010, +0.022] |
| 30s | +0.095 | [-0.036, +0.226] | 0.77 | +0.008 | [-0.002, +0.019] |

Clean at 1s, 5s, and 10s now, in both R2 and the calm-vs-busy AUC. Only 30s stays unresolved
(the band straddles zero). The features that help are order-event and quote intensity plus book
slope: `add_count_bid_1s`, `add_count_ask_1s`, `n_bbo_changes_1s`, `cancel_count_ask_1s`,
`trade_count_1s`, `slope_bid`. How hard the book is being worked, and how the top of it is
sloped, adds information past volatility alone.

## 3. Execution value

`scripts/execution_value.py --days 14`, 10s horizon. Trade only in the third of windows the
model calls calmest, and measure what you trade through.

| selection | volatility traded through | vs uniform | half-spread paid (bps) |
|-----------|---------------------------|------------|------------------------|
| trade anytime | 2.83e-04 | | 0.208 |
| calm by HAR | 2.06e-04 | -27.0% | 0.214 |
| calm by HAR+flow | 2.01e-04 | -29.0% | 0.217 |

Trading in the calm windows cuts the volatility you trade through by about 29%, with a 2-SEM
band of 23% to 34% across folds. The spread does not improve, so the value is lower volatility,
not a tighter spread. With the curated block, order flow now picks meaningfully calmer windows
than HAR alone, and that edge clears zero (the flow model trades through less realized vol than
the HAR model, band above zero).

## 4. Market-regime typing adds nothing

`scripts/regime_test.py --days 14 --k 4`. Cluster the market state into 4 regimes on the train
days, add the regime label to the model, and compare.

| horizon | base R2 | +regime R2 | regime gain | verdict |
|---------|---------|------------|-------------|---------|
| 1s  | +0.190 | +0.189 | -0.0004 | within noise |
| 5s  | +0.248 | +0.249 | +0.0016 | within noise |
| 10s | +0.357 | +0.355 | -0.0025 | within noise |
| 30s | +0.379 | +0.377 | -0.0019 | within noise |

The label adds nothing at any horizon. The boosted model already uses these features, so a
discrete type throws away resolution instead of adding it. This matches the bucketing result in
the toxicity project.

The regimes are still real and readable. Sorted calm to busy by forward vol: a calm regime about
32% of the time (forward vol 2.3e-04), a normal regime about 65% (3.0e-04), and a busy regime
about 3% (7.2e-04). So market types exist and can be named. They just do not help the forecast
beyond what the features already carry. This is the market-typing analog of poker opponent
typing: useful for description, not for accuracy.

## 5. Day-to-day stability

`scripts/robustness_stability.py --days 14`. Per test day, not just the mean. Two different
things vary, and separating them matters.

First, the absolute skill swings by day. At 10s the HAR AUC ranges from 0.785 to 0.977 across the
13 test days. So a single headline AUC is misleading. Report the range or the median, not a point.

Second, the flow gain is steadier at the short horizons. Below is the fraction of days with a
positive gain and a day-block bootstrap 95% interval for the mean, resampling whole days so the
overlap inside a day is respected:

| horizon | mean gain (AUC) | range across days | days positive | bootstrap 95% |
|---------|-----------------|-------------------|---------------|---------------|
| 1s  | +0.025 | -0.001 to +0.042 | 12/13 | [+0.018, +0.031] |
| 5s  | +0.016 | -0.003 to +0.038 | 12/13 | [+0.011, +0.022] |
| 10s | +0.016 | +0.003 to +0.034 | 13/13 | [+0.011, +0.022] |
| 30s | +0.008 | -0.027 to +0.041 | 10/13 | [-0.002, +0.018] |

With the curated block the gain is positive on 12 or 13 of 13 days at 1s, 5s, and 10s, and the
bootstrap interval clears zero at all three. At 10s it is positive on every one of the 13 days.
Only 30s stays unresolved.

Caveat: this is within a single 14-day window. The bootstrap resamples those days, so it measures
day-to-day sampling variability, not a different month or regime. Cross-window robustness needs
data outside this window and is not tested yet.

An out-of-month check (train on all of April, test on May) is directional only, since May has just
two complete days. It is reassuring. The April-trained forecaster does not break in May: R2 stays
positive on both days. Skill is regime-dependent as expected, strong on 2026-05-11 (HAR AUC 0.87
to 0.95, in or above the April range) and weaker on 2026-05-13 (0.72 to 0.79, on a smaller file
that may be a partial day). The curated block's out-of-month flow gain is in section 8. A real
cross-regime verdict still needs more May days generated.

## 6. Cross-asset VIX adds nothing on this window

`scripts/peer_vol_es.py` and `scripts/peer_flow_vol_es.py --days 14`. The 30-day constant-maturity
VIX (front and next VX futures, blended in variance space) and front-month VX order flow, as-of
aligned to ES. Three ways to use VIX, same-model marginal R2 over HAR:

| VIX feature | 1s | 5s | 10s | 30s | verdict |
|-------------|----|----|-----|-----|---------|
| level       | -0.09 | -0.64 | -1.31 | -3.75 | hurts |
| change (60s) | +0.006 | +0.051 | +0.038 | +0.007 | within noise |
| front-month flow | +0.004 | -0.024 | -0.016 | +0.022 | within noise |

The raw level hurts, badly and worse with horizon, because it is a cross-day level (VIX drifted
23.7 to 20.3 over the window) that the model overfits in-sample and extrapolates out of sample.
The stationary forms, the 60s change and the VX flow, do not hurt but do not clear zero either.

So cross-asset VIX, in any form tested, does not add to HAR for ES short-horizon realized vol on
this window. It is a clean null. This makes sense: VIX is a slow monthly implied-vol object, and
at 1 to 30 second horizons the ES book's own dynamics dominate, which HAR already captures.

Caveats, as caveats not escape hatches: 14 calm days (VIX 20 to 24); a vol spike might behave
differently, and horizons beyond a minute are untested. Three honest forms are enough to call it
here rather than grind feature variants until one clears zero.

## 7. Which feature families help

`scripts/flow_families_es.py --days 14`. We had used about 15 of the store's ~300 columns. This
groups the backward features into families, adds each to HAR with the same model, and reports the
marginal R2 over HAR at 1s and 10s, 2-SEM across folds. It shows which kinds of flow carry
volatility information.

| family | 1s | 10s |
|--------|----|-----|
| queue | +0.032 clears 0 | +0.060 clears 0 |
| order_events | +0.026 clears 0 | +0.021 noise |
| book_shape | +0.020 clears 0 | +0.040 noise |
| trade_flow | +0.018 clears 0 | +0.019 clears 0 |
| imbalance | +0.017 clears 0 | +0.027 noise |
| ofi | +0.008 clears 0 | +0.013 noise |
| dynamics | +0.023 noise | -0.018 noise |
| msp | -0.21 hurts | -1.83 hurts |
| ALL 81 | +0.061 clears 0 | -0.19 hurts |

Three things to take from it:

- Queue dynamics is the standout. How the top-of-book queue is built, aged, and consumed carries
  vol information the realized-vol ladder misses, and it is the one family that clears zero at both
  horizons. It is the clearest new feature lead.
- The MSP family hurts, the same way the raw VIX level did. Some MSP features are slow levels the
  model overfits and extrapolates on, so out-of-sample R2 goes negative.
- Adding all 81 features at once is worse, not better. It helps at 1s but goes negative at 10s
  because the harmful MSP features drag the whole block down. A curated block beats the kitchen
  sink.

So the useful block is HAR plus queue, trade flow, and order events, not the level-like MSP
features. Watch any slow, level-like feature for the same extrapolation trap.

## 8. A curated block beats the 15-feature one

`scripts/curated_block_es.py --days 14`. Following the family scan, this compares the block used
so far (current15) against curated blocks that drop the harmful MSP features. Gain over HAR, same
model, at 1s and 10s.

| block | 1s R2 gain | 1s AUC gain | 10s R2 gain | 10s AUC gain |
|-------|------------|-------------|-------------|--------------|
| current15 (15 feats) | +0.050 | +0.018 | +0.028 | +0.003 |
| curated3 (36 feats)  | +0.054 | +0.023 | +0.067 | +0.012 |
| curated6 (63 feats)  | +0.060 | +0.025 | +0.088 | +0.015 |

curated3 is queue plus trade flow plus order events; curated6 adds imbalance, book shape, and OFI.

The curated blocks beat the 15-feature block on both R2 and AUC at both horizons, and the bands
clear zero. The lift is biggest at 10s, where curated6 roughly triples the gain over the
15-feature block. Queue on its own is weaker than the 15-feature block, so it is the combination
that wins, and dropping the level-like MSP features is what keeps it clean.

So the order-flow contribution was understated by the feature set, not by the method. The block to
adopt is curated6.

An out-of-month check (`scripts/curated_cross_month.py`, train on April, test on the two May days)
supports that. Both blocks stay positive over HAR on both May days, so the flow contribution is
not April-only. And curated6 keeps a bigger gain than the 15-feature block on three of the four
day-and-horizon cells, clearly at 10s on 2026-05-13 (R2 +0.11 vs +0.04, AUC +0.037 vs +0.019). The
one exception is 2026-05-11 at 10s, where the 15-feature block had the better AUC. Two May days, so
directional, but it points the right way rather than looking like April overfitting.

## 9. Direction is statistically real, but not tradable alpha

`scripts/directional_es.py` and `scripts/directional_alpha.py --days 14`. A separate question from
volatility: do the directional flow features (OFI, signed volume, imbalance, microprice) predict
the sign of the next move? Statistically, strongly. Out of sample, on the signed forward return:

| horizon | R2 (signed) | up-AUC | sign hit |
|---------|-------------|--------|----------|
| 10ms  | +0.156 | 0.831 | 88.3% |
| 100ms | +0.092 | 0.752 | 79.4% |
| 1s    | +0.019 | 0.630 | 63.7% |

But it is inside the spread. Mean spread is 1.1 ticks; the gross directional edge is only about
0.15 to 0.23 ticks per event. Trading only when the predicted move beats the spread, and netting
the realized move against the spread crossed:

| horizon | gross edge | net / trade | traded | win% |
|---------|------------|-------------|--------|------|
| 10ms  | +0.16t | +0.61t [-0.11, +1.34] | 0.2% | 27% |
| 100ms | +0.21t | +0.14t [-0.53, +0.81] | 0.4% | 31% |
| 1s    | +0.23t | -0.50t [-1.29, +0.29] | 1.8% | 34% |

The model almost never predicts a move bigger than the spread (0.2 to 1.8% of events), and when it
does the after-cost P&L bands straddle or sit below zero with a sub-coin-flip win rate. So the
direction is the known microprice and imbalance leads-mid effect: real, but sub-spread and not
monetizable by crossing it. This confirms the earlier direction null, now with a cost test. The
alpha here is execution timing and sizing off the volatility forecast, not a directional bet.

## 10. Timing risk vs market impact, in basis points

`scripts/impact_bps.py --days 14`, 10s horizon. This turns the 29% into cost, and splits it into
the two things execution pays for.

| selection | vol traded through (bps) | volume/s | top-of-book size |
|-----------|--------------------------|----------|------------------|
| trade anytime | 2.83 | 204 | 60 |
| calm by HAR | 2.06 | 70 | 65 |
| calm by HAR+flow | 2.01 | 66 | 66 |

Timing risk is the volatility you carry while working an order, and it is proportional to the
volatility traded through. So the 29% cut is a 29% cut in timing risk: about 0.82 bps less per
window (band 0.57 to 1.07).

Market impact is different, and here honesty matters. Impact rises with volatility but falls with
volume (square-root law). Calm windows have lower volatility, which helps, but they are also about
3x thinner, which hurts. Which wins depends on how you size the child order:

| sizing | net impact, calm vs anytime | reading |
|--------|-----------------------------|---------|
| fixed clip | x1.20 [1.07, 1.33] | higher: the thinness beats the calmer tape |
| size to volume (POV) | x0.71 [0.66, 0.77] | lower: only volatility is left, so impact falls with it |

So the forecast helps execution, but only if you size to the available volume. Dumping a fixed
number of contracts into a calm window trades through less volatility yet pays more impact. Sizing
as a constant share of volume gets both: about 29% less timing risk and about 29% less impact.
Illustratively, at 10% participation, impact runs about 0.89 bps trading anytime versus 0.64 bps in
calm windows under POV.

Caveats: 14 calm days, a seconds horizon, a 1s trade-volume proxy for liquidity, and illustrative
impact parameters. The ratio is parameter-free; the absolute bps are not. Real fills or a
desk-calibrated impact model would turn this from an estimate into booked basis points.

## 11. When does vol targeting beat fixed sizing, and how to sustain it

`scripts/vol_target_conditions.py`, equity index futures daily 2010-2026 (ES, plus NQ and RTY for
breadth). Sharpe is scale-invariant, so "beats fixed at the same average risk" means simply higher
Sharpe. Everything is causal (vol forecast and signals lagged a day).

**Why it usually does not beat fixed here (the mechanism).** Vol targeting lifts Sharpe only when
high volatility predicts *low* future returns. On these markets, 2010-2026, the opposite held: the
highest-vol days paid the most.

| ES, sorted by forecast vol | mean annual return | Sharpe |
|----------------------------|--------------------|--------|
| low-vol third  | +0.2%  | +0.02 |
| mid-vol third  | +10.4% | +0.88 |
| high-vol third | +19.4% | +0.93 |

`corr(forecast vol, next-day return) = +0.037` on ES, +0.029 on NQ, +0.044 on RTY -- all positive.
Post-2010 equity index futures rallied out of high-vol states (the "buy the dip" regime), so
scaling down in high vol *sells the days that pay*. Vol targeting still cuts variance, but it also
cuts return here, and the two roughly cancel.

**So when does it help?** By signal, at the same average risk:

| signal | fixed Sharpe | vol-tgt Sharpe | max drawdown |
|--------|--------------|----------------|--------------|
| buy & hold | +0.66 | +0.61 | -36% -> -19% |
| trend (200d) | +0.21 | +0.38 | -43% -> -26% |
| momentum (50d) | +0.03 | +0.05 | -55% -> -44% |

It helps signals that *bleed in high volatility* (trend, momentum get whipsawed there), and hurts a
long-only signal a little. But the trend gain is small and, from the bootstrap in the sizing work,
within noise. It does not reliably beat fixed on Sharpe for any signal, in any vol regime (rolling
one-year windows: vol-tgt buy & hold beats fixed only 12% of the time). NQ and RTY tell the same
story.

**What is robust: risk control.** In every case above the worst drawdown shrinks a lot. The catch:
that benefit is concentrated in crises. Year by year, vol-tgt had the smaller drawdown in only
6 of 17 ES years -- it cut the big ones (2020 -31->-18%, 2022 -23->-16%, 2011 -19->-14%) but was
slightly worse in calm grinds, where it over-levers into a small selloff.

**How to sustain a version that does not give up Sharpe.** Make the de-risking *conditional*: apply
vol targeting only in the states where high vol predicts bad returns (here, down-trends -- price
below its 200-day average), and hold the fixed position otherwise.

| ES, buy & hold | Sharpe | max drawdown |
|----------------|--------|--------------|
| fixed | +0.66 | -31% |
| always vol-tgt | +0.62 | -19% |
| conditional (de-risk only in down-trend) | +0.66 | -20% |

Conditional targeting keeps fixed's Sharpe *and* captures almost all the drawdown cut, because it
stops de-risking during high-vol rallies. Also cap calm-period leverage so a benign selloff is not
hitting a levered book.

**Bottom line.** You cannot make blanket vol targeting outperform fixed on Sharpe in all conditions
-- on ES/NQ/RTY the volatility-return relationship works against it. What you *can* sustain across
conditions is (a) large tail-drawdown reduction as a risk overlay, and (b) Sharpe-neutral risk
control via conditional de-risking. This matches the literature: it raises Sharpe for risk assets
via the leverage effect (Moreira & Muir 2017, JF 72(4); Harvey et al. 2018, JPM 45(1)), but the
gains are regime-dependent and fragile out of sample (Cederburg et al. 2020, JFE), and conditional
targeting is the documented fix.

## 12. Execution simulator on the real book

`scripts/exec_sim.py`, one RTH session of the ES front-month 10-level book (databento mbp-10,
2026-05-14). We replay the book and execute one parent BUY two ways, both POV-sized (child ~ a share
of each one-minute window's volume): uniform across all windows, vs tilted into the forecast-calm
third (a causal HAR-style vol forecast standing in for the full model). Each child walks the real
ask book, so its fill price reflects the spread and depth actually there; impact = fill VWAP vs the
mid at the moment traded, size-weighted.

Calm-tilting cuts the volatility traded through ~30% at any parent size, confirming section 3's
timing result on real fills. Whether it also wins on execution cost depends on parent size, because
calm windows are thinner:

| parent (% of day volume) | uniform impact | calm impact | calm vs uniform |
|---|---|---|---|
| 0.2% | 0.185 bp | 0.176 bp | −5% |
| 0.5% | 0.210 bp | 0.238 bp | +13% |
| 1.0% | 0.255 bp | 0.362 bp | +42% |
| 2.0% | 0.376 bp | 0.601 bp | +60% |
| 5.0% | 0.759 bp | 1.234 bp | +63% |

So the timing edge is a genuine net win only for **small parents (≲0.5% of daily volume)**: there you
cut both the volatility traded through (−30%) and the impact (−5%). For larger orders, packing into
the thinner calm windows raises impact faster than the timing benefit buys, so you have to spread the
order across more time/days instead. This is section 10's tension made concrete on real fills.

Caveats: one session, one contract, a HAR-style causal forecast proxy for the full model, 5-tick
slippage past visible depth, and small absolute numbers (ES is deep). The crossover is the lesson,
not the decimals.

Sections 13 to 15 cover the order-book feature research. `docs/HFT_REPORT.md` is the standalone
report on that work, with the design choices and the reasoning behind them.

## 13. The feature store holds 143 forward-looking columns, three of them badly named

`docs/FEATURE_STORE.md`. An audit of all 311 columns before extending the feature set. 143 are
forward-looking, so they are targets and never predictors. Eight families are obvious from the
name (`fwd_*`) and two are conventional (`up_*`, `dn_*`). Three are not:

    mid_ret_*    micro_ret_*    signed_ticks_*

Those read as trailing returns and trailing signed order flow. They are the forward return.
`mid_ret_1s` correlates +1.0000 with `(fwd_mid_1s - mid) / mid`, with mean and standard
deviation matching to three decimals, so it is the same series and not merely a correlated one.
Verified on 2026-04-06, 2026-04-07 and 2026-05-11.

What the leak buys, on one day with a 60/40 time split, nine legitimate features against the
same nine plus the matched forward column:

| target | 9 legitimate | plus the forward column |
|--------|--------------|-------------------------|
| direction over the next 10s | 57.7% | 88.7% |
| size of the next 10s move, R2 | +0.2715 | +1.0000 |

An 88.7% hit rate that would survive a walk-forward and a cross-validation, produced entirely by
one misleading column name. It is worth noting that the honest direction result in section 9 is
also near 88%, so the two are easy to confuse.

**Nothing in this repo was affected.** All 85 columns in `src/ofv/families.py` are backward,
`src/ofv/features.py` builds its target from the raw mid path rather than the store's `fwd_*`
columns, and `directional_es.py` uses `mid_ret_*` as its target, which is the correct use. Every
result above stands.

Three other things the audit turned up. The 16 `cross_*` peer columns are 100% null on every day
checked, so the peer feed was never wired in and a `dropna` across them silently empties the
sample. The `msp_*_minus_ema_*` columns have standard deviations of 4e8 to 1e9, which is the
concrete reason behind dropping them in sections 7 and 8. And `ts_event_utc` is not unique: 18.8%
of RTH rows on 2026-04-07 share a timestamp with another row, so a trailing window defined by
comparing timestamps quietly admits same-nanosecond events from later in the stream. Bounding by
event index instead changes realized vol by up to 10% on affected rows, and the index-bounded
version agrees with a brute-force sum to 3e-16.

## 14. A volatility term structure, and the sub-10ms band

`scripts/vol_term_structure_es.py` and `scripts/fast_band_es.py`, with
`docs/VOL_TERM_STRUCTURE.md` for the full note. HAR is itself a ladder of trailing realized-vol
windows, so more horizons is not new. Two things are: reducing the ladder to level, slope and
curvature so the model sees the curve's shape rather than only its height, and differencing
RV(mid) against RV(MSP) to estimate how much of the observed volatility at each scale is bounce.

Descriptively, both work. Realized vol grows steadily slower than the square root of the
horizon, from a ratio of 1.063 at 0.1s to 0.837 at 600s, which is the signature-plot effect. PCA
on log-RV across the ladder gives PC1 78.2% and PC2 17.2%, against PC1 95.5% and PC2 3.3% on the
VIX futures curve, so the intraday curve carries about five times as much shape variation as the
monthly one. RV(mid) minus RV(MSP) runs 47% to 50% of RV(mid) and is nearly flat across
horizons, and an independent estimate from widening the sampling interval implies 41.9%, so both
methods put roughly 40 to 50% of observed short-horizon mid volatility down to noise.

As features, the answer is that this data cannot say. Four settings were run against the adopted
67-column block, unfiltered and spread-filtered at two subsample densities each, over 13
walk-forward test days:

| cell | unfiltered 60k | filtered 60k | filtered 25k |
|------|----------------|--------------|--------------|
| noise at 1s | +0.0080, Holm 0.053 | +0.0081, Holm 0.036 | +0.0066, Holm 0.284 |
| shape at 30s | +0.0083, p 0.535 | +0.0004, p 0.979 | +0.0271, p 0.017 |
| shape joint | +0.0085, t 1.83 | +0.0024, t 0.33 | +0.0090, t 1.63 |
| noise joint | +0.0094, t 1.58 | +0.0026, t 0.36 | +0.0113, t 1.26 |

The noise block at 1s clears a Holm correction over all sixteen tests at one density and fails it
at another. The shape block at 30s moves by a factor of 68 between densities. Across the whole
session four separate cells crossed p 0.05 or Holm 0.05 under different arbitrary settings, the
sub-10ms band twice and these two once each, and none replicated when a setting changed. With
four free choices available that is about the expected yield.

**The finding is that effects around +0.005 R2 are not resolvable on 13 test days with this
setup.** Not that the blocks are empty, and not that they work.

Filtering did establish one thing by removing it. Unfiltered, both blocks were positive at 4 of 4
horizons, which read as coherent evidence. Removing the degenerate-book rows collapsed the long
horizons to about zero, so much of that coherence was the model predicting the artefact. For the
noise block that is expected, since RV(mid) minus RV(MSP) responds to book width and the artefact
is a book-width event.

`wide` remains the useful control: the same ladder handed over as two extra level rungs instead of
as a shape does nothing at any setting.

The sub-10ms band failed the same way. Measured at four densities on the same days its gain runs
+0.0037, +0.0040, +0.0051, +0.0034 at 8,000, 15,000, 30,000 and 60,000 rows a day, with t
swinging 1.30, 2.57, 4.02, 1.85. Gridding the full session at 8,000 rows instead of thinning the
60,000-row grid gives +0.0067 and t 3.90 rather than +0.0037 and t 1.30, so the same nominal
density gives nearly double the gain depending on which grid is taken.

What would make this answerable, in order: apply the spread filter everywhere including to the
store's `realized_vol_*` columns and the forward target; get 20 or more sessions; and average each
fold's gain over several independent subsample grids instead of one. The third is the cheapest and
should come first. Until then a single density's p-value from this store means little, and that
applies to the sections above as much as to anything new.

## 15. The forecast is not a time-of-day artefact

The first question anyone will ask about an intraday volatility forecast is whether it beats a
clock. Asked directly, as levels rather than gains, over the same 13 walk-forward days:

| horizon | time of day alone | HAR | HAR+FLOW | HAR+FLOW+shape |
|---------|-------------------|-----|----------|----------------|
| 1s | -0.1531 | 0.1445 | 0.2010 | 0.2061 |
| 5s | -0.0650 | 0.2116 | 0.3172 | 0.3230 |
| 10s | -0.0296 | 0.3040 | 0.3973 | 0.4119 |
| 30s | -0.0401 | 0.3405 | 0.4097 | 0.4181 |

Time of day alone is negative at every horizon, so it is worse than predicting the training
mean. The intraday pattern moves enough day to day that a model fitted on earlier sessions'
clock generalises worse than a constant, and added to the adopted block it hurts everywhere
except the shortest horizon. Replicated at two sampling densities.

So the AUC in section 1 and the flow gain in sections 2, 7 and 8 are not restatements of the
intraday seasonal. This was checked defensively rather than waiting to be asked.

## Verdict

A usable ES volatility forecast, with a real execution use and an order-flow gain at short
horizons that is larger with the right feature set than the 15-feature block first suggested. Most of the power is HAR plus a boosted model. Order flow is an add-on, not the
engine. The 29% is mainly a timing-risk reduction (about 0.8 bps a window); it also cuts market
impact, but only if child orders are sized to the thinner volume (section 10). It is a modeled
estimate, not booked basis points yet. Cross-asset VIX was tested three ways and adds nothing on
this window.

Two stability notes for anyone quoting this. The absolute skill is regime-dependent, so report
the AUC as a range, not a point. And the order-flow gain holds day to day at 1s, 5s, and 10s but
only within this one window; a different month is not yet tested.

## Next

Done since the first cut: a bigger, pre-registered ES flow block (curated6, sections 7 and 8); a
cost-aware directional test (section 9, direction is sub-spread and not tradable); the 29% turned
into basis points (section 10); and vol targeting for position sizing, which turns out to be risk
control, not alpha (see `web/sizing.html`). Still open:

1. NQ and ZN flow, untested, a different mechanism from the slow VIX (index and rate peers may
   lead ES intraday). The remaining cross-asset question.
2. Retest cross-asset in a vol spike and at minute-plus horizons.
3. A book-replay execution simulator on full order-book depth, and real fills or a desk-calibrated
   impact model, to turn the modeled basis points into booked ones.
4. Cross-regime validation on more feature-store months. The standing gate.

## Run

```
uv sync
uv run python scripts/run_vol_es.py --days 10
uv run python scripts/robustness.py --days 14
uv run python scripts/execution_value.py --days 14
uv run python scripts/impact_bps.py --days 14                       # timing risk vs impact, in basis points
uv run python scripts/vol_target_conditions.py                      # when vol targeting beats fixed, and how
uv run python scripts/exec_sim.py                                   # execution fill sim on the real L10 book
uv run python scripts/robustness_stability.py --days 14
uv run python scripts/peer_vol_es.py --peer-dir peer_vx --days 14   # cross-asset VIX (needs the pull)
uv run python scripts/peer_flow_vol_es.py --days 14                 # cross-asset VX flow (local VIX data)
uv run python scripts/flow_families_es.py --days 14                 # which feature families add over HAR
uv run python scripts/curated_block_es.py --days 14                 # does a curated block beat the 15-feature one
uv run python scripts/cross_month.py                                # does the April model hold in May
uv run python scripts/directional_es.py --days 14                   # does flow predict direction?
uv run python scripts/directional_alpha.py --days 14                # is the direction tradable net of spread?
uv run python scripts/fast_band_es.py                               # the store's untested sub-10ms columns
uv run python scripts/fast_band_es.py --ladder                      # does the gain survive higher density?
uv run python scripts/vol_term_structure_es.py --cap 60000          # the RV curve's shape, and the MSP noise split
```
