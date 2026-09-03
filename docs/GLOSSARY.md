# Glossary

Plain-language definitions for the terms used across this repo. Written for someone who has not
worked with order books or volatility products before. Nothing here is precise enough for a
textbook; it is meant to let you read the rest of the repo without stopping.

## The order book

**Order book.** The list of every resting buy and sell order for a contract, at each price. Buyers
sit below, sellers above, and the gap between the best of each is where trading happens.

**BBO, best bid and offer.** The highest price anyone is currently willing to buy at, and the
lowest anyone is willing to sell at. Also called the top of book.

**Spread.** The gap between those two prices. In ES it is usually one tick (0.25 points). A wide
spread means nobody is quoting seriously, and the prices either side of a wide spread are not
meaningful, which is a recurring theme in `FEATURE_STORE.md`.

**Tick.** The smallest price increment a contract can move. For ES it is 0.25 index points.

**Mid.** The midpoint of the best bid and best offer. The usual stand-in for "the price" when
nothing has just traded. It is only a sensible price when both sides are properly quoted.

**Microprice.** A mid weighted by how much size sits on each side, so it leans toward whichever
side is thinner. Usually a slightly better estimate of the next trade price than the plain mid.

**MSP.** An in-house fair-value price that sits inside the spread. Think of it as a denoised mid:
it moves less on the flicker between bid and offer and more on genuine repricing.

**MBO, market by order.** A data feed carrying every individual order message: adds, cancels,
modifies and trades. The most detailed view available, and the reason a session can have nine
million rows. **MBP-10** is the coarser cousin, showing ten price levels rather than every order.

**Packet frequency.** Working at the natural speed of the message feed rather than resampling to
fixed intervals like one second. Every event is a row.

**OFI, order flow imbalance.** A running measure of whether orders are arriving more on the buy
side or the sell side, built from changes at the top of book.

**VPIN.** Volume-synchronised probability of informed trading. A measure of how one-sided recent
trading volume has been, used as a proxy for how much of the flow is informed rather than noise.
It is measured over a fixed amount of volume rather than a fixed amount of time, which matters:
see the note in `fast_band_es.py` about its window not really being what its name says.

**Queue.** The set of orders waiting at a given price, in time priority. How that queue is built,
aged and consumed carries volatility information, and it was the strongest feature family in
`FINDINGS.md` section 7.

## Volatility

**Realized volatility, RV.** How much the price actually moved over some past window, measured by
adding up squared returns and taking the square root. Distinct from implied volatility, which is
what the options market expects.

**Realized variance, or quadratic variation.** The same thing before the square root. Because it is
a **sum of squares**, one enormous return can dominate an entire session, which is exactly the
failure documented in `FEATURE_STORE.md`.

**Trailing versus forward.** A trailing window looks backward from now and is a legitimate feature.
A forward window looks ahead and is the thing being predicted. Mixing them up is the leakage
problem in `FEATURE_STORE.md`, where 143 of 311 columns are forward-looking and three are named
to look trailing.

**HAR, heterogeneous autoregressive model.** The standard volatility benchmark. The idea is simply
that volatility over the next period is well predicted by recent volatility measured over several
different window lengths at once, for example 10 milliseconds, 100 milliseconds, 1 second and 10
seconds. It is a ladder of trailing realized-vol windows and it is hard to beat, which is why it
is the baseline everywhere here.

**Microstructure noise, or bid-ask bounce.** Prices flicker between the bid and the offer without
any real information changing. Measured over very short windows this flicker inflates realized
volatility, so short-horizon volatility looks larger than it truly is.

**Signature plot.** A chart of measured volatility against the sampling interval used to measure
it. If volatility falls as you sample less often, the difference is noise rather than signal.

**Bipower variation.** A jump-robust alternative to realized variance: instead of squaring each
return, multiply adjacent absolute returns together, so a single large move cannot dominate. It
requires most returns to be non-zero, which is why it fails at packet frequency here (94% of
one-event mid returns are exactly zero).

**Volatility term structure.** Volatility measured at several horizons at once, viewed as a curve.
Used in two places in this repo: across months on the VIX futures curve, and across seconds on the
order book.

## The VIX and its futures

**VIX.** An index measuring what the options market expects S&P 500 volatility to be over the next
30 days. It is not tradable directly.

