# Internship report

Futures order-flow feature research Summer 2026

## Summary

This project asks one question at two time scales. How much will the S&P 500 move, and what is
that worth. Over seconds the answer comes from the ES order book. Over months it comes from the
VIX futures curve.

Three results hold up. Short-horizon volatility is forecastable on ES. That forecast has a
deployable use in execution timing. A VIX calendar spread earns the volatility risk premium while
shedding most of the crash risk of directly shorting the front.

One new feature came out of the order-book work. The volatility ladder in the feature store stops
at 10 seconds. Extending it to 2 minutes improves the forecast measurably and would need nothing
more than an additional column.

An audit of the shared feature store also turned up two data problems. One of them affects anyone
who computes realized volatility from it.

## Motivation

Volatility is how far a price wanders regardless of direction. Two parts of the business depend on
knowing it in advance.

The first is execution. A large order takes time to fill, and while it fills the price moves for
reasons that have nothing to do with the order. Filling during a quiet stretch reduces that
exposure and requires no view on direction.

The second is pricing. Protection against large moves sells at a price that embeds a forecast.
Whoever forecasts better than the price captures the difference.

The first need lives at the scale of seconds and the second at the scale of months. Both come down
to the same measurement.

## Builds

| component | function |
|---|---|
| `src/ofv/` | the intraday forecaster. Forward volatility target, feature families, model arms, scoring |
| `src/ofv/vol_curve.py` | the intraday volatility ladder and its shape reduction |
| `src/vts/` | the VIX curve engine. Free data pulls, point-in-time curve, roll-aware backtester, statistics |
| `scripts/` | 60 scripts. One question each. Mapped in `scripts/README.md` |
| `web/` | four interactive tools, published to GitHub Pages |

The VIX half runs on free Cboe and Yahoo data.

## Intraday volatility forecasting

The forecaster predicts how much ES will move over the next 1, 5, 10 and 30 seconds using inputs
drawn from the order book.

The benchmark is HAR, which predicts future movement from recent movement. That works because
volatility clusters so that a jumpy minute tends to follow a jumpy one. Any new idea has to beat
HAR or it is only a slower way of looking at the recent past.

The test arm adds order-flow features on top of HAR. Because the model type stays fixed on both
sides, any gain comes from the features rather than the model.

Given one calm window and one busy window, the forecast ranks them the right way round 83 to 90%
of the time. A coin flip manages 50%.

Order flow also carries real information about how far the price will move. At a one-second
horizon it explains 2.5 percentage points more of that movement than the benchmark alone. Gains in
this report are all quoted that way, as a share of movement explained, and 2.5 points is more than
it sounds. Almost everything about the next second is unpredictable, so the explainable share
stays small whatever method produces it.

Splitting the flow features by family shows where the information sits. Queue dynamics stands out,
describing how the best bid and offer get built up, how long they sit there and how they get
consumed. A thick queue that has rested for a while is a calm market, while one that keeps getting
rebuilt and eaten is a market about to move. HAR sees only the price that resulted. A curated
block of 63 features beats a first block of 15 at both horizons.

One family actively hurts. The MSP features are slow-moving levels rather than changes. The model
is a tree, so it learns rules of the form "when this level sat between two bounds, volatility was
high." The level then moves somewhere the tree has never seen and the rule misfires. Adding all 81
features at once does worse than a curated block.

## Execution timing

The forecast has one clear commercial use. Trade in the windows the model calls calm.

Doing that cuts the volatility traded through by about 29%, with a range across sessions of 23 to
34%. In basis points that comes to roughly 0.8 bps of timing risk per window.

The result holds only for small parent orders, under about 0.5% of daily volume. Above that,
concentrating the order into fewer windows moves the price against the trader and eats the gain. A
fill simulator running on the real ten-level book confirms that.

This is risk reduction rather than alpha. The trade happens either way and what the forecast
improves is the timing.

## The VIX term structure

VIX futures price in more movement than actually arrives, by an average of about 6.2 volatility
points on 91% of days. This is the same effect that makes insurance profitable to sell, since
buyers pay above fair value for protection.

