# Weekly runs

Each run writes `targets_<date>.csv` (target weights) and `orders_proposed_<date>.csv` (trades to
reach them). Nothing is traded automatically: orders were placed by hand on the platform.
New runs of `engine/run_weekly.py` land in this folder; move them once you know whether they were traded.

## implemented/ — rebalances actually placed

| Run | Trades | Evidence (next holdings snapshot) |
|---|---|---|
| 2026-10-19 | First full rebalance: bought short gilts, index-linked gilts, corp bonds, commodities; sold gold, trimmed equities | `holdings_2026-10-21` (placed 20–21 Oct) |
| 2026-10-26 | Moved money-market fund into corp bonds and linkers; trimmed short gilts and equities (EM 97 → 40 units). First run with the ±1% dead-band | `holdings_2026-11-03` |
| 2026-11-03 | Bought all-maturity gilts and commodities, sold short gilts and some linkers. Last rebalance; this is the final portfolio | `holdings_2026-11-11` |

## not_traded/ — runs not placed

| Run | Why |
|---|---|
| 2026-10-16 | First run, while setting the engine up; starting positions had already been bought by hand |
| 2026-10-20 | Re-run during the rebalance week (risk-budget rule being changed); superseded by 19 Oct orders |
| 2026-10-21 | Re-run during the rebalance week; superseded by 19 Oct orders |
| 2026-11-11 | Only a £645 short-gilt top-up proposed; not placed |
| 2026-11-25 | After Stage 1 ended (20 Nov); same £645 top-up as 11 Nov |

