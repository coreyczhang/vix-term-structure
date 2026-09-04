# Working note: setting the hedge ratio

How much of the long leg to hold against a short front VIX position, what determines it, and what
does not. Negative results are included.

Sample is VXX against VXZ, 2018 to 2026, 2,136 daily observations. The futures version of the same
question is in `docs/TERM_STRUCTURE.md`. Everything reproduces with
`uv run python scripts/shock_hedge.py`.

## The ratio

Short 1 unit of the front, long k units of a later maturity. When VIX moves by x, the front moves
by beta_front times x and the later leg by beta_later times x, so the profit and loss from that
move is

    -beta_front * x  +  k * beta_later * x

Setting that to zero for any x gives **k = beta_front / beta_later**. The ratio is just how many
units of the less sensitive leg are needed to cancel one unit of the more sensitive one.

Measured against daily log changes in spot VIX: VXX comes out at 0.504 and VXZ at 0.171, so
k is about 2.9. VXZ is less sensitive because it holds contracts four to seven months out, and a
spike in spot VIX barely moves the far end of the curve.

If the ratio cancels the VIX move, the return has to come from somewhere else, and it does: both
legs decay, at different speeds. The front sits on the steep part of the curve and bleeds fast, the
later leg sits on the flat part and bleeds slowly. Short the fast one, own the slow one, keep the
difference.

## The position

This explains several of the negative results below. Short front against long later month is a
position in the **slope**. At k = 1 the profit and loss correlates 0.940 with the
change in the front-to-second slope on non-roll days.

So the slope is the axis the trade sits on, not an input for sizing it. That is consistent with the
slope having failed as a timing signal earlier in the project, and with it failing as a ratio input
below.

## Factors tested

| factor | rationale for trying it | correlation with the ratio | verdict |
|---|---|---|---|
| shock beta | direct derivation, see above | this is the ratio | **works** |
| correlation between the legs | a looser hedge needs different sizing | -0.88 | mechanical |
| VIX level | the spread keeps residual short exposure to the level | -0.16 | weak |
| trailing VRP | a wide premium pays more, so more hedge is affordable | +0.01 | **fails** |
| curve slope | a steep curve means the shock hits the front harder | -0.07 | **fails** |
| front days to expiry | the front should get more sensitive as it ages | +0.00 | **fails** |

## Shock beta

| sizing of the long leg | Sharpe | worst day | max drawdown | crash beta |
|---|---|---|---|---|
| k = 1 | +0.57 | -16.8% | -48% | +0.67 |
| k = 2.15 | +0.64 | -10.6% | -25% | -0.10 |
| k = 3.7 | +0.41 | -10.4% | -33% | -0.54 |
| rolling shock beta | +0.98 | -8.6% | -12.5% | -0.30 |

Crash exposure falls steadily as the long leg grows, and the rolling estimate gives the best
drawdown and worst day. Sharpe does not separate: against k = 1 the paired bootstrap gives p of
0.79, 0.79 and 0.80. **The case for re-estimating is risk control, not return.**

Two ways to estimate the same number:

| estimator | median | 99th pct | max | drift per month |
|---|---|---|---|---|
| beta_front / beta_later | 2.54 | 7.48 | 31.9 | 0.25 |
| front regressed directly on later | 1.97 | 2.74 | 2.8 | 0.07 |

The quotient divides one noisy estimate by another, so it explodes whenever the denominator drifts
toward zero. Uncapped it reaches 32, which would put thirty times the hedge on the book. The direct
regression has no small denominator and needs no cap. It is steadier but gives a smaller hedge, and
the two estimates correlate -0.42, so they are not the same quantity: the quotient uses only the
VIX-driven part of each leg's move, the direct regression uses all of their co-movement. Open
question which is right.

## VRP as a tilt

VRP does not correlate with the shock-beta ratio (+0.01), so it is not a substitute for it. But
sorted into buckets the best fixed ratio does appear to depend on it: with a thin premium k = 1 is
best, with a wide premium k = 4 is best. That sort is in-sample and the bucket Sharpes are inflated
by conditioning on a variable that correlates with returns, so it was only ever a hint.

