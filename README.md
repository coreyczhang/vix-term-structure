# A working short-term ES volatility forecast. Order flow adds a small gain.

This project predicts how volatile ES will be over the next few seconds. It is easier to predict than direction. The desk can use it to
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
into calm or busy with a score (AUC) of 0.83 to 0.89. Most of that score comes from HAR.

It is useful in practice. If you trade only in the windows the model calls calm, you trade
through about 28% less volatility than trading at random times. Across test days the range is 22%
to 33%.

## Result 2: order flow helps a little

Order flow adds a small, real gain over HAR at the short horizons. The features that help are
trade and quote activity, which is how busy the book is.

| horizon | HAR score | HAR + flow score | gain from flow | range across days |
|---------|-----------|------------------|----------------|-------------------|
| 1s  | 0.826 | 0.845 | +0.019 | +0.011 to +0.027 |
| 5s  | 0.878 | 0.883 | +0.005 | -0.000 to +0.010 |
| 10s | 0.886 | 0.892 | +0.006 | +0.003 to +0.008 |
| 30s | 0.874 | 0.880 | +0.006 | -0.000 to +0.012 |

The gain at 1s and 10s stays above zero across test days, so it is real. At 5s and 30s the range
touches zero, so we cannot be sure, even though the average gain is about the same. That range is
the only thing separating 10s from 30s here.

## Caveats

The baseline and the test use the same model, so the gain is the features and not the model. The
model trains on earlier days and is tested on later days, so it's OOS and there's no lookahead. Every
score has error bars across days. I also tried labeling the market as calm, normal, or busy and
feeding that in. It did not help, which shows the model already uses that information.

## Poker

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

Cross-asset VIX has now been tested three ways (level, change, and front-month flow) and adds
nothing to HAR on this window, so it is not the lever. See [FINDINGS.md](FINDINGS.md). The open
cross-asset question is NQ and ZN flow, a different mechanism, and whether VIX behaves differently
in a vol spike or at longer horizons. Separately, turn the 28% timing result into a dollar cost
with an impact model. The full multi-month plan, with what each phase tests and when to drop it,
is in [ROADMAP.md](ROADMAP.md).

## Repo layout

`src/ofv/` holds the reusable pieces:
- `forward_rv.py` builds the volatility target, `features.py` the feature lists and day loader,
  `arms.py` the models and scoring, `families.py` the named feature groups, `align.py` and
  `peer.py` the cross-asset helpers.

`scripts/` is one script per question:
- `run_vol_es.py` does order flow beat HAR (the three-model table)
- `robustness.py` full battery: gain, folds, AUC, and the drivers
- `execution_value.py` the timing result (how much less volatility you trade through)
- `robustness_stability.py` how much the numbers move day to day
- `cross_month.py` does the April model still work in May
- `curated_cross_month.py` does the curated block still beat the 15-feature one in May
- `flow_families_es.py` which families of features add over HAR
- `curated_block_es.py` does a curated feature block beat the 15-feature one
- `regime_test.py` does a calm/normal/busy label help (it does not)
- `peer_vol_es.py` and `peer_flow_vol_es.py` cross-asset VIX level and VX flow
- `pull_vix_databento.py` pull the VIX futures data

Docs: `METHOD.md` how the test works, `FINDINGS.md` the results, `ROADMAP.md` the plan,
`DATABENTO.md` the data pull.
