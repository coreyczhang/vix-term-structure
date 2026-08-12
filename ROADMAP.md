# Roadmap

A multi-month plan for the project. Each phase lists the question it answers and the rule for
when to drop it, so we can check progress against it instead of drifting. "Drop it" means: if the
test does not clear its bar, we stop that thread and write down why, rather than keep pushing.

## Goal

One volatility question at two scales. At the seconds scale, a short-horizon volatility forecast for
the futures book that holds up across market conditions, plus a map of which order-flow features help
predict volatility, at which horizons, and in which conditions. At the macro scale, a tradable read on
the VIX term structure — where the variance risk premium is harvestable with the least crash risk. The
feature map is the lasting research output; the forecast, its execution-timing use, and the
term-structure trade are what make it useful.

## How this stays aligned

- Reporting (Petri): cautious. No strong claims until results hold across regimes. Report skill
  as a range, not a point. Results go in the written report, not offhand, so nothing has to be
  walked back later.
- Methods (Laurent): work in variance space for anything vol or variance related. VIX futures are
  forward implied-variance instruments, so the constant-maturity blend is done in variance, not on
  the vols directly. Same-model benchmarks, error bars, and a pre-registered kill on every test.
- Cross-asset: coordinate with the existing lead-lag work rather than duplicate it. The NQ and ES
  relationship is being looked at separately, so any peer work here is joined up with that, not run
  in parallel and uncoordinated.

## Status now

- Deployable core: the ES vol forecaster ranks calm vs busy windows at AUC 0.83 to 0.90 on one
  14-day window, with an order-flow gain at 1s, 5s, and 10s (curated feature block) and a ~29%
  execution-timing reduction, now translated into basis points and confirmed on a book-replay
  execution simulator.
- VIX term structure (the macro scale): a front/next calendar spread harvests the variance risk
  premium at about a quarter of the crash beta of a naked short (Sharpe 0.73 vs 0.48; ES-beta 0.88 vs
  3.23), net ~0.43 in futures and ~0.73 in liquid ETFs. The durable win is structural, not a free
  Sharpe. See docs/TERM_STRUCTURE.md.
- Cross-asset VIX as an intraday *predictor* (distinct from the term-structure trade above): a clean
  null on this window. Constant maturity from front and next VX in variance space, but the raw level
  hurts (cross-day extrapolation) and the change and flow are within noise — the term structure was
  nearly flat on these calm days, so there was little to bite on.
- Limit: the intraday work is a single calm 14-day window; the term-structure ETF result is a calm
  2023–2026 window.

## Gating priority: more data

Multi-regime, multi-month ES data. Until the results hold on another month and through a vol spike,
every number carries the single-window caveat, and this blocks everything downstream.

Pre-registered question: do the forecaster's skill and the 1s and 10s flow gain replicate out of
the April window? Kill: if they do not, the deployable claim is downgraded to that one window.

## Phase 1: solidify the core

- Cross-regime validation of the forecaster and the flow gain.
- Economic translation of the 29% into basis points under a stated impact and participation model,
  with whoever owns execution.
- Productionize the forward-RV target and the flow features that help into the MSP pipeline.

Question: does the edge survive a new month, and what is the timing value in basis points?

## Phase 2: exhaust the ES flow space

- A richer, pre-registered flow block. We used about 15 features; the store has about 300.
- Minute-plus horizons, where the target changes character and slower signals may matter.
- Regime-conditioning, continuous rather than the discrete typing that was already subsumed.

Question: which flow features add over HAR, same model, and does the gain grow when vol is moving?

## Phase 3: cross-asset, done right (coordinate with the lead-lag work)

- NQ and ZN flow, a different mechanism from the slow VIX, since index and rate peers can lead ES
  intraday. Joined up with the lead-lag effort, not run separately.
- Retest VIX in a vol spike and at longer horizons, where the variance-space method and cross-asset
  information actually bite, unlike the flat calm-day term structure.
- Stationary transforms only, and watch extrapolation. The raw VIX level is a known trap.

Question: does any peer's flow add over HAR out of sample, in a form that is stationary and does
not extrapolate?

## Phase 4: forecast to decision

- Vol forecast into position sizing and vol targeting. This is where variance management, the part
  of the poker origin that actually transfers, pays off.
- Execution timing as a measured policy in basis points, with whoever runs execution.
- A proper market-impact model underneath both.

Question: does acting on the forecast improve sizing and execution in dollar terms?

## Standing discipline

Same-model benchmarks, 2-SEM error bars, cross-regime testing as a habit, pre-registration of each
feature block, and clean kills. That discipline is why the nulls so far are credible, and it is
what will make the positive results stick when they are reported up.
