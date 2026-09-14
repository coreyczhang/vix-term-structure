# Setting the hedge ratio

How much of the long leg to hold against a short front VIX position.

Sample: VXX against VXZ, January 2018 to August 2026, 2,136 daily observations.

## Derivation

Short 1 unit of the front, long k units of a later maturity. A VIX move of x gives

    -beta_front * x  +  k * beta_later * x

Zero for any x at **k = beta_front / beta_later**: the units of the less sensitive leg needed to
cancel one unit of the more sensitive one.

Against daily log changes in spot VIX, VXX measures 0.504 and VXZ 0.171, giving k = 2.9. VXZ holds
contracts four to seven months out, where a spike in spot barely moves the curve.

With the VIX move cancelled, the return comes from decay. The front sits on the steep part of the
curve and bleeds fast; the later leg sits on the flat part and bleeds slowly.

## Slope exposure

At k = 1 the profit and loss correlates 0.940 with the change in the front-to-second slope on
non-roll days. The slope is therefore the axis the trade sits on, which rules it out as a sizing
input. This is consistent with the slope failing as a timing signal earlier in the project and
failing as a ratio input below.

## Factors tested

| factor | rationale | correlation with the ratio | verdict |
|---|---|---|---|
| shock beta | direct derivation | this is the ratio | **works** |
| correlation between the legs | a looser hedge needs different sizing | -0.88 | mechanical |
| VIX level | residual short exposure to the level | -0.16 | weak |
| trailing VRP | a wide premium affords more hedge | +0.01 | fail |
| curve slope | a steep curve concentrates the shock | -0.07 | fail |
| front days to expiry | sensitivity should rise with age | +0.00 | fail |

## Shock beta

| sizing of the long leg | Sharpe | worst day | max drawdown | crash beta |
|---|---|---|---|---|
| k = 1 | +0.57 | -16.8% | -48% | +0.67 |
| k = 2.15 | +0.64 | -10.6% | -25% | -0.10 |
| k = 3.7 | +0.41 | -10.4% | -33% | -0.54 |
| rolling shock beta | +0.98 | -8.6% | -12.5% | -0.30 |

Crash exposure falls steadily as the long leg grows. The rolling estimate gives the best drawdown
and worst day. Sharpe does not separate: paired bootstrap against k = 1 returns p of 0.79, 0.79
and 0.80. Re-estimating buys risk control. It does not buy return.

### Two estimators

| estimator | median | 99th pct | max | drift per month |
|---|---|---|---|---|
| beta_front / beta_later | 2.54 | 7.48 | 31.9 | 0.25 |
| front regressed directly on later | 1.97 | 2.74 | 2.8 | 0.07 |

The quotient divides one noisy estimate by another and explodes when the denominator drifts toward
zero. Uncapped it reaches 32, thirty times the hedge on the book. The direct regression has no
small denominator and needs no cap.

The two correlate -0.42, so they measure different quantities. The quotient uses only the
VIX-driven part of each leg's move; the direct regression uses all co-movement.

## VRP as a tilt

VRP does not correlate with the shock-beta ratio (+0.01). Sorted
into buckets, the best fixed ratio does appear to depend on it: k = 1 with a thin premium, k = 4
with a wide one. That sort is in-sample and its bucket Sharpes are inflated by conditioning on a
variable correlated with returns.

Tested prospectively with a trailing percentile and everything lagged a one-day change in the lag
reverses the direction:

| lag on the VRP percentile | k rising with VRP | k falling with VRP | shock beta tilted by VRP |
|---|---|---|---|
| 1 day | +0.65 | +0.92 | +0.96 |
| 2 days | +0.91 | +0.62 | +1.08 |
| 3 days | +0.88 | +0.79 | +1.07 |
| 5 days | +0.78 | +0.77 | +0.99 |
| 10 days | +0.74 | +0.87 | +0.99 |

The rolling shock beta with no VRP input gives 0.98. At one day the inverse rule wins, at two days
the intuitive rule wins, at five they tie. The tilted version sits at the 0.98 baseline throughout.
No VRP effect exists here. The apparent one was a lag-selection artefact.

We come to two conclusions. A result turning on a one-day timing choice is noise and varying the
lag is a cheap diagnostic. In-sample bucket sorts mislead in the way in-sample sorts do and should not
raise confidence ahead of a prospective test.