Selling volatility therefore pays on average. The problem is the crash. Directly shorting the
front contract takes the full equity crash, and on 5 February 2018 the front contract rose 113% in
one day. An unlevered short lost more than its notional. A strategy with a good average and a
fatal tail is not a strategy.

The alternative trades the shape of the curve. Short the front contract and hold the next contract
against it. Both legs jump together in a spike, so most of the crash cancels. Between spikes they
behave differently. The front contract sits near expiry and has to fall toward the current VIX
level, which makes it decay fast. The later leg sits further out and barely moves. The spread
keeps that difference.

The comparison below runs on free Cboe settlement data covering 2013 to 2026. The last column is
the one that matters, being how much the position loses on the 5% of days the S&P falls hardest.

| trade | return per unit of risk | worst day | beta to S&P | loss on the worst S&P days |
|---|---|---|---|---|
| naked short front | +0.50 +/- 0.57 | -113% | +3.82 | +3.68 |
| calendar spread | +0.51 +/- 0.58 | -15% | +0.56 | +0.48 |

The spread does not earn more per unit of risk, since a paired bootstrap on the difference gives
+0.01 at p of 0.94. What it buys instead is 13% of the crash exposure at the same return, and that
is the durable result. It is a safer way to hold short volatility, not a free Sharpe.

The VIX options surface covers what the spread leaves open. Selling the upside call skew looks
attractive and nets negative once a spike arrives, so the useful side is buying it. Long VIX calls
are a tail hedge with a known maximum cost, which is the crash floor the calendar spread lacks.

## The hedge ratio

The spread needs a sizing rule. How much of the long leg goes against one unit of the short leg.

The shock betas give it directly. Each leg has a measured sensitivity to VIX moves, and dividing
one by the other gives the ratio that cancels the shock. On VXX against VXZ that comes to about
2.9.

Ratio and update frequency have to be searched together because they interact through a single
channel. That channel is turnover, the only route by which costs enter.

Three findings came out, and the first two are cost results rather than forecasting results.

**The monthly roll dominates turnover.** Rolling the whole position into the next contract
accounts for 94% of all trading, leaving 6% for rebalancing the ratio.

**A no-trade band makes turnover worse.** A band is the standard tool for trading less. Here it
cuts the 6% and inflates the 94%, because a wide band leaves a larger ratio on the book and the
roll scales with position size. It saves 1.8 units a year and costs 5.4.

**The estimator matters more than the cadence.** Dividing one beta by another is unstable by
construction, since the denominator drifts toward zero and the ratio explodes. It reached 31.9
uncapped against 2.8 for a direct regression of one leg on the other. Return is not measurably
different between them at p of 0.30, so the case rests on stability rather than return.

Borrow on the short leg costs 0.06 of Sharpe at 2% a year, and no ranking flips below 19.7% a
year. An earlier version of this note called borrow the largest open question. That was reasoning
from direction without checking magnitude.

## Order book feature research

The brief for this phase asked for a feature rather than a strategy, so the work went back to the
order book.

The premise was that the lab's volatility features are all levels. HAR hands the model a ladder of
trailing volatility windows as levels. Nothing describes the shape of that ladder. A steep ladder
means the long windows hold proportionally more movement than the short ones, so the market was
busier a while ago than it is now. A flat ladder means the opposite, with something happening
right now. Those two imply opposite execution decisions at the same level of volatility.

That premise produced two candidates. The first reduces the ladder to level, slope and curvature.
The second splits observed movement into real price change and bid-ask flicker using the in-house
MSP fair value.

Both looked strong against the baseline. The shape block gained +0.025 and the noise block +0.032.

Both then collapsed when the benchmark changed to two raw long-horizon volatility columns from the
same ladder. The shape block gained nothing at a t of -0.50 and the noise block nothing at a t of
+0.14. Each had been an indirect route to the same information, which is trailing volatility
measured beyond 10 seconds.

This is the method lesson of the project. Beating a weak benchmark proves nothing, so a new idea
has to be tested against the simplest thing that could explain the same result.

The direct route wins. In the table below the middle column is the gain divided by its own
measurement error, where anything above 2 is conventionally called real. The last column is the
plainer test, being how many of the 27 sessions the block helped on.