**VX futures.** Futures on the VIX, which are tradable. Each contract settles to the VIX on its
expiry date, so at any moment there is a strip of contracts expiring in successive months.

**Term structure.** The shape of that strip of futures prices across expiries.

**Contango.** The normal state, where later-expiring contracts cost more than nearer ones. The
curve slopes upward.

**Backwardation.** The inverted state, where nearer contracts cost more. It usually means the
market is stressed right now.

**Roll, and roll yield.** Futures expire, so a continuous position has to be closed and reopened in
a later contract. In contango you sell the cheap near contract and buy the expensive far one, which
loses money on the roll; being short that position earns it. That earned amount is the carry the
calendar spread harvests.

**Constant maturity.** A synthetic price for a fixed horizon, say exactly 30 days, built by
interpolating between the two real contracts that straddle it. Needed because real contracts have
a maturity that shortens every day. This repo interpolates in **variance** space rather than
volatility space, because variance times time is additive and volatility is not.

**Calendar spread.** Holding two expiries against each other, here short the front contract and
long the next one. The shared exposure to the overall level of volatility largely cancels, leaving
the carry.

**Front and next.** The nearest-expiring contract and the one after it.

**VRP, variance risk premium.** The gap between what the market charges for volatility and what
volatility turns out to be. It is usually positive, which is why selling volatility usually pays,
and it is the premium the calendar spread collects.

**ETP and ETN.** Exchange-traded products that package a VIX futures position so it can be traded
like a share. **VXX** tracks the short end, **VXZ** and **VIXM** the middle, and **UVXY** is a
leveraged version. An ETN is unsecured debt of its issuer, so it carries credit risk that a future
does not.

## Hedging and risk

**Hedge ratio, k.** How many units of the long leg to hold against one unit of the short leg. The
whole subject of `HEDGE_RATIO.md`.

**Shock beta.** How much a leg moves for a given move in the VIX, estimated by regression. Sizing
by the ratio of two shock betas is one way to choose k.

**Crash beta, or downside beta.** The same idea but measured only on the market's worst days,
typically the worst 5%. It answers the question that matters for a hedge: what happens when things
go badly, rather than on an average day. A negative crash beta means the position gains when the
market falls hardest.

**Drawdown.** The worst peak-to-trough loss over a period.

**Turnover.** How much trading a rule generates, measured in units of the book per year. It is the
only channel through which transaction costs enter, which is why `ratio_roll_optimum.py` searches
the ratio and the refresh frequency together rather than separately.

**Basis points, bp.** One hundredth of a percent. Transaction costs are usually quoted this way.

## How results are judged

**Out-of-sample.** Tested on data the model was not fitted on. Everything reported here is out of
sample; in-sample numbers are not evidence of anything.

**Walk-forward.** Train on earlier days, test on the next one, then roll forward and repeat. It
mimics how a model would actually be used and is stricter than shuffling data at random, because
it never lets the model see the future.

**R squared, R2.** The share of variation a model explains. Out-of-sample R2 is scored against
simply predicting the training average, so zero means "no better than a constant" and negative
means "worse than a constant."

**AUC.** A score from 0.5 to 1 for how well a model separates two classes, here calm windows from
busy ones. 0.5 is a coin flip.

**Sharpe ratio.** Return divided by volatility, annualised. Roughly, how much you earn per unit of
risk taken. A Sharpe of 0.5 is modest, 1.0 is good, and anything much higher usually means
something has been measured wrong.

**Diebold-Mariano test.** A test for whether one forecast is genuinely better than another, rather
than better by luck. It works on the day-by-day difference in their errors.

**Holm correction.** If you run sixteen tests, one will look significant by chance even when
nothing is there. Holm adjusts the p-values to account for how many tests were run. It is
conservative, and it assumes the tests are independent, which is why this repo also reports a
joint test when the tests are really several views of the same question.

**Block bootstrap.** Resampling the data in contiguous chunks rather than individual days, so that
the resampled series keeps the clustering that real financial data has. Used for the error bars on
Sharpe ratios and crash betas.

**Newey-West standard errors.** Standard errors adjusted for the fact that financial data is
autocorrelated, so ordinary error bars would be too narrow.

**Null result.** A tested idea that did not work. This repo records them deliberately, because
knowing what has already been ruled out is most of the value in a research log.
