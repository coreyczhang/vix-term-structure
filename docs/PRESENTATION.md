# Internship presentation

Corey Zhang. Summer 2026.

Three lines of work. Order-book feature research, data quality in the shared store, and the VIX
term structure with its hedge ratio. Each section states what I did, how I did it, why I chose
that route, and what the firm gets from it. Section 5 revisits the first of those, because
changing how the test was set up changed the answer.

---

# 1. Order-book feature research

## What I did

The desk keeps a shared store of order-book measurements feeding a short-horizon forecasting
model. Among them is a set of trailing realized-volatility windows called the HAR ladder. It has
four rungs and the longest covers 10 seconds.

I proposed adding a fifth rung at 2 minutes.

## How I did it

The baseline is the ladder plus the 63-feature order-flow block I curated in August, so 67
features. Same model on both arms. 41 sessions from the maintained store, rolling 14-session
train, 27 scored, 50,000 rows a session.

Four construction choices carry the result.

**Baseline includes flow.** A feature that beats the ladder alone but loses to the ladder plus
flow is already covered by something in production.

**Windows bounded by event index rather than timestamp.** 18.8% of timestamps are tied. A
clock-bounded window sweeps in events sharing the same nanosecond that sit later in the stream,
which is future information. The implementation agrees with a brute-force sum to 3e-16.

**Ladder built before subsampling.** Volatility over a thinned sample of a 2-minute window
understates it by an amount that depends on sampling density, which would break the density check.

**Target rebuilt from the raw price path.** Much of the store looks forward and three families are
named as though they look backward.

## Why I chose the ladder

The flow side was already ablated and curated. The volatility side had four columns, none longer
than 10 seconds, against forecast horizons out to 30. The model was asked about a stretch of time
longer than anything it could see.

## Results

+0.0334 over the 67-feature block, on **27 of 27 scored sessions**.

| block | joint gain | t | sessions |
|---|---|---|---|
| 2-minute rung alone | +0.0334 | 10.78 | 27/27 |
| 2-minute and 10-minute | +0.0370 | 10.84 | 27/27 |
| time of day, the control | -0.0011 | -0.16 | 20/27 |

Seven checks support it. A control of four columns earns nothing. Two subsample densities by two
opening filters agree within 0.001. A second dataset of 430 sessions reaches the same conclusion
from the opposite baseline. A permutation ranking over all 69 columns places the two new rungs
second and third.

**It survives a linear model, and gains more there.** Ridge on the ladder goes from 0.3463 to
0.6625 at the 30-second horizon, against +0.0907 for the tree. A tree can partly rebuild a long
window from short ones. A linear model has no such route and needs the column more. That matters
for anything running inside a latency budget.

**The search is finished.** Six further extensions of the same ladder return a best of +0.0036 and
none survives correction. Jump and continuous split, downside and upside split, realized
quarticity, event intensity, and windows at 30s, 60s, 300s and 1800s.

## The qualification, which belongs next to the result

I reran the ladder in the format the kb2 feature runs use. Signed forward mid change, event
horizons, least squares, scored over the raw packet grid.

**On that target the ladder returns zero.** A trailing volatility measure treats an up move and a
down move alike, so it carries size rather than direction. For scale,
`bid_depth_concession_bps_3` reaches R2 0.027 at h=1 in the existing ESM6 run.

On an absolute-move target the whole ladder reaches 0.017 to 0.034, and the 2-minute rung adds
+0.0000 below h=50 rising to +0.0017 at h=200.

The reason the two disagree is the grid. **97% of raw packet rows carry an unchanged mid**, so a
one-event forward move is almost always zero. My earlier result used deduplicated book data,
regular hours only, wall-clock horizons, a volatility target and a tree. Every one of those
differs.

Both numbers are real. The column belongs to a volatility forecast on a clock-time grid. It has
little to offer a directional signal on the packet grid.

## What the firm gets

One column, already specified and tested, for anything forecasting volatility over seconds. It
costs nothing to store and nothing to compute.

A closed search. Six alternatives are ruled out, so nobody needs to repeat them.

A clear statement of where it does **and does not** apply, so it never gets pointed at a
directional problem.

---

# 2. Data quality in the shared store

## What I did

Audited the store before extending it. Two problems came out. Both affect everyone reading from
it.

## How I found them

The first came from correlating every candidate column against the target at the matched horizon
before fitting anything. The second came from a sampling-density check where the answer moved by
its own size depending on how I sampled, which sent me to the data rather than the model.

## Why it mattered to check

I had an early result that kept moving between runs. That usually means the data rather than the
method.

