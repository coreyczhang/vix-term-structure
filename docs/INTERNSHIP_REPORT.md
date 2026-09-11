# Internship report

Futures order-flow feature research
Summer 2026

## Summary

I asked one question at two time scales. How much will the S&P 500 move. What is that worth. At
the scale of seconds I read the ES order book. At the scale of months I read the VIX futures
curve.

Three results hold up. Short-horizon volatility is forecastable on ES. That forecast has a
deployable use in execution timing. A VIX calendar spread earns the volatility risk premium while
shedding most of the crash risk of directly shorting the front.

One new feature came out of the order-book work. The volatility ladder in the feature store stops
at 10 seconds. Extending it to 2 minutes improves the forecast measurably which would just need to be an additional column.

I also found two data problems in the shared feature store. One of them affects anyone who
computes realized volatility from it.

## Terms used here

| term | what it means |
|---|---|
| realized volatility | how much the price actually moved over a window |
| out of sample | scored on data the model never saw while fitting. Every number in this report is out of sample |
| R2 | the share of variation a model explains. Zero means no better than guessing the average |
| AUC | how well a model sorts two cases apart. 0.5 is a coin flip. 1.0 is perfect |
| HAR | the standard volatility benchmark. It predicts future movement from recent movement measured over several window lengths |
| t statistic | how many standard errors a result sits from zero. Above 2 is the usual bar |
| walk-forward | fit on past sessions, score the next one, then roll forward |
| variance risk premium | the gap between the movement people pay to be protected from and the movement that arrives |
| Sharpe ratio | return divided by risk. Higher is better |
| crash beta | how much a position loses on the days the S&P falls hardest |
| basis point | one hundredth of one percent |
| block bootstrap | a resampling test that keeps day-to-day clustering intact |
| contango | later-dated futures cost more than nearer ones |

## Builds

| component | function |
|---|---|
| `src/ofv/` | the intraday forecaster. Forward volatility target, feature families, model arms, scoring |
| `src/ofv/vol_curve.py` | the intraday volatility ladder and its shape reduction |
| `src/vts/` | the VIX curve engine. Free data pulls, point-in-time curve, roll-aware backtester, statistics |
| `scripts/` | 58 scripts. One question each. Mapped in `scripts/README.md` |
| `web/` | four interactive tools, published to GitHub Pages |

The VIX half runs on free Cboe and Yahoo data.

## Intraday volatility forecasting

I predict how much ES will move over the next 1, 5, 10 and 30 seconds. The inputs come from the
order book.

The benchmark is HAR. HAR predicts future movement from recent movement. The test arm adds
order-flow features on top of HAR. I hold the model type fixed on both sides. Any gain therefore
comes from the features and not from the model.

The forecast sorts the next window into calm or busy at AUC 0.83 to 0.90. Order flow adds real
information at short horizons. It is worth +0.025 R2 at 1 second over HAR alone.

I then asked which kinds of order flow carry that information. Queue dynamics stands out. Queue
dynamics describes how the best bid and offer get built up. It also describes how long they sit
and how they get consumed. That carries information the HAR ladder misses. A curated block of 63
features beats a first block of 15 at both horizons.

One family hurts. The MSP features are slow-moving levels. A tree model splits on them and then
extrapolates badly outside the fitted range. Adding all 81 features at once does worse than a
curated block.

## Execution timing

The forecast has one clear commercial use. Trade in the windows the model calls calm.

Doing that cuts the volatility traded through by about 29%. The range across sessions runs 23 to
34%. In basis points that is roughly 0.8 bps of timing risk per window.

The result holds only for small parent orders, under about 0.5% of daily volume. Above that,
concentrating the order into fewer windows moves the price against you and eats the gain. I
verified this on a fill simulator running on the real ten-level book.

This is risk reduction rather than alpha. The trade happens either way. The forecast improves when
it happens.

## The VIX term structure

VIX futures price in more movement than actually arrives. The gap averages about 6.2 volatility
points and holds on 91% of days. This is the effect that makes insurance profitable to sell.
Buyers pay above fair value for protection.

Selling volatility therefore pays on average. The problem is the crash. Directly shorting the
front contract takes the full equity crash. On 5 February 2018 the front contract rose 113% in one
day. An unlevered short lost more than its notional.

I traded the shape of the curve instead. Short the front contract. Hold the next contract against
it. Both legs jump together in a spike. Most of the crash cancels. Between spikes the two legs
behave differently. The front contract sits near expiry and has to fall toward the current VIX
level. It decays fast. The later leg sits further out and barely moves. The spread keeps that
difference.