| block | gain over the adopted 67-feature block | signal to noise | sessions it worked on |
|---|---|---|---|
| 2-minute and 10-minute rungs | +0.0370 | 10.84 | 27 of 27 |
| 2-minute rung alone | +0.0334 | 10.78 | 27 of 27 |
| shape reduction | +0.0249 | 8.59 | 26 of 27 |
| time of day, the control | -0.0011 | -0.16 | 20 of 27 |

The 2-minute rung supplies 90% of the gain, so in practice this is one column.

The mechanism is straightforward. Ten seconds of trading is a small sample that says what just
happened rather than what kind of session this is. Two minutes says which regime the market sits
in, and the store carried the first without the second.

For scale, the whole curated 63-feature flow block is worth +0.060 at the 1-second horizon over
HAR. Two extra rungs add +0.0142 at 1 second on top of that block.

Three robustness settings agree to within 0.001, covering two subsample densities and two opening
filters. The time-of-day control stayed null at every setting, which rules out the framework
simply rewarding extra columns.

A second dataset of 430 sessions of 1-second data replicates the conclusion from the opposite
direction, since its baseline ladder already ran to 30 minutes. Against that baseline the shape
reduction was worth +0.0007. Two datasets with opposite baselines give one answer.

Time of day alone forecasts nothing at these horizons, giving negative out-of-sample R2 at all
four. The forecasting results are therefore not a restatement of the intraday seasonal.

### Where the ladder stops

Two minutes was the better of two rungs on a log grid chosen by convention, which is not the same
as showing it is the right answer. Six further extensions of the same ladder put that to the test.
Each is scored over HAR plus flow plus the two rungs rather than over the bare baseline.

| block | what it adds | gain | signal to noise | sessions it worked on |
|---|---|---|---|---|
| extra rungs at 30s, 60s, 300s, 1800s | finer and longer spacing | +0.0036 | 1.82 | 24 of 27 |
| event intensity | how busy rather than how volatile | +0.0018 | 0.68 | 23 of 27 |
| realized quarticity | how precisely the volatility itself is measured | +0.0012 | 1.00 | 21 of 27 |
| jump and continuous split | large one-off moves separated from ordinary movement | +0.0004 | 0.91 | 17 of 27 |
| downside and upside split | falls separated from rises | -0.0002 | -0.53 | 14 of 27 |
| Gaussian noise, the control | nothing | -0.0000 | -0.04 | 4 of 27 |

None of the six clears the bar once it is raised for having tested six things at once, and the
best of them is an order of magnitude below the +0.0370 the two rungs deliver.

The first row is the important one. Adding finer and longer rungs on top of 2 and 10 minutes buys
almost nothing, so the pair spans the horizon information. The recommendation is a stopping point
rather than a lower bound. **Add one column at two minutes, then stop.**

Three of the failed blocks had a genuine prior behind them. Extreme moves dominate realized
variance on this data and decay faster than ordinary movement. Falls and rises of equal size
predict differently in most published work. A volatility reading taken off few observations
carries more measurement error, and telling a model how noisy its own input is normally helps.
None of the three survives contact with the 2-minute column.

### What the column is worth, and what it takes to run

Two questions stayed open until the end. Neither changes the finding. Both change how usable it
is.

The first is whether the gain is an artefact of the model. Every result above comes from a
gradient-boosted tree, and a tree splits on levels, so a long trailing window is exactly the kind
of input a tree can exploit in ways a simpler model cannot. Putting the same two rungs into a
plain linear model settles it. The linear forecast of 30-second movement improves from 0.3463 to
0.6625 on the share-of-movement scale, a gain of +0.3162 on all 27 sessions. The tree gains
+0.0907 on the same sessions. The linear gain is the larger one, because a tree can partly
rebuild a long window out of short ones and a linear model cannot. The column matters more the
simpler the model, not less.

The second is what a deployed forecaster actually needs. These 69 columns are this project's own
selection, being four volatility windows and a curated block of 63 order-flow columns drawn from
the store, plus the two new rungs. They are not the desk's production inputs, which this work has
never seen. A tree over 69 columns cannot run in the path where these decisions get made, so
ranking them by importance on training data alone and refitting on the top few gives the answer.