## Results

**Many columns carry information from after their own timestamp.** 143 of 311 in my extract, and
three families are named as though they look backward. `mid_ret_1s` correlates 1.0000 with the
forward return.

Using one gives an **88.7% out-of-sample direction hit rate** that survives a walk-forward and a
cross-validation. Our genuine direction result also sits near 88%. Nobody reviewing a result can
separate the two from the number.

**The midpoint just after the open is sometimes not a price.** When one side of the book is empty
the midpoint means nothing, and it still enters `realized_vol_*`. On about one session in eight a
handful of rows carry 20 to 62% of the day's measured volatility. Removing them lowers measured
session volatility by up to 38%.

Receive latency on those rows is normal, so this is a price-definition problem rather than a
cleaning one. One-second sampling never sees it, so only message-by-message work is affected.

## What the firm gets

Protection against a false positive that would pass review. An 88.7% result that looks identical
to a real one is how capital gets allocated to nothing. A naming convention or an exclusion list
closes it in an afternoon.

Correct volatility levels for anything that sizes positions, ranks sessions, labels regimes or
sets risk limits off this store. A session measured 38% too volatile sizes down by roughly a
quarter on the days it happens.

A dependency worth knowing. **The 2-minute column should ship alongside the price fix.** A bad
print sits in the 10-second column for 10 seconds of rows and in the 2-minute column for 120. The
first 120 seconds are 1.28% of session rows against 0.1% for the first 10, so the new column
spreads that contamination over twelve times as many rows.

---

# 3. Forecast value and deployability

## What I did

Translated the forecast into execution terms, and asked what a deployed version actually needs.

## How I did it

The rule is to schedule trading into the third of the session the forecast calls calm. 20
sessions, 19 folds, 10-second horizon. Separately, I ranked all 69 columns by permutation
importance on training data alone and refit on the top few.

## Why

R2 is not money, and a 200-iteration tree over 69 columns runs nowhere near a hot path.

## Results

| scheduler | volatility traded through | against uniform |
|---|---|---|
| uniform | 2.769e-04 | |
| ladder | 1.767e-04 | -35.5% |
| ladder plus flow | 1.742e-04 | -36.6% |
| ladder plus flow plus 2 columns | 1.711e-04 | -37.8% |

The two columns add a further 1.75%, range 1.33 to 2.17%, on 19 of 19 folds. Timing risk scales
with volatility traded through, so the whole scheduling decision is worth roughly 0.8 basis points
a window and one column is worth a few hundredths of that.

**Sixteen columns match all 69.** The gap is -0.0008 at p of 0.0859, the only arm that fails to
separate from the full set. Eight columns hold 99% and six hold 98%.

## What the firm gets

A 36.6% cut in the volatility traded through, for small parent orders under about 0.5% of daily
volume. Above that, concentrating into fewer windows moves the price and eats the gain.

A forecaster that fits in a latency budget. Sixteen of the store's columns rather than 67, with no
measurable loss. That is a statement about my block rather than any production model, and it is
the reason the thing is deployable at all.

A correction worth making. The published 29% execution figure came from a contaminated extract. On
the maintained store the same construction gives 36.6%.

---

# 4. VIX term structure and the hedge ratio

## What I did

Built the curve trade, then priced the decision that sizes it.

## How I did it

Short the front VIX contract and hold the next against it. Rebuilt on free Cboe settlement data
covering 2013 to 2026, so it reproduces from a clean clone with no vendor key.

For the sizing rule, each leg has a measured sensitivity to VIX moves and dividing one by the
other cancels the shock. 252-day rolling window, 2018 to 2026.

## Why the spread rather than an outright short

VIX futures price in about 6.2 volatility points more movement than arrives, on 91% of days, so
selling volatility pays on average. The problem is the crash. On 5 February 2018 the front
contract rose 113% in one day and an unlevered short lost more than its notional.

## Results on the trade

| trade | return per unit of risk | worst day | loss on the S&P's worst days |
|---|---|---|---|
| naked short front | +0.50 | -113% | 3.68x |
| calendar spread | +0.51 | -15% | 0.48x |

**The spread earns the same.** A paired bootstrap gives +0.01 at p of 0.94. What it buys is 13% of
the crash exposure at the same return. It is a safer way to hold a position the desk was holding
anyway.

## Results on the sizing decision

**Crash protection has a flat price.** Every ratio trades annual return for crash exposure at 5.9
points of return per unit of crash beta.