## Transaction costs

Turnover comprises changes in the ratio plus the monthly roll of the whole book, 1 + k units. The
roll dominates. An earlier calculation counted ratio changes alone and understated costs.

| rule | turnover per year | gross | 5bp | 15bp | 50bp |
|---|---|---|---|---|---|
| k = 1 | 24.3 | +0.57 | +0.54 | +0.50 | +0.33 |
| k = 2.7 | 44.9 | +0.58 | +0.54 | +0.46 | +0.18 |
| shock beta, updated daily | 48.2 | +0.98 | +0.93 | +0.81 | +0.41 |
| shock beta, updated monthly | 46.5 | +1.02 | +0.97 | +0.86 | +0.48 |

A bigger hedge trades more in units, because the monthly roll is 1 + k rather than 2, and turnover
nearly doubles from k = 1 to k = 2.7. That reads as a penalty on larger hedges and is not one.
Cost is charged on notional and the book is also 1 + k, so cost per unit of capital is identical at
every ratio, at 1.84% a year at 15bp. What falls with k is the premium earned. At 50bp the Sharpe
ranking still reverses, k = 1 giving 0.33 against 0.18 for k = 2.7 despite being worse gross,
because a larger hedge cuts volatility as well as return.

At realistic ETP spreads, single-digit to low-teens basis points for VXX and VXZ, the shock-beta
version wins comfortably. At 50bp it does not and the optimal ratio falls as costs rise, and any
recommendation must state the cost assumption.

### The price of crash protection

The decision the cost work actually informs. Each ratio pairs an annual return with a crash beta,
both net of 15bp, on fixed ratios over the full sample.

| k | turnover units/yr | turnover per unit of book | gross annual | cost at 15bp | net annual | crash beta |
|---|---|---|---|---|---|---|
| 1.00 | 24.5 | 12.3 | +14.5% | 1.84% | +12.7% | +0.67 |
| 1.50 | 30.6 | 12.3 | +12.1% | 1.84% | +10.2% | +0.25 |
| 2.00 | 36.8 | 12.3 | +10.4% | 1.84% | +8.6% | -0.03 |
| 2.15 | 38.6 | 12.3 | +10.0% | 1.84% | +8.2% | -0.10 |
| 2.70 | 45.4 | 12.3 | +8.9% | 1.84% | +7.0% | -0.29 |
| 3.00 | 49.0 | 12.3 | +8.4% | 1.84% | +6.5% | -0.38 |
| 4.00 | 61.3 | 12.3 | +7.1% | 1.84% | +5.3% | -0.59 |
| 5.25 | 76.6 | 12.3 | +6.1% | 1.84% | +4.3% | -0.75 |

Measured against k = 1.0, the exchange is flat:

| to k | annual return given up | crash beta removed | rate |
|---|---|---|---|
| 1.50 | 2.5% | 0.42 | 5.9% |
| 2.00 | 4.1% | 0.70 | 5.9% |
| 2.70 | 5.7% | 0.96 | 5.9% |
| 4.00 | 7.4% | 1.25 | 5.9% |
| 5.25 | 8.4% | 1.42 | 5.9% |

**Crash protection costs 5.9 points of annual return per unit of crash beta, at every ratio
tested.** The rate does not improve with scale and does not deteriorate. There is no sweet spot,
no diminishing return and nothing to optimise, which means the ratio is not a solved quantity but
a purchase decision at a posted price.

Two consequences follow. A search for the optimal ratio on net return will always return the
smallest hedge, because the exchange is linear and return is the only axis it sees. And the 5.25
against 2.15 disagreement prices exactly: it is 3.9 points of annual return for 0.65 of crash
beta, the same 5.9% rate, so the two numbers are not right and wrong but different purchases.

The flat rate is a property of this sample and this pair of instruments. It is not a theorem.

## Borrow on the short leg

Shorting VXX requires borrowing it. The short leg is 1 unit of a 1 + k book, so drag per unit of
book is the borrow rate divided by 1 + k: a bigger hedge dilutes the borrow, opposing the
transaction-cost effect, which grows with k.

No borrow data is available, so the rate is modelled. Every column below already carries
15bp of turnover cost.

