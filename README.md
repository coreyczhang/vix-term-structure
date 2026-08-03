# A working short-term ES volatility forecast. Order flow adds a small gain.

This project predicts how volatile ES will be over the next few seconds. Volatility means how
much the price moves, up or down. It is easier to predict than direction. The desk can use it to
size trades and to trade at calmer moments.

## Recommendation

Keep this as a firm-owned side project. It works today on real ES data. To go further I want to
add three more instruments: NQ, VIX, and ZN. I can add NQ and ZN myself, because they are on the
same CME feed as ES. VIX trades on Cboe, so it needs a feed we may not have yet.

## What it does

I predict volatility over the next 1, 5, 10, and 30 seconds from the order book. I compare two
models. The first is HAR, the standard way to predict volatility from recent volatility. It is
the benchmark. The second adds order-flow features on top of HAR. The question is whether order
flow helps.

## Result 1: the forecast works

I tested it on 14 days of real ES, always on days it was not trained on. It sorts the next window
into calm or busy with a score (AUC) of 0.83 to 0.89, where 0.5 is a coin flip and 1.0 is
perfect. Most of that score comes from HAR.

It is useful in practice. If you trade only in the windows the model calls calm, you trade
through about 28% less volatility than trading at random times. Across test days the range is 22%
to 33%.

## Result 2: order flow helps a little

Order flow adds a small, real gain over HAR at the short horizons. The features that help are
trade and quote activity, which is how busy the book is.

| horizon | HAR score | HAR + flow score | gain from flow |
|---------|-----------|------------------|----------------|
| 1s  | 0.826 | 0.845 | +0.019 |
| 5s  | 0.878 | 0.883 | +0.005 |
| 10s | 0.886 | 0.892 | +0.006 |
| 30s | 0.874 | 0.880 | +0.006 |

The gain is solid at 1s and 10s. At 5s and 30s it is positive but too small to be sure.

## Why you can trust it

The baseline and the test use the same model, so the gain is the features and not the model. The
model trains on earlier days and is tested on later days, so it never sees the answer. Every
score has error bars across days. I also tried labeling the market as calm, normal, or busy and
feeding that in. It did not help, which shows the model already uses that information.

## The poker connection

I proposed this project as a carry-over from my poker engine,
[TiltStack](https://github.com/THETILTED1/TiltStack). The idea that carries over is judging risk
by how wide the range of outcomes is. In poker you bet more when the hand is calm and less when
it is wild. Here you trade more when the next few seconds look calm and less when they look wild.

| TiltStack (poker) | This project |
| --- | --- |
| Judge how wild the hand is before betting | Judge how wild the next few seconds are before trading |
| Read the table to gauge risk | Read the order book to gauge risk |
| Bet size follows the risk | Trade size and timing follow the risk |

Reading one opponent does not carry over, because the order book is many traders at once. The
part that carries over is judging risk from how wide the outcomes are.

## Next

Add NQ and ZN and test whether other instruments' order flow helps predict ES volatility. VIX is
the best one to add, because it is a volatility product, but it needs a Cboe feed. After that,
turn the 28% into a dollar cost with an impact model.

## Details

The method, full tables, and how to run it are in the repo, in [METHOD.md](METHOD.md) and
[FINDINGS.md](FINDINGS.md).