| model | columns | share of the 69-column forecast |
|---|---|---|
| tree on all | 69 | 100% |
| tree on the top 16 | 16 | 100% |
| tree on the top 8 | 8 | 99% |
| tree on HAR plus the two rungs | 6 | 98% |
| linear on all | 69 | 89% |
| linear on HAR plus the two rungs | 6 | 83% |

Sixteen columns match 69 and the difference does not separate from zero. Six columns reach 98%.
The two new rungs rank second and third of the 69 by importance, behind only the store's longest
existing window, which confirms the ladder result by a route independent of every test above.

Finally, the column priced in execution terms rather than in explained movement. Scheduling into
the calmest third of the session cuts the volatility traded through by 36.6% using the existing
features. Adding the two rungs takes that to 37.8%. The marginal contribution is a further 1.75%
cut, with a range of 1.33 to 2.17%, on 19 of 19 folds. Timing risk scales with volatility traded
through, so that is 1.75% off the timing-risk part of the cost of executing. Set against the
roughly 0.8 basis points a window the whole scheduling decision is worth, the single column is
worth on the order of 0.04 basis points a window.

That is a small number attached to a column that costs nothing to carry.

## Data quality

An audit of the feature store, run before extending it, turned up two problems.

**Many columns look forward rather than backward.** In the local extract 143 of the 311 columns
carry information from after their own timestamp. Three family names suggest they look backward.
`mid_ret_1s` correlates 1.0000 with the actual forward return and matches its mean and standard
deviation to three decimals, making it the same series under a different name.

Using one as a feature produces an 88.7% out-of-sample direction hit rate, which would survive a
walk-forward and a cross-validation. The genuine direction result also sits near 88%, so the fake
and the real are indistinguishable from the headline number alone.

No feature list in this repo uses one, and the check covered every list. The same families appear
in the maintained store of 524 columns. That store was not recounted, so the figure above applies
to the local extract only.

**A handful of rows just after the open carry a book that is not a market.** The spread reaches
around 400 ticks against a normal 1 tick, and because realized variance sums squared returns one
bad price dominates the day. On about one session in eight those few rows account for 20 to 62% of
the measured volatility, and removing them lowers measured session volatility by up to 38%.

Receive latency on those rows is normal, so this is a real book state carrying a bad price. That
makes it a price-definition problem rather than a cleaning problem. The store takes the midpoint
between the best bid and the best offer and calls it the price, and when one side is empty that
midpoint means nothing. One-second sampling hides the problem entirely, so it affects only
message-by-message work.

This one sits in the maintained store, which computes `realized_vol_*` from that mid. HAR uses
those columns.

The local extract turned out to be a stale partial build with contaminated rows reaching 10 of its
14 sessions, which explains why the early results were unstable. The maintained store has 41
sessions and 524 columns, and repointing at it turned an unanswerable question into the result
above.

## Negative results

Recording these is most of the value of a research log, because each one stops the next person
from spending a week on it.

| idea | why it died |
|---|---|
| Trading direction | Predictable at about 88% but smaller than the bid-ask spread, so roughly zero net |
| Position sizing as alpha | Volatility targeting is risk control and does not beat fixed sizing on Sharpe |
| Cross-asset VIX | Adds nothing to short-horizon ES volatility forecasting. Level, change and flow all null |
| ES flow leading the VIX | Tested twice, null both times |
| Selling the VIX skew | Wins most months until one spike takes the capped loss. Net negative |
| The curvature butterfly | About 1.4 Sharpe gross, but 31 turns a year makes it net negative |
| Timing the curve by its slope | Does not beat holding it always on |
| Conditioning the ratio on the premium | An artefact of one lag choice, since it reverses when the lag moves a day |
| The carry decay | An artefact of a sample starting in 2018 |
| The shape and noise blocks | Add nothing over two raw long-horizon rungs |
| Six further ladder extensions | All null over those rungs. Detailed above |
| The store's sub-10ms columns | Not measurable, since the gain moves by its own size across subsample choices |