Tested prospectively, with a trailing percentile of VRP and everything lagged, the first run showed
the intuitive direction winning: k rising with VRP gave 0.91 against 0.62 for the inverse, and
tilting the shock beta by VRP gave 1.08 against 0.98 for the shock beta alone. That looked like a
real effect.

It is not. Re-running with a different lag on the percentile reverses it:

| lag on the VRP percentile | k rising with VRP | k falling with VRP | shock beta tilted by VRP |
|---|---|---|---|
| 1 day | +0.65 | +0.92 | +0.96 |
| 2 days | +0.91 | +0.62 | +1.08 |
| 3 days | +0.88 | +0.79 | +1.07 |
| 5 days | +0.78 | +0.77 | +0.99 |
| 10 days | +0.74 | +0.87 | +0.99 |

For reference the rolling shock beta with no VRP input at all gives 0.98.

A one-day change in the lag flips which direction is better. At one day the inverse rule wins, at
two days the intuitive rule wins, at five they are tied. The tilted version sits around 1.0 across
every lag, which is the baseline. **There is no VRP effect here; the apparent one was a
lag-selection artefact.**

Two conclusions. A result depending on a one-day timing choice is noise, and the diagnostic is
cheap: vary the lag and check whether the sign survives. And the in-sample bucket sort was
misleading in the way in-sample sorts are, so it should not have raised confidence ahead of the
prospective test.

## Transaction costs

Turnover comprises changes in the ratio plus the monthly roll of the whole book, 1 + k units. The
roll dominates. An earlier calculation counted ratio changes alone and understated costs.

Counting both the ratio changes and rolling 1 + k units every month:

| rule | turnover per year | gross | 5bp | 15bp | 50bp |
|---|---|---|---|---|---|
| k = 1 | 24.3 | +0.57 | +0.54 | +0.50 | +0.33 |
| k = 2.7 | 44.9 | +0.58 | +0.54 | +0.46 | +0.18 |
| shock beta, updated daily | 48.2 | +0.98 | +0.93 | +0.81 | +0.41 |
| shock beta, updated monthly | 46.5 | +1.02 | +0.97 | +0.86 | +0.48 |

**A bigger hedge costs more to carry**, because you roll 1 + k units every month rather than 2.
Turnover nearly doubles going from k = 1 to k = 2.7. At 50bp that reverses the ranking: k = 1 gives
0.33 and k = 2.7 gives 0.18, even though k = 2.7 is better gross.

So the cost level changes the answer. At realistic ETP spreads, which are single-digit to low-teens
basis points for VXX and VXZ, the shock-beta version still wins comfortably. At 50bp it does not.
**The optimal ratio falls as costs rise**, and any recommendation should state the cost assumption.

## Borrow cost on the short leg

Not charged anywhere above, so every figure in this note is flattered. Shorting VXX costs roughly
1 to 2% a year to borrow.

The short leg is 1 unit out of 1 + k, so the drag per unit of book is the borrow rate divided by
1 + k. **A bigger hedge dilutes the borrow**, which pushes in the opposite direction to
transaction costs.

| ratio | short leg as % of book | gross | 1%/yr | 2%/yr | 5%/yr |
|---|---|---|---|---|---|
| k = 1 | 50% | +0.57 | +0.55 | +0.53 | +0.47 |
| k = 2.7 | 27% | +0.56 | +0.54 | +0.52 | +0.47 |
| rolling shock beta | 28% | +0.95 | +0.92 | +0.90 | +0.82 |

Charging both frictions together, 15bp on turnover and 2% a year of borrow:

| ratio | gross | 15bp only | 2% borrow only | both |
|---|---|---|---|---|
| k = 1 | +0.57 | +0.49 | +0.53 | +0.46 |
| k = 2.7 | +0.56 | +0.44 | +0.52 | +0.41 |
| rolling shock beta | +0.95 | +0.78 | +0.90 | **+0.73** |

So the shock-beta version survives both frictions at realistic levels, 0.73 against 0.95 gross.
Turnover is the bigger of the two costs, and it is the one that argues for a smaller ratio while
borrow argues for a larger one.

## Assumptions

**Priced but not modelled**

1. **Borrow on the short leg.** Quantified in the section above but not applied to the headline
   figures. VXX borrow has been 1 to 2% a year historically and can spike when the ETN is hard to
   borrow, which is exactly when you would most want to be short.