I rebuilt this on free Cboe settlement data covering 2013 to 2026.

| trade | Sharpe | worst day | beta to S&P | crash beta |
|---|---|---|---|---|
| naked short front | +0.50 +/- 0.57 | -113% | +3.82 | +3.68 |
| calendar spread | +0.51 +/- 0.58 | -15% | +0.56 | +0.48 |

The spread does not earn more per unit of risk. A paired bootstrap on the difference gives +0.01
with p of 0.94. What it buys is 13% of the crash exposure at the same return. That is the durable
result. It is a safer way to hold short volatility. It is not a free Sharpe.

I also built the VIX options surface. Selling the upside call skew looks attractive and nets
negative once a spike arrives. The useful side is buying it. Long VIX calls are a tail hedge with
a known maximum cost. That is the crash floor the calendar spread still lacks.

## The hedge ratio

The spread needs a sizing rule. How much of the long leg do you hold per unit of the short leg.

I derived it from the shock betas. Each leg has a measured sensitivity to VIX moves. Dividing one
by the other gives the ratio that cancels the shock. On VXX against VXZ that gives about 2.9.

I then searched the ratio and its update frequency together. They interact through one channel.
That channel is turnover. Turnover is the only route by which costs enter.

Three findings came out.

**The monthly roll dominates turnover.** Rolling the whole position into the next contract is 94%
of all trading. Rebalancing the ratio is 6%.

**A no-trade band makes turnover worse.** A band is the standard tool for trading less. It cuts
the 6% and inflates the 94%. A wide band leaves a larger ratio on the book. The roll scales with
position size. The band saves 1.8 units a year and costs 5.4.

**The estimator matters more than the cadence.** Dividing one beta by another is unstable by
construction. The denominator drifts toward zero and the ratio explodes. It reached 31.9 uncapped
against 2.8 for a direct regression of one leg on the other. Return is not measurably different
between them, with p of 0.30. The case rests on stability rather than return.

I priced borrow on the short leg. Two percent a year costs 0.06 of Sharpe. No ranking flips below
19.7% a year. I had called borrow the largest open question. I was reasoning from direction
without checking magnitude.

## Order book feature research

My mentor asked for a feature rather than a strategy. I went back to the order book.

The premise was that the lab's volatility features are all levels. HAR hands the model a ladder of
trailing volatility windows as levels. Nothing describes the shape of that ladder. A rising shape
means calm now and building. A falling shape means a burst decaying. Those imply opposite
execution decisions at the same level of volatility.

I built two things. A reduction of the ladder to level, slope and curvature. A split of observed
movement into real price change and bid-ask flicker, using the in-house MSP fair value.

Both looked strong against the baseline. The shape block gained +0.025 and the noise block +0.032.

Then I tested them against two raw long-horizon volatility columns from the same ladder. Both
collapsed. The shape block gained nothing with a t of -0.50. The noise block gained nothing with a
t of +0.14. Each had been an indirect route to the same information. That information is trailing
volatility measured beyond 10 seconds.

The direct route wins.

| block | gain over the adopted 67-feature block | t | sessions positive |
|---|---|---|---|
| 2-minute and 10-minute rungs | +0.0370 | 10.84 | 27 of 27 |
| 2-minute rung alone | +0.0334 | 10.78 | 27 of 27 |
| shape reduction | +0.0249 | 8.59 | 26 of 27 |
| time of day, the control | -0.0011 | -0.16 | 20 of 27 |

The 2-minute rung supplies 90% of the gain. In practice this is one column.

The mechanism is straightforward. Ten seconds of trading is a small sample. It says what just
happened. It does not say what kind of session this is. Two minutes says which regime the market
sits in. The store carried the first and not the second.

For scale, the whole curated 63-feature flow block is worth +0.060 at the 1-second horizon over
HAR. Two extra rungs add +0.0142 at 1 second on top of that block.

I ran three robustness settings. Two subsample densities and two opening filters. All agree to
within 0.001. The time-of-day control stayed null at every setting. That rules out the framework
simply rewarding extra columns.

I replicated the conclusion on 430 sessions of 1-second data. There the baseline ladder already
ran to 30 minutes. Against that baseline the shape reduction was worth +0.0007. Two datasets with
opposite baselines give one answer.

