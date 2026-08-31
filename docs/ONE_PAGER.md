# The VIX calendar spread: what it is worth, and what it is not

One page on the trade I have been testing, what changed when I rebuilt it on thirteen years of data,
and what I would and would not do with it. Everything below is out of sample on Cboe's own
settlement prices, 2013 to 2026, and reproducible from free public data with no vendor key.

## The trade

Sell the front VIX future and hold the next month against it. The premise is that VIX futures price
in more volatility than shows up, so selling volatility pays, but selling the front outright takes
the full equity crash with it. Holding the next month against the front keeps most of the premium
and cancels most of the crash, because in a spike both legs jump together.

## What it earns

| | naked short front | calendar spread |
|---|---|---|
| Sharpe (gross) | +0.50 +/-0.57 | +0.51 +/-0.58 |
| Sharpe (net of roll cost) | +0.46 | +0.46 |
| annual return | +44.2% | +7.3% |
| annual volatility | 88.9% | 14.5% |
| worst day | -112.6% | -15.0% |
| beta to the S&P | +3.82 | +0.56 |
| beta on the S&P's worst 5% of days | +3.68 | +0.48 |

## The three things I got wrong before, and have corrected

**1. The spread does not earn a better Sharpe than a naked short.** I previously reported 0.73
against 0.48 and treated that as the headline. On thirteen years the two are 0.51 and 0.50, and a
paired bootstrap on the difference gives +0.01 with a 95% interval of -0.26 to +0.28, p = 0.94. They
are not distinguishable. The earlier gap was inside the error bar of an eight year sample, and I had
not put an error bar on it.

**2. The real result is the crash, and it is much larger than I said.** The spread carries 13% of
the naked short's downside beta. On 5 February 2018 the front VIX future rose 113% in a day, so an
unlevered one lot naked short lost more than its entire notional. That is not a drawdown, it is
insolvency, and it is the day XIV was terminated. The spread lost 20% over the same window. In March
2020 it was -17% against -84%. This is the finding worth keeping.

**3. The carry did not decay.** I reported the trade as strong 2019 to 2023 and broken from 2024,
and said the decay needed explaining before anyone allocated. It was a window artefact. My old
sample began in 2018 and could not see that 2013, 2014 and 2015 were also losing years, long before
the trade could have been crowded. Tested directly: a time trend and a 2024 break are both
indistinguishable from zero on their own, and per contract open interest shows no crowding, with the
heaviest positioning quartile not the worst performing. The trade has multi year flat stretches and
2024 to 2026 is one of them.

## What I could not make work

- **Timing it by the curve's slope.** No predictive power, which matches what I found earlier by a
  different route.
- **Choosing different legs or hedge ratios.** I searched the design space. Every variant sits
  within noise of every other on Sharpe. What the choices reliably move is crash exposure, which
  runs from +1.70 downside beta (front against the sixth month) to roughly zero (over hedged).
- **Timing it by the vol level.** This one does have out of sample signal, a correlation of +0.30
  between predicted and realised cycle returns on held out data, and it is economically sensible
  since the spread stays short the vol level and vol mean reverts. But turning it into a gate does
  not produce a Sharpe improvement that survives a paired test. It improves the drawdown, not the
  return.
- **ES order flow leading the VIX intraday.** Null. Direction sign hits straddle 50%, and once the
  VIX's own recent volatility is in the model the order book adds nothing to the size of the next
  move either. An earlier +0.13 correlation was an artefact of aligning 46 million ES rows onto
  about 3,300 independent VIX minutes, and should not be quoted.

## What I would do with it

Not allocate it as an alpha. At a Sharpe near 0.5 with an error bar of +/-0.57 it is not
distinguishable from zero on thirteen years, and it should not be sold as a return source.

It is worth something as a **risk shaping structure**. If the firm wants short volatility exposure
at all, this is how to hold it without the tail that ends careers, and the design search says you
can dial the crash exposure down to about zero while holding the same Sharpe. The honest pitch is a
safer way to be short volatility, sized small, expected to go flat for years at a time.

The more durable output is the method. The curve rebuild, the roll aware backtester and the scoring
with error bars all run on free public data, so any number here can be checked from a clean clone.
That is also the part I would reuse: the curve level and premium as point in time inputs to the
firm's existing models, where a low turnover signal does not have to clear a cost hurdle.

## What would change my mind

A vol spike traded live, and a second month of order book data. The spike matters because every
number above is a backtest through crashes rather than a position held into one. The second month
matters because the intraday null rests on 22 days.