2. **Market impact.** Every trade is assumed to fill at the closing price in any size. No impact,
   no partial fills.
3. **Financing and margin.** Short futures and short ETN positions both consume margin, which is
   not costed.
4. **Taxes.** Ignored.

**Data and timing**

5. **Daily closes only.** VIX is calculated to 4:15pm and the ETPs close at 4:00pm, so every
   correlation and beta carries a 15-minute mismatch. Measured effect on the betas is about 7%,
   from the weekly sampling check.
6. **Trades are assumed to execute at the close or settlement**, which is not knowable until it
   happens. The futures version of this trade was separately re-run at the next open with almost no
   change, but that check has not been repeated for the ETP version.
7. **Adjusted closes are taken as correct.** These ETPs reverse-split frequently, so the adjustment
   is doing real work. Returns beyond plus or minus 90% in a day are dropped as split artefacts,
   which is crude.

**Structure**

8. **Fractional positions.** The ratio is applied continuously. In futures you hold whole
   contracts, so a small book cannot express 2.73 and the lumpiness would matter.
9. **The ETN wrapper is ignored.** VXX is unsecured debt of the issuer. It carries credit risk and
   can trade away from its indicative value when creations are suspended, as happened in March 2022.
10. **No position limits, no capital constraint, no risk overlay.** The book is assumed to be able
    to hold whatever the rule says.

**Sample**

11. **The sample starts in January 2018** because that is when the current VXX was listed. The
    original ETN matured, so this is a survivorship boundary rather than a clean start date.
12. **Eight years and five volatility spikes.** Enough to see the shape of the exposure, not enough
    to size the tail.

Borrow and next-open execution are the two to address first. Borrow is real money and the section
above shows it is manageable but not negligible. Next-open execution is a cheap check already run
on the futures leg and not on this one.

## When to recalculate

| recalculated | updates/yr | turnover | drift from target | Sharpe | max drawdown |
|---|---|---|---|---|---|
| every day | 250 | 2.85 | 0.011 | +0.95 | -12.3% |
| weekly | 50 | 2.06 | 0.029 | +0.99 | -11.2% |
| monthly | 12 | 1.70 | 0.082 | +0.99 | -11.9% |
| **on the roll date** | 12 | **1.46** | 0.068 | **+1.01** | -11.4% |
| band, drift > 0.25 | 5 | 1.69 | 0.097 | +0.91 | -12.4% |
| band, drift > 1.0 | 1 | 1.26 | 0.424 | +0.80 | -16.2% |

Turnover here counts only the ratio changes, so it is comparable across rows.

Recalculating on the roll date wins on every column at once, and it has the operational argument
too: both legs are already being traded that day, so the change in size needs no separate trade.

Daily updating is the worst of the frequent options at nearly twice the turnover of the roll date,
which suggests it is tracking estimation noise rather than a moving target. Drift bands tie the
update to whether it matters rather than to the calendar, which sounds better, but they only reduce
updates by letting the hedge go stale and get worse as the band widens.

The choice that actually matters is whether to recalculate at all. A fixed 2.5 gives 0.59 against
roughly 1.0 for any updating rule.

## Joint choice of ratio and refresh

`scripts/ratio_roll_optimum.py`. The sections above answer these one at a time: what ratio, and
separately how often to refresh it. That is the wrong shape for the question. The two choices
interact through exactly one channel, turnover, and turnover is the only way costs enter. So this
searches them jointly, over VXX/VXZ from January 2018 to August 2026.

### No-trade bands

A no-trade band is the standard answer to turnover, and here it makes things worse.

| shock-beta ratio, refreshed | turn/yr | gross | 15bp | 50bp | crash beta |
|---|---|---|---|---|---|
| on the roll date | 46.2 | +1.04 | +0.88 | +0.49 | -0.30 |
| monthly | 46.5 | +1.02 | +0.86 | +0.48 | -0.34 |
| band 10% | 47.1 | +0.96 | +0.80 | +0.41 | -0.32 |
| weekly | 47.6 | +0.99 | +0.82 | +0.43 | -0.31 |
| daily | 48.2 | +0.98 | +0.81 | +0.41 | -0.30 |
| band 25% | 48.6 | +0.85 | +0.70 | +0.34 | -0.42 |
| band 50% | 51.8 | +0.68 | +0.55 | +0.25 | -0.59 |