| arm | k | 0% | 0.5% | 1% | 2% | 5% | 1% base, 11% in stress |
|---|---|---|---|---|---|---|---|
| fixed 1.0 | 1.00 | +0.50 | +0.49 | +0.48 | +0.46 | +0.40 | +0.46 |
| fixed 2.0 | 2.00 | +0.55 | +0.54 | +0.53 | +0.51 | +0.44 | +0.52 |
| fixed 2.7 | 2.70 | +0.46 | +0.45 | +0.44 | +0.42 | +0.37 | +0.43 |
| shock beta, roll date | 2.71 | +0.88 | +0.87 | +0.85 | +0.83 | +0.76 | +0.84 |
| direct regression, daily | 1.94 | +1.20 | +1.18 | +1.17 | +1.14 | +1.05 | +1.14 |

Borrow is small at realistic levels. 2% a year costs the direct-regression book 0.06 of
Sharpe, 5% costs 0.15. Turnover at 15bp had already cost 0.16, taking it from 1.36 gross to 1.20.

The stress-conditional model costs the same as a flat rate of equal average. The last column
charges 1% normally and 11% when VIX sits above its trailing 90th percentile, and returns 1.14,
identical to a flat 2%. Borrow is a continuous bleed, so only its mean matters. A transaction cost
lands in a lump when the position trades; a borrow spike does not concentrate the same way.

### Breakeven borrow

The result that survives without assuming a rate. Solving for the flat annual rate at which each
pair swaps places, at 15bp of turnover cost:

| comparison | crosses at |
|---|---|
| direct regression vs shock beta | 64.3% a year |
| fixed k = 1.0 vs fixed k = 2.7 | 19.7% a year |

Neither level is reachable for a listed ETN outside a locate crisis. Borrow does not change any
ranking in this note.

An earlier version listed borrow as the most consequential open item, reasoning from direction:
it is the one friction arguing for a larger ratio while turnover argues for smaller. The direction
is right and the magnitude is not. At the relevant ratios the drag is roughly 0.5% of book a year,
about 0.02 of Sharpe.

What remains unpriced is a locate failure rather than a locate cost: the ETN being unborrowable, or
creations suspended and the price detaching from indicative value, as in March 2022. That is a
discrete event, not a rate.

## Recalculation frequency

| recalculated | updates/yr | turnover | drift from target | Sharpe | max drawdown |
|---|---|---|---|---|---|
| every day | 250 | 2.85 | 0.011 | +0.95 | -12.3% |
| weekly | 50 | 2.06 | 0.029 | +0.99 | -11.2% |
| monthly | 12 | 1.70 | 0.082 | +0.99 | -11.9% |
| on the roll date | 12 | 1.46 | 0.068 | +1.01 | -11.4% |
| band, drift > 0.25 | 5 | 1.69 | 0.097 | +0.91 | -12.4% |
| band, drift > 1.0 | 1 | 1.26 | 0.424 | +0.80 | -16.2% |

Turnover here counts ratio changes only, so rows are comparable.

The roll date wins on every column, and both legs already trade that day, so the size change needs
no separate trade. Daily updating carries nearly twice the roll-date turnover which indicates it
tracks estimation noise instead of a moving target.

The larger question is whether to recalculate at all. A fixed 2.5 gives 0.59 against roughly 1.0
for any updating rule.

Ratio and refresh interact through one channel, turnover, and
turnover is the only route by which costs enter. Searching them jointly over the same sample.

### No-trade bands

| shock-beta ratio, refreshed | turn/yr | gross | 15bp | 50bp | crash beta |
|---|---|---|---|---|---|
| on the roll date | 46.2 | +1.04 | +0.88 | +0.49 | -0.30 |
| monthly | 46.5 | +1.02 | +0.86 | +0.48 | -0.34 |
| band 10% | 47.1 | +0.96 | +0.80 | +0.41 | -0.32 |
| weekly | 47.6 | +0.99 | +0.82 | +0.43 | -0.31 |
| daily | 48.2 | +0.98 | +0.81 | +0.41 | -0.30 |
| band 25% | 48.6 | +0.85 | +0.70 | +0.34 | -0.42 |
| band 50% | 51.8 | +0.68 | +0.55 | +0.25 | -0.59 |

Turnover rises as the band widens. The decomposition:

| refresh | mean k held | ratio-change units/yr | roll units/yr | total | updates/yr |
|---|---|---|---|---|---|
| daily | 2.72 | 2.8 | 45.4 | 48.2 | 250 |
| weekly | 2.72 | 2.1 | 45.5 | 47.6 | 52 |
| monthly | 2.72 | 1.7 | 44.8 | 46.5 | 12 |
| roll date | 2.71 | 1.5 | 44.8 | 46.2 | 12 |
| band 10% | 2.73 | 1.5 | 45.6 | 47.1 | 4 |
| band 25% | 2.91 | 1.0 | 47.6 | 48.6 | 1 |
| band 50% | 3.15 | 1.0 | 50.8 | 51.8 | 1 |

The monthly roll of 1 + k units is 94% of turnover, 45 of 48 units a year. Ratio adjustment is the
remaining 6%.

The band cuts the term it targets: adjustment trading falls from 2.8 to 1.0 units a year, updates
from about 250 a year to 1. It also raises the ratio carried. The target is right-skewed, so a wide band
follows an upward spike and holds there, since returning requires drift back across the full band.
Mean held k rises from 2.72 to 3.15, the position grows, and roll turnover rises from 45.4 to 50.8
units a year.

The band saves 1.8 units a year and costs 5.4. It optimises the small term and worsens the
large one.

This also explains the flat refresh cadence. The roll date wins by 0.06 of Sharpe, on lower
turnover instead of better tracking.

### Estimator choice

| ratio | k | turn/yr | gross | 15bp | 50bp | crash beta |
|---|---|---|---|---|---|---|
| direct regression, daily | 1.94 | 37.1 | +1.36 | +1.20 | +0.81 | -0.20 |
| shock beta, roll date | 2.69 | 46.2 | +1.04 | +0.88 | +0.49 | -0.30 |

Direct regression trades 20% less and carries a higher point-estimate Sharpe. The Sharpe
difference does not separate: on the 1,876 common days, net of 15bp, it is +1.14 against +0.88, a
gap of +0.26 with a 95% paired block-bootstrap interval of [-0.19, +0.62] and p of 0.300. Direct
wins in 85% of draws, which is suggestive and is not significance.

The case for it therefore rests on properties that are not statistical estimates: the quotient has
an unbounded denominator and reached 31.9 against 2.8, drifts 0.25 a month against 0.07, and needs
an arbitrary cap that binds. The shock beta buys more crash protection, -0.30 against -0.20.

### The frontier

Maximising net Sharpe alone shrinks the hedge and gives up the protection the structure exists
for. The frontier is the set where nothing beats an entry on both net Sharpe and crash beta. At
15bp:

| ratio | refresh | k | net Sharpe | crash beta | turn/yr |
|---|---|---|---|---|---|
| shock beta | band 50% | 2.72 | +0.55 | -0.59 | 51.8 |
| shock beta | band 25% | 2.72 | +0.70 | -0.42 | 48.6 |
| shock beta | monthly | 2.71 | +0.86 | -0.34 | 46.5 |
| shock beta | roll date | 2.69 | +0.88 | -0.30 | 46.2 |
| direct regression | monthly | 1.94 | +1.14 | -0.25 | 36.2 |
| direct regression | band 10% | 1.94 | +1.17 | -0.21 | 36.1 |
| direct regression | daily | 1.94 | +1.20 | -0.20 | 37.1 |

Roughly 0.4 of crash beta costs 0.65 of Sharpe. Frontier membership is identical at 5, 15 and
50bp, so the cost assumption moves the level and leaves the design unchanged. Among fixed ratios
ranked on Sharpe alone the optimum does move with cost, k = 2.0 at 5bp and k = 1.0 at 50bp, which
is the transaction-cost result above. That ranking does not survive as a design conclusion once
crash beta is on the second axis.

### Crash exposure against k

Crash beta falls monotonically with k. The interpolated zero crossing is k = 1.94.

| k | crash beta | 95% interval |
|---|---|---|
| 1.00 | +0.67 | [+0.13, +1.34] |
| 1.50 | +0.25 | [-0.15, +0.73] |
| 2.00 | -0.03 | [-0.39, +0.50] |
| 2.70 | -0.29 | [-0.55, +0.10] |
| 3.00 | -0.38 | [-0.62, +0.17] |
| 4.00 | -0.59 | [-0.87, -0.09] |

Block-bootstrapped intervals contain zero for every k from 1.50 to 3.00. Only k = 1.0 and k = 4.0
are distinguishable from crash-neutral. The crossing point is unusable as a reference: the
crash-neutral ratio lies somewhere between 1.5 and 3.0.