| move to | give up per year | protection bought | price |
|---|---|---|---|
| k = 1.50 | 2.5% | 0.42 | 5.9% |
| k = 2.70 | 5.7% | 0.96 | 5.9% |
| k = 5.25 | 8.4% | 1.42 | 5.9% |

No ratio is better value than any other, so there is nothing to optimise. Any optimiser run on net
return lands on the smallest hedge, because protection costs the same everywhere and return is the
only axis it sees. **The ratio is a purchase at a posted price rather than a quantity to solve
for.**

**The monthly roll is 94% of all turnover.** Rebalancing the ratio is the other 6%, and both legs
already trade on the roll date, so the size change is free.

**A no-trade band makes turnover worse.** It cuts the 6% and inflates the 94%, because a wide band
follows an upward drift and leaves a larger position to roll. It saves 1.8 units a year and costs
5.4.

**Borrow is immaterial.** Two percent a year costs 0.06 of Sharpe and nothing reranks below 19.7%
a year.

**Cost per unit of capital is identical at every ratio**, at 1.84% a year at 15bp. Larger hedges
earn less because the hedge dilutes the premium rather than because they trade more.

## What the firm gets

A price for crash protection, so the sizing decision moves from research to risk appetite. The
question becomes how much crash exposure the book wants at 5.9% a year per unit.

A settled rebalancing cadence. The roll date, free, and better than daily on every measure.

Two cost economies ruled out before anyone spends time on them. Bands backfire, and refining the
transaction-cost assumption changes no decision because frontier membership is identical at 5, 15
and 50 basis points.

A reconciliation route for the ratio disagreement. Both sides measure the short leg at about 1.0
against front-contract moves. The gap is entirely the long leg, where this work measures 0.191
against an implied 0.47. Two independent products agree with the lower figure and volume rules out
illiquidity, so the back end has become about a third less responsive during 2026. Any ratio set
on older data leaves the book less hedged than its number implies.

---

# 5. Three changes to how the ladder is tested

The section above tests one new column against one target with one model. Three things about that
setup were worth changing, and changing them moved the answer.

## What I did

**Changed the target.** Instead of predicting realized volatility over the next window, predict
its range: the highest midpoint minus the lowest.

**Changed the question.** Instead of predicting the number, predict whether the window lands in
the top tail or the bottom tail.

**Opened the model.** Instead of reporting which columns mattered, report where in the tree each
column is used.

## How I did it

250 ES sessions, 185 scored, regular hours, one-second data. Walk-forward, so a session is never
scored by a model that trained on it. Same model class on both arms, so a difference comes from
the columns rather than from tuning.

The arms are the ladder as the store stops today against the same ladder plus the 2-minute and
10-minute rungs.

Two construction choices carry the tail result. The cut is one standard deviation above and below
the mean, taken in logs, because both targets are bounded below and skewed, so one sigma below the
mean on the raw scale is a negative number and labels nothing. And the cut is computed on the
training sessions and carried forward unchanged, so no window is labelled using its own
distribution. That is what makes it a forecast rather than a description.

## Why I did it

**Range, because it is what a desk is exposed to.** Realized volatility adds up every wiggle
inside a window. Range asks only how far apart the extremes finished. A price that runs ten ticks
up and ten ticks back scores high on one and near zero on the other. An order working in the
market is filled somewhere between the extremes, and a bracket is set against them, so range is
the quantity that decides what an execution actually costs.

**Tails, because that is where the decision is.** Nobody changes what they do because the next
two minutes will be averagely busy. They change it when it will be unusually busy or unusually
quiet. A regression spends most of its capacity fitting the dense middle, which is the part
nobody acts on.

**Tree structure, because importance rankings do not say how a column is used.** A ranking says a
column matters. It does not distinguish a column that sets the regime at the top of the tree from
one that makes small corrections at the bottom. Those are different arguments for keeping it.

## Results

Range, out-of-sample R2 over the three-rung ladder:

| horizon | ladder | ladder + rungs | gain | sessions up |
|---|---|---|---|---|
| 60s | 0.3603 | 0.4974 | +0.1371 | 184/185 |
| 300s | 0.3333 | 0.4863 | **+0.1529** | 183/185 |

Tails, area under the ROC curve, where 0.50 is a coin flip:

| target | tail | ladder | ladder + rungs | gain |
|---|---|---|---|---|
| range | spike | 0.766 | 0.814 | +0.048 |
| range | calm | 0.706 | 0.789 | +0.083 |
| realized vol | spike | 0.814 | 0.842 | +0.028 |
| realized vol | calm | 0.771 | 0.891 | **+0.121** |