Turnover **rises** as the band widens. Decomposing it into its two parts shows why.

| refresh | mean k held | ratio-change units/yr | roll units/yr | total | updates/yr |
|---|---|---|---|---|---|
| daily | 2.72 | 2.8 | 45.4 | 48.2 | 1872 |
| weekly | 2.72 | 2.1 | 45.5 | 47.6 | 389 |
| monthly | 2.72 | 1.7 | 44.8 | 46.5 | 90 |
| band 10% | 2.73 | 1.5 | 45.6 | 47.1 | 27 |
| band 25% | 2.91 | 1.0 | 47.6 | 48.6 | 7 |
| band 50% | 3.15 | 1.0 | 50.8 | 51.8 | 4 |

The monthly roll of 1 + k units is 94% of turnover (45 of 48 units a year). Ratio adjustment is
the remaining 6%.

The band works on the term it targets: adjustment trading falls from 2.8 to 1.0 units a year and
updates from 1,872 to 4. It also changes the ratio actually carried. The target is right-skewed,
so a wide band follows an upward spike and then holds there, since returning requires drift back
across the full band. Mean held k rises from 2.72 to 3.15, the position is larger, and roll
turnover rises from 45.4 to 50.8 units a year.

The band saves 1.8 units a year and costs 5.4. Banding optimises the small term and worsens the
large one.

That also explains why the refresh cadence barely matters. Roll date still wins, confirming the
section above, but by 0.06 of Sharpe, and because it trades marginally less rather than because
it tracks better.

### Estimator choice

| ratio | k | turn/yr | gross | 15bp | 50bp | crash beta |
|---|---|---|---|---|---|---|
| direct regression, daily | 1.94 | 37.1 | **+1.36** | **+1.20** | **+0.81** | -0.20 |
| shock beta, roll date | 2.69 | 46.2 | +1.04 | +0.88 | +0.49 | -0.30 |

Direct regression wins on Sharpe and on turnover; the shock beta buys more crash protection. So
the open question of which estimator is right narrows to which of the two you are buying, rather
than one being simply better.

### The frontier

Maximising net Sharpe on its own shrinks the hedge, which gives up the protection the structure
exists for. So the useful output is the frontier: nothing on it beats another entry on both net
Sharpe and crash beta. At 15bp:

| ratio | refresh | k | net Sharpe | crash beta | turn/yr |
|---|---|---|---|---|---|
| shock beta | band 50% | 2.72 | +0.55 | -0.59 | 51.8 |
| shock beta | band 25% | 2.72 | +0.70 | -0.42 | 48.6 |
| shock beta | monthly | 2.71 | +0.86 | -0.34 | 46.5 |
| shock beta | roll date | 2.69 | +0.88 | -0.30 | 46.2 |
| direct regression | monthly | 1.94 | +1.14 | -0.25 | 36.2 |
| direct regression | band 10% | 1.94 | +1.17 | -0.21 | 36.1 |
| direct regression | daily | 1.94 | +1.20 | -0.20 | 37.1 |

Roughly 0.4 of crash beta costs about 0.65 of Sharpe. **Frontier membership is identical at 5, 15
and 50bp**, so the cost assumption moves the level but not which configurations are efficient.
Among fixed ratios ranked on Sharpe alone the optimum does move with cost (k = 2.0 best at 5bp, k = 1.0 at 50bp), which is the earlier result in the transaction
cost section. It does not survive as a design conclusion once crash beta is on the second axis.

Crash exposure falls monotonically with k. Fixed-ratio crash betas run +0.67, +0.25, -0.03, -0.29
and -0.59 at k = 1.0, 1.5, 2.0, 2.7 and 4.0, and the interpolated zero crossing is k = 1.94.

That crossing is not usable as a reference point. Block-bootstrapped 95% intervals contain zero
for every k from 1.50 to 3.00:

| k | crash beta | 95% interval |
|---|---|---|
| 1.00 | +0.67 | [+0.13, +1.34] |
| 1.50 | +0.25 | [-0.19, +0.80] |
| 2.00 | -0.03 | [-0.39, +0.53] |
| 2.70 | -0.29 | [-0.54, +0.14] |
| 3.00 | -0.38 | [-0.63, +0.03] |
| 4.00 | -0.59 | [-0.82, -0.20] |