Four patterns generalise from these. An edge smaller than the bid-ask spread is not an edge.
Anything that looks strong before costs has to be quoted after them. A result that turns on a one-
day lag choice is noise, and varying the lag is a cheap way to find out. The same goes for a
result that turns on where the sample starts.

Four of these died during the final two weeks, and two of them looked significant first.

## Limitations

The order-book result covers 27 scored sessions across two months of one year and uses ESM6 only.
It survives every variation in how it was measured, but no test has yet covered a period outside
the one that produced it, and that gap is the one that matters.

R2 is not basis points. The original forecaster has an execution translation and the new feature
does not, so what the column is worth in money remains unknown.

The hedge-ratio work uses VXX and VXZ daily closes as exchange-traded proxies for the futures book
itself. The stability argument transfers because it is a property of the arithmetic, but the
specific numbers do not.

The VIX curve results cover 2013 to 2026, a window holding five real volatility spikes. That is
enough to see the shape of the crash exposure and not enough to size the tail. Extending it is not
possible on free data, because the Cboe settlement archive itself begins in 2013. A spike worse
than any of those five is simply not in the sample, and nothing here says what happens then.

## Open work

Two items from the earlier version are now closed and appear above. The 2-minute column has an
execution value of a further 1.75% cut in volatility traded through, and the forecast has a
deployable form at 16 columns rather than 69.

Four remain, and three of them are blocked on something outside this work.

**Test the new feature out of period.** Still the gap that matters. The maintained store holds
April and May only, so there is nothing later to score on. This unblocks the moment June sessions
are added.

**Reconcile the hedge-ratio level with the desk.** The disagreement narrows to one number. Both
sides measure the short leg the same way, at a sensitivity of about 1.0 against a move in the
front contract. The difference is the long leg, where this work measures 0.19 and the desk's 2.15
implies about 0.47. That points at the two sides holding different maturities rather than at any
difference in method. The desk can settle it by quoting its current long-leg sensitivity.

**Size the tail hedge.** The report recommends long VIX calls as the crash floor the spread lacks
and never prices the combination. That needs a keyed options pull.

**Test a size filter on the book instead of a spread filter.** The store carries resting size at
the best bid and offer, so this is runnable. It was not reached.

One further item is now known to be impossible rather than merely undone. Extending the VIX
sample past 2013 would address the thinnest part of the evidence, and the Cboe settlement archive
itself begins in 2013. Contracts expiring in 2006, 2008, 2010, 2011 and 2012 all return nothing.
A longer sample needs a paid vendor.

## Appendix. Terms used above

Every term is glossed where it first appears. This table is for reference.

| term | definition |
|---|---|
| ES | the E-mini S&P 500 futures contract, the most heavily traded equity index future |
| order book | the list of resting buy and sell orders at every price, updating thousands of times a second |
| feature | one input column handed to a forecasting model |
| realized volatility | how much the price actually moved over a window |
| out of sample | scored on data the model never saw while fitting. Every number in this report is out of sample |
| R2 | the share of variation a model explains. Zero means no better than guessing the average |
| AUC | how well a model sorts two cases apart. 0.5 is a coin flip, 1.0 is perfect |
| HAR | the standard volatility benchmark, which predicts future movement from recent movement measured over several window lengths |
| t statistic | how many standard errors a result sits from zero. Above 2 is the usual bar |
| walk-forward | fit on past sessions, score the next one, then roll forward |
| Holm correction | raises the bar when several ideas are tested at once, because one of many will look good by chance |
| VIX | a published index of how much the market expects the S&P to move over the next month |
| variance risk premium | the gap between the movement people pay to be protected from and the movement that arrives |
| Sharpe ratio | return divided by risk. Higher is better |
| crash beta | how much a position loses on the days the S&P falls hardest |
| basis point | one hundredth of one percent |
| block bootstrap | a resampling test that keeps day-to-day clustering intact |
| contango | later-dated futures cost more than nearer ones |

## Repository

`github.com/CoreyZhang76/vix-term-structure`

Start at `docs/SUMMARY.md`. `docs/GLOSSARY.md` defines every term used, and `scripts/README.md`
maps each script to the question it answers.