**Spikes are already well predicted without the long rungs. The calm tail is not.** The long
rungs add four times as much on the quiet side as on the busy side, and that holds on both
targets, so it is a property of which tail is asked about rather than of how the target is
defined. Knowing the next two minutes will be quiet is the call that decides whether to work an
order now or wait.

Tree structure, spike classifier on range at 120 seconds:

| depth | what the tree asks about |
|---|---|
| 0 | **rv_120s 72%**, rv_10s 13% |
| 1 | **rv_600s 52%**, rv_120s 23% |
| 2 | rv_600s 46%, rv_120s 26% |
| 6 | rv_600s 32%, rv_120s 24%, rv_1s 19% |

**The levels organise themselves by feature.** The 2-minute rung takes nearly three quarters of
the splits at the root. The 10-minute rung takes the next two levels. The short rungs barely
appear until depth three.

So the long rungs are not adding a little extra signal alongside the short ones. They set the
regime, and the short rungs refine inside a regime already chosen.

## The qualification, which belongs next to the result

The same run reports a gain of +0.51 on realized volatility, and I am not quoting that number.
Seconds with no quote are forward filled and contribute a zero return, so forward realized
volatility partly measures how many seconds carried a quote at all, and a 10-minute trailing
window predicts that almost mechanically. Range does not have the problem, because repeating a
price moves neither extreme.

That is an argument for the change rather than against it. The target I was asked to switch to is
the one that cannot be gamed by the gaps in the data.

Two things this does not cover. The classifier has never been shown a calendar, so scheduled
events such as an FOMC announcement are untested, and that was the case that motivated the
question. And the calm-tail result is the larger gain with the obvious use, measured so far only
on ES at one-second resolution.

## What the firm gets

A better reason to carry the two columns than the original test gave. A regime split at the root
of the tree is the part that cannot be recovered from the fast columns, which is a structural
argument rather than a marginal one.

A target that resists the data's own gaps, and one that maps onto what an execution costs.

And the more useful half of the problem identified. The ladder is already good at spotting
trouble. What it is weak at, and what the long rungs fix, is recognising quiet.

---

# 6. What I ruled out

Recording these is most of the value of a research log. Each one stops the next person spending a
week on it.

| idea | why it died |
|---|---|
| Trading direction | Predictable at about 88% but smaller than the bid-ask spread |
| Position sizing as alpha | Volatility targeting is risk control and matches fixed sizing on Sharpe |
| Cross-asset VIX for ES volatility | Level, change and flow all null |
| ES flow leading the VIX | Tested twice, null both times |
| Selling the VIX skew | Wins most months until one spike takes the capped loss |
| The curvature butterfly | 1.4 Sharpe gross, 31 turns a year, net negative |
| Timing the curve by its slope | Matches holding it always on |
| Conditioning the ratio on the premium | Reverses when the lag moves one day |
| The carry decay | An artefact of a sample starting in 2018 |
| Curve shape and MSP noise split | Add nothing over two plain long-window columns |
| Six further ladder extensions | Best is +0.0036, none survives correction |
| The store's sub-10ms columns | The gain moves by its own size across subsample choices |

---

# 7. Practices worth keeping

**Test against the simplest thing that could explain the result.** Two ideas of mine beat the
baseline at +0.0249 and +0.0321 and both went to zero against two plain columns from the same
ladder. Clearing a weak bar establishes nothing.

**Always include a control that should do nothing.** A column of random numbers came out positive
on 4 of 27 sessions rather than 13. A useless column costs a little, so the reference point for no
effect sits below half. Without that reference a 60% hit rate reads as evidence.

**Vary the lag.** A hedge-ratio result reversed when the lag moved one day. That check costs ten
minutes.

**Vary the sample start.** An apparent decay in carry was an artefact of beginning in 2018.

**State the convention with the number.** The same feature is worth +0.0334 under one setup and
+0.0017 under another. Quoting either alone misleads.

---

# 8. Limits

The order-book result covers 27 scored sessions across two months of one year on a single
contract, and it has been tested only inside the period that produced it. The store holds April
and May, so this unblocks when June lands. That is the gap that matters.

My t-statistics run high. Sessions scored back to back share 12 of their 14 training sessions, so
the gains are correlated and the test treats them as independent.

I have grouped and tested 85 of the store's 524 columns. A closed search means closed within the
volatility ladder rather than across the store.

The VIX curve work covers 2013 to 2026 and five real volatility spikes. Extending it needs a paid
vendor, because the free Cboe archive itself begins in 2013.

The hedge-ratio work uses exchange-traded proxies on daily closes. The arithmetic transfers and
the specific numbers do not.