### VRP as a cost budget

VRP enters as the budget frictions are paid from. Costs expressed as a share of the gross premium:

| ratio | refresh | gross annual | 5bp | 15bp | 50bp |
|---|---|---|---|---|---|
| fixed 1.0 | n/a | +14.5% | 4% | 13% | 42% |
| fixed 2.7 | n/a | +8.9% | 7% | 21% | 69% |
| fixed 4.0 | n/a | +7.1% | 9% | 26% | 85% |
| shock beta | roll date | +11.9% | 5% | 16% | 52% |
| direct regression | daily | +16.0% | 4% | 12% | 39% |

At 50bp a fixed k = 4 gives up 85% of the premium; the direct-regression book gives up 39%.

Trailing VRP over this sample averages +3.56 vol points, positive on 84% of days. This is VIX
minus trailing 21-day realized vol.

## Robustness

- **Estimation window.** 63, 126, 252 and 504 days give the same mean ratio and the same risk
  outcome.
- **Sampling frequency.** Weekly gives 3.01 against 2.94 daily; fortnightly and monthly stay in
  range. Betas run about 7% higher weekly, consistent with the ETPs closing at 4:00pm and VIX
  calculating to 4:15pm.
- **Shock definition.** Measuring against the front future instead of spot VIX raises both betas
  by about a third (VXX 0.656, VXZ 0.242) and leaves the ratio at 2.71. The definition must be
  matched before comparing against an externally computed ratio.
- **Instrument.** VXX, not UVXY. UVXY holds the same curve exposure with 1.5x daily-rebalanced
  leverage, so shorting it earns rebalancing decay on top of the term-structure premium, which
  confounds a measurement of the curve.

## Assumptions

**Priced but not modelled**

1. **Borrow on the short leg.** Priced above and shown not to change any ranking below a rate of
   19.7% a year. The headline figures exclude it; adding 2% costs 0.06 of Sharpe. Unpriced: a
   locate failure, which is a discrete event rather than a rate.
2. **Market impact.** Every trade fills at the closing price in any size.
3. **Financing and margin.** Short futures and short ETN positions both consume margin, uncosted.
4. **Taxes.** Ignored.

**Data and timing**

5. **Daily closes only.** VIX calculates to 4:15pm and the ETPs close at 4:00pm, a 15-minute
   mismatch on every correlation and beta. Measured effect on the betas is about 7%.
6. **Execution at the close or settlement**, which is not knowable in advance. The futures version
   was re-run at the next open with almost no change; that check has not been repeated here.
7. **Adjusted closes taken as correct.** These ETPs reverse-split frequently. Returns beyond plus
   or minus 90% in a day are dropped as split artefacts, which is crude.

**Structure**

8. **Fractional positions.** The ratio applies continuously. Futures trade in whole contracts, so
   a small book cannot express 2.73 and the lumpiness would matter.
9. **The ETN wrapper is ignored.** VXX is unsecured issuer debt, carrying credit risk, and can
   trade away from indicative value when creations are suspended, as in March 2022.
10. **No position limits, capital constraint or risk overlay.**

**Sample**

11. **Starts January 2018**, when the current VXX was listed. The original ETN matured, making
    this a survivorship boundary.
12. **Eight years, five volatility spikes.** Enough to see the shape of the exposure, not enough
    to size the tail.

## Open questions

1. **Which estimator is correct**, the quotient of two VIX betas or the direct regression. They
   correlate -0.42. Partly answered: the joint search puts both on the frontier, direct regression
   at better net Sharpe and the shock beta at lower crash beta, so the choice is which of the two
   is being bought.
2. **Whether a locate failure changes the picture.** Borrow as a *rate* is answered: breakevens
   sit at 19.7% and 64.3% a year, far above any plausible level. Borrow as an *event*, the ETN
   becoming unborrowable or creations suspending as in March 2022, is not modelled and is a
   different kind of risk.
3. **What cost level to assume.** Largely settled: frontier membership is identical at 5, 15 and
   50bp. It still matters for ranking fixed ratios on Sharpe alone.
4. **Whether the regime tilt should be floored.** Scaling symmetrically hedges less when VIX is
   high, which moved crash beta from -0.30 to +0.50 and doubled the drawdown.