Only k = 1.0 and k = 4.0 are distinguishable from crash-neutral. The crash-neutral ratio lies
somewhere between roughly 1.5 and 3.0, which is the same limitation as the crash-beta intervals in
`TERM_STRUCTURE.md`: the statistic is estimated on a small number of crash days.

### VRP as a cost budget

Not as a signal. The section above showed that tilting the ratio by trailing VRP is a
lag-selection artefact, and that stands. VRP enters here as the budget the frictions are paid
from, which makes a cost assumption concrete in a way basis points do not.

| ratio | refresh | gross annual | 5bp | 15bp | 50bp |
|---|---|---|---|---|---|
| fixed 1.0 | n/a | +14.5% | 4% | 13% | 42% |
| fixed 2.7 | n/a | +8.9% | 7% | 21% | 69% |
| fixed 4.0 | n/a | +7.1% | 9% | 26% | **85%** |
| shock beta | roll date | +11.9% | 5% | 16% | 52% |
| direct regression | daily | +16.0% | 4% | 12% | **39%** |

Read as the share of the gross premium that frictions consume. At 50bp a fixed k = 4 gives up 85%
of the premium; the direct-regression book gives up 39%. The trailing VRP over this sample
averages +3.56 vol points and is positive on 84% of days, which is the premium those percentages
are shares of. Note that this is VIX minus trailing 21-day realized vol, not the +6.2 point
futures-based figure quoted in `TERM_STRUCTURE.md`; they are different constructions and should
not be compared directly.

### Scope of the joint search

VXX and VXZ daily adjusted closes, 2018 to 2026, so it inherits every assumption in the list
above, including no borrow charge. The two estimators still correlate negatively, so the estimator
question is narrowed rather than closed. And the frontier is computed on realised crash beta over
one sample containing five volatility spikes, which is enough to see the shape of the exposure
and not enough to size the tail.

## Robustness

- **Estimation window.** 63, 126, 252 and 504 days all give the same mean ratio and the same risk
  outcome. The choice does not matter.
- **Sampling frequency.** Weekly gives a ratio of 3.01 against 2.94 daily; fortnightly and monthly
  stay in the same range. Betas are about 7% higher weekly, consistent with the ETPs closing at
  4:00pm while VIX is calculated to 4:15pm.
- **Shock definition.** Measuring against the front future rather than spot VIX raises both betas
  by roughly a third (VXX 0.656, VXZ 0.242) and leaves the ratio close to unchanged at 2.71. The
  definition must be matched before comparing a ratio against an externally computed one.
- **Instrument.** VXX is used rather than UVXY. UVXY holds the same part of the curve with 1.5x
  leverage rebalanced daily, so shorting it earns rebalancing decay on top of the term-structure
  premium, which is useful in a funded book but confounds a measurement of the curve.

## Open questions

1. Which estimator is correct, the quotient of two VIX betas or the direct regression of one leg on
   the other. They correlate -0.42. **Narrowed, not closed:** the joint search puts both on the
   frontier, direct regression at a better net Sharpe and the shock beta at a lower crash beta, so
   the choice is which of the two you are buying rather than which is right.
2. Whether the short leg's borrow cost changes the ranking of ratios. Shorting VXX is not free
   and no borrow charge is applied anywhere above, which flatters every result. Still open, and
   now the most consequential of these, since borrow argues for a larger ratio while turnover
   argues for a smaller one.
3. What cost level to assume. **Largely settled:** frontier membership is identical at 5, 15 and
   50bp, so the assumption moves the level of net Sharpe but not which configurations are
   efficient. It still matters for ranking fixed ratios on Sharpe alone.
4. Whether the regime tilt should be floored. Scaling symmetrically means hedging less when VIX is
   high, which moved crash beta from -0.30 to +0.50 and doubled the drawdown.

## Reproduction

```
uv run python scripts/pull_free_data.py        # once, about 5MB, cached
uv run python scripts/shock_hedge.py           # the ratio, the factors, the frictions
uv run python scripts/shock_hedge.py --short UVXY
uv run python scripts/ratio_roll_optimum.py    # ratio and refresh chosen together, net of costs
```