Time of day alone forecasts nothing at these horizons. It gives negative out-of-sample R2 at all
four. The forecasting results are therefore not a restatement of the intraday seasonal.

## Data quality

I audited the feature store before extending it. Two problems came out.

**Many columns look forward rather than backward.** 143 of the 311 columns in my local extract
carry information from after their own timestamp. Three family names suggest they look backward.
`mid_ret_1s` correlates 1.0000 with the actual forward return. The mean and standard deviation
match to three decimals. It is the same series under a different name.

Using one as a feature produces an 88.7% out-of-sample direction hit rate. That would survive a
walk-forward and a cross-validation. Our genuine direction result also sits near 88%. The two are
easy to confuse.

No feature list in our repo uses one. I checked all of them. The same families appear in the
maintained store, which has 524 columns. I did not recount them there. The count above applies to
my extract only.

**A handful of rows just after the open carry a book that is not a market.** The spread reaches
around 400 ticks against a normal 1 tick. Realized variance sums squared returns. One bad price
dominates the day. On about one session in eight those few rows account for 20 to 62% of the
measured volatility. Removing them lowers measured session volatility by up to 38%.

Receive latency on those rows is normal. This is a real book state and a bad price. It is a
price-definition problem rather than a cleaning problem. The midpoint of a one-sided book is not a
price. One-second sampling hides the problem entirely. It affects only message-by-message work.

This one sits in the maintained store. The store computes `realized_vol_*` from that mid. HAR uses
those columns.

I also found that my own extract was a stale partial build. Contaminated rows reached 10 of its 14
sessions. That explains why my early results were unstable. The maintained store has 41 sessions
and 524 columns. Repointing at it turned an unanswerable question into the result above.

## What I ruled out

Recording these is most of the value of a research log.

| idea | why it died |
|---|---|
| Trading direction | Predictable at about 88% and smaller than the bid-ask spread. Roughly zero net |
| Position sizing as alpha | Volatility targeting is risk control. It does not beat fixed sizing on Sharpe |
| Cross-asset VIX | Adds nothing to short-horizon ES volatility forecasting. Level, change and flow all null |
| ES flow leading the VIX | Tested twice. Null both times |
| Selling the VIX skew | Wins most months. One spike takes the capped loss. Net negative |
| The curvature butterfly | About 1.4 Sharpe gross. 31 turns a year. Net negative |
| Timing the curve by its slope | Does not beat holding it always on |
| Conditioning the ratio on the premium | An artefact of one lag choice. It reverses when the lag moves one day |
| The carry decay | An artefact of a sample starting in 2018 |
| The shape and noise blocks | Add nothing over two raw long-horizon rungs |
| The store's sub-10ms columns | Not measurable. The gain moves by its own size across subsample choices |

Four of these died during the final two weeks. Two of them looked significant first. A lag sweep
killed one. A subsample density check killed the other.

## Limitations

The order-book result covers 27 scored sessions across two months of one year. It uses ESM6 only.
It is robust to how I measured it and untested out of period.

R2 is not basis points. I translated the original forecaster into execution value. I have not done
that for the new feature.

The hedge-ratio work uses VXX against VXZ on daily closes. Those are exchange-traded proxies
rather than the futures book itself. The stability argument transfers because it is a property of
the arithmetic. The specific numbers do not.

The VIX curve results cover 2013 to 2026. That window holds five real volatility spikes. It is
enough to see the shape of the crash exposure. It is not enough to size the tail.

## What I would do next

**Test the new feature out of period.** Train on April and May. Score on June onward. This is the
one gap that matters. It needs sessions added to the store.

**Translate the feature into basis points.** Run it through the execution-timing framework. A
better volatility forecast should improve the 29% figure.

**Re-run the published intraday results with the opening rows filtered.** I expect the comparative
conclusions to hold, because every test puts two arms on identical rows. That is reasoning rather
than a measurement.

**Test a size filter on the book instead of a spread filter.** The underlying problem is an empty
book. Resting size at the best bid and offer targets the cause more directly.

**Reconcile the hedge-ratio level with the desk.** I compute 5.25 on a 252-day window. The desk
has 2.15. That is a factor of two in position size. It is most likely a difference in the window
or in the instrument proxy. The desk should settle it before either number sizes a position.

## Where the work lives

`github.com/CoreyZhang76/vix-term-structure`

Start at `docs/SUMMARY.md`. `docs/GLOSSARY.md` defines every term used. `scripts/README.md` maps
each script to the question it answers.
