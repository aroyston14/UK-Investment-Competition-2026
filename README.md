# Trend-Filtered Risk Parity

## Purpose

Can a portfolio that balances *risk* rather than *money*, and steps aside from assets in a downtrend, protect capital in a falling market better than a traditional 60/40 portfolio?

## Description

A Python portfolio engine that I built and ran live in the UMushroom UK Investment Competition 2026, managing a £100k virtual portfolio of UK-listed ETFs. I placed **2nd in the national Grand Final** (2nd of 20 finalists, from 850+ entrants), having won the Bath pre-final, and pitched the strategy to an expert jury of industry professionals from asset management, hedge funds, private equity and commodities trading.

The engine combines three ideas:
- **Risk parity across economic groups**: portfolio risk is split equally (25% each) between equity, rates, credit and real assets.
- **A trend filter**: within each group, funds that are trending down hand their share of the risk to the funds that are trending up.
- **A volatility cap**: if the portfolio's estimated volatility rises above 5%, part of it is moved into cash.

Each week the engine produced target weights and a list of proposed trades, which I then placed by hand on the competition platform.

- **Objective:** steady, positive, diversified returns that preserve capital and avoid steep drawdowns.
- **Investor profile:** a cautious sterling investor with a six-week time horizon (the length of the competition).

## Competition results

Over the live competition (October to November 2026) the portfolio returned **−1.9%** compared with **−3.8%** for a 60/40 benchmark in a falling market, with a maximum drawdown of about **2%** compared with about 6% for the 60/40. This beat 86.5% of portfolios in the competition, in a period where only about 2% of the 850 portfolios finished in profit.

### What happened in the markets, and how the portfolio reacted

| What happened (Oct – Nov 2026) | How the portfolio reacted |
|---|---|
| An AI-led tech sell-off: world equities fell 8% and emerging markets 17% | Equity carried 25% of the risk but only about 12% of the money, and the trend filter had already halved emerging markets before the 17% fall |
| Gilts rose as equities fell: UK gilts +2%, corporate bonds +1% | Bonds made up over 70% of the money, so they cushioned the fall |
| Gold fell 12% after its trend turned down in October | The trend filter switched gold off and I sold it on 21 October, before the fall |
| Oil fell as US–Iran tensions eased (Brent −16% in the week to 6 November) | Commodities fell 11%. I kept them as the portfolio's inflation hedge, limited to 25% of the risk, but they were the biggest drag on performance |

Every weekly run, and whether or not I traded it, is recorded in [`output/README.md`](output/README.md), and the portfolio snapshots in `data/holdings/` confirm each trade.

## Why not just 60/40?

A 60/40 portfolio looks balanced in terms of money, but not in terms of risk. Equities are far more volatile than bonds, so about 85% of the portfolio's risk actually comes from the 60% in equities. This is usually fine, as bonds tend to rise when equities fall, but in 2022 both fell together as interest rates rose, and a 60/40 of global equities and gilts lost **18.8%**.

Risk parity fixes the first problem by giving each group of assets the same share of risk, which means holding more of the calmer assets (such as short-dated gilts) and less of the volatile ones. However, risk parity on its own still struggled in 2022 (−8.0% in my backtest), because it kept holding bonds while they fell. This is why I added the trend filter.

## How the strategy works

The pipeline runs every Friday, in this order:

1. **Covariance.** I estimate the covariance matrix from one year of weekly returns. With only 52 observations for 10 funds the sample estimate is noisy, so I shrink the correlations towards zero using **Ledoit-Wolf shrinkage**, keeping each fund's own volatility unchanged. This reduces the matrix's condition number from about 227 to 30, making the weights far more stable.
2. **Trend scores.** Each fund gets a score of 0, ½ or 1: half a point if its 6-month return is positive and half a point if its 12-month return is positive. To stop the signal flickering on and off around zero, each horizon only changes direction once its return moves beyond **±1%** (a dead-band).
3. **Risk budgets.** Each of the four groups gets 25% of the portfolio's risk, which is then split between its funds in proportion to their trend scores. If every fund in a group is trending down, that group's risk is shared out among the other groups.
4. **Weights.** I find the long-only weights where each fund's share of the portfolio's risk, w_i(Σw)_i / w'Σw, equals its budget. This is solved as a convex optimisation problem (Spinu 2013), so there is exactly one solution.
5. **Caps.** No fund can hold more than 25% of the portfolio, except the broad short-gilt and corporate bond funds, which are capped at 40% (low-volatility bond funds need large weights to carry their share of the risk).
6. **Volatility cap.** If the portfolio's estimated volatility is above 5%, every weight is scaled down by the same factor and the rest is held in cash. The estimate is the higher of the one-year volatility and a fast 20-day exponentially weighted estimate, so a sudden spike in volatility cuts risk within days rather than months.
7. **Trades.** The engine compares the targets with my current holdings and proposes trades, skipping any smaller than 0.5% of the portfolio.

![Final competition portfolio: share of money vs share of risk](docs/images/final_portfolio_money_vs_risk.png)

This chart shows the final portfolio I held in the competition. Notice how the short-dated gilt fund holds 31% of the money but only 10% of the risk, while commodities hold 14% of the money but 25% of the risk. Each group carries exactly 25% of the risk, and gold holds nothing because its trend was off.

## Example weekly output

Each weekly run saves two files. These are the real files from my final rebalance of the competition, on 3 November 2026.

`targets_<date>.csv` gives each fund's trend score, risk budget, target weight and achieved share of risk:

| Fund | Group | Trend | Risk budget | Weight | Share of risk |
|---|---|---:|---:|---:|---:|
| MSCI World (£-hedged) | Equity | 1 | 7.1% | 4.4% | 7.1% |
| FTSE 100 | Equity | 1 | 7.1% | 3.5% | 7.1% |
| Europe ex-UK (£-hedged) | Equity | 1 | 7.1% | 3.6% | 7.1% |
| Emerging Markets | Equity | ½ | 3.6% | 1.6% | 3.6% |
| UK Gilts | Rates | ½ | 5.0% | 5.1% | 5.0% |
| UK Gilts 0–5yr | Rates | 1 | 10.0% | 31.1% | 10.0% |
| Index-Linked Gilts | Rates | 1 | 10.0% | 6.8% | 10.0% |
| IG Corporate Bonds | Credit | 1 | 25.0% | 29.6% | 25.0% |
| Gold | Real assets | 0 | 0.0% | 0.0% | 0.0% |
| Commodities | Real assets | 1 | 25.0% | 14.4% | 25.0% |

`orders_proposed_<date>.csv` compares the targets with my current holdings and lists the trades needed to reach them (any trade under 0.5% of the portfolio is skipped):

| Fund | Side | Amount | Approx. units | Current weight | Target weight |
|---|---|---:|---:|---:|---:|
| UK Gilts 0–5yr | SELL | £6,019 | 1,060 | 37.1% | 31.1% |
| UK Gilts | BUY | £5,036 | 246 | 0.0% | 5.1% |
| Index-Linked Gilts | SELL | £1,273 | 115 | 8.0% | 6.8% |
| Commodities | BUY | £1,086 | 141 | 13.3% | 14.4% |
| IG Corporate Bonds | BUY | £947 | 8 | 28.7% | 29.6% |

Here the all-maturity gilt fund's 6-month trend had turned positive, giving it half a trend score and a share of the rates group's risk, so the engine moved money into it from short-dated gilts. Nothing is traded automatically: I placed these orders by hand on the competition platform.

## The funds

| Group | Fund (ticker) | Exposure | Annual cost |
|---|---|---|---:|
| Equity | iShares MSCI World £-Hedged (IGWD) | Developed market equities | 0.55% |
| Equity | iShares MSCI Europe ex-UK £-Hedged (EUXS) | European equities | 0.40% |
| Equity | iShares Core FTSE 100 (CUKX) | UK large caps | 0.07% |
| Equity | iShares Core MSCI EM IMI (EIMI) | Emerging market equities | 0.18% |
| Rates | iShares UK Gilts 0–5yr (IGL5) | Short-dated gilts | 0.07% |
| Rates | iShares £ Index-Linked Gilts (INXG) | Inflation-linked gilts | 0.10% |
| Rates | Vanguard U.K. Gilt (VGVA) | All-maturity gilts | 0.07% |
| Credit | iShares Core £ Corp Bond (SLXX) | £ investment-grade corporate bonds | 0.20% |
| Real assets | iShares Diversified Commodity Swap (ICOM) | Oil, metals and crops | 0.19% |
| Real assets | iShares Physical Gold (IGLN) | Gold | 0.12% |

I chose the funds using these criteria:
- **Fit:** one index fund per exposure, each sitting in a single economic group.
- **Cost:** low ongoing charges, averaging 0.16% a year across the portfolio.
- **Liquidity:** LSE-listed ETFs of very liquid markets (gilts and large-cap equities).
- **Quality:** UCITS funds from BlackRock iShares and Vanguard.
- **Currency:** £-hedged developed market equities and sterling bonds. I was willing to pay 0.55% for the hedged World fund, because otherwise currency movements would have dominated its risk.

I deliberately left out high-yield bonds (they tend to behave like equities in a sell-off, blurring the groups), single stocks and cryptocurrency (fat tails and sudden jumps that a covariance matrix underestimates), and anything that was illiquid or not available on the competition platform.

## Risks and how I managed them

| Risk | How I managed it |
|---|---|
| Market | The risk-balanced mix gave an estimated volatility of about 3.6%, well below the 5% volatility cap, and I reviewed it every week |
| Concentration | 25% of the risk per economic group, and weight caps of 25% per fund (40% for the broad bond funds) |
| Currency | £-hedged developed market equities, with unhedged US dollar exposure limited to about 16% of the portfolio (commodities and emerging markets) |
| Liquidity | Only large, liquid ETFs: no single stocks and no leverage |
| Model and noise | Ledoit-Wolf shrinkage of the covariance matrix, a ±1% trend dead-band to reduce whipsaw, and skipping any trade under 0.5% of the portfolio |

The trend signals at each weekly rebalance show how the filter moved the portfolio during the competition:

| Fund | 19 Oct | 26 Oct | 3 Nov | 11 Nov |
|---|:---:|:---:|:---:|:---:|
| World | On | On | On | On |
| Europe | On | On | On | On |
| FTSE 100 | On | On | On | On |
| Emerging markets | On | Half | Half | Half |
| Short gilts | On | On | On | On |
| Index-linked gilts | Half | On | On | On |
| All-maturity gilts | Off | Off | Half | Half |
| Corporate bonds | Half | On | On | On |
| Commodities | On | On | On | Half |
| Gold | Off | Off | Off | Off |

## Backtest results

I backtested the strategy with weekly rebalancing from January 2022 to November 2026. Each Friday's weights only use prices up to that Friday, and the orders are filled at the **next** day's close, as on the competition platform, so no future information is used. Uninvested cash earns the sterling overnight rate (SONIA).

![Growth of £100 and drawdowns for the strategy, equal weight and 60/40](docs/images/backtest_growth_drawdown.png)

| | Strategy | No vol cap | Risk parity, no trend | Equal weight | 60/40 |
|---|---:|---:|---:|---:|---:|
| Annual return | 5.1% | 5.4% | 3.1% | 5.5% | 4.0% |
| Volatility | **4.4%** | 7.2% | 7.1% | 8.8% | 10.4% |
| Sharpe ratio (vs SONIA) | **0.23** | 0.20 | −0.10 | 0.19 | 0.04 |
| Max drawdown | **−3.4%** | −7.2% | −16.6% | −16.5% | −26.0% |
| 2022 return | **+2.3%** | +1.9% | −8.0% | −7.1% | −18.8% |
| Turnover per year | 2.9× | 4.0× | 1.0× | 0.5× | 0.5× |

The strategy earned roughly the same return as an equal-weight portfolio but with **half the volatility** and **a fifth of the drawdown**, and it made money in 2022 while the 60/40 lost 18.8%. Comparing the "risk parity, no trend" column with the strategy shows that most of the 2022 protection came from the trend filter, not from risk parity itself.

The competition platform charged no trading costs, but with a 0.10% cost on every trade the strategy still returns 4.8% a year (Sharpe ratio 0.16). The ±1% dead-band cut turnover by 26% in the backtest.

## Installation

In a terminal run (needs Python 3.10 or later):
```bash
git clone https://github.com/aroyston14/UK-Investment-Competition-2026.git
cd trend-filtered-risk-parity
pip install -r requirements.txt
python engine/portfolio.py
python -m pytest engine
```

## List of relevant commands

`python engine/fetch_prices.py` - downloads the latest prices from Yahoo Finance and converts them to GBP (a snapshot is already included)
`python engine/portfolio.py` - prints the current target portfolio
`python engine/backtest.py` - reruns the backtest and saves the results to `output/backtest/`
`python engine/run_weekly.py` - produces the target weights and proposed trades against the latest holdings file
`python -m pytest engine -v` - runs the tests

## File Structure

```
trend-filtered-risk-parity/
├── engine/
│   ├── universe.py         # the funds, their tickers and ISINs, and the four economic groups
│   ├── fetch_prices.py     # Yahoo Finance download, GBP conversion, data checks
│   ├── portfolio.py        # the strategy: covariance → trend → budgets → weights → caps → vol cap
│   ├── run_weekly.py       # weekly run: target weights and proposed trades
│   ├── backtest.py         # weekly walk-forward backtest against four alternatives
│   └── test_engine.py      # pytest suite
├── data/
│   ├── prices/             # GBP total-return prices and the SONIA cash proxy
│   └── holdings/           # live portfolio snapshots from the competition platform
├── output/
│   ├── backtest/           # summary statistics and weekly portfolio values
│   ├── implemented/        # weekly runs that I traded
│   └── not_traded/         # weekly runs that I did not trade, with reasons
└── docs/images/            # charts used in this README
```

## Testing

Each test checks a specific claim about the strategy rather than just running the code. The tests check that each group carries 25% of the risk and every fund hits its own risk budget, that two uncorrelated assets with 10% and 20% volatility get weights of ⅔ and ⅓ (worked out by hand), that the trend scores and dead-band behave as intended, that the weight caps and volatility cap work when they bind, and that rebuilding my final competition rebalance from the saved prices reproduces the weights I actually traded.

## Assumptions and Limitations

The backtest only covers about five years and one major market regime (the joint stock and bond sell-off of 2022), and some funds have shorter histories, for example the 0–5yr gilt fund only joins in mid-2024. The dead-band and volatility cap were checked over the same period they are reported on, so the results are partly in-sample. UK investment-grade corporate bonds are also highly correlated with gilts (about 0.9 over the past year), so the credit group carries a large amount of interest-rate risk, meaning the portfolio's real exposure to interest rates is higher than 25%. Finally, platform fees, currency conversion fees and tax are not modelled.

## Possible extensions

- [x] Risk parity across four economic groups
- [x] Trend filter with a dead-band
- [x] Volatility cap using a fast EWMA estimate
- [ ] Scale risk budgets by the strength of the trend, not just its direction
- [ ] Separate the interest-rate and credit-spread risk in corporate bonds
- [ ] Add more asset classes, such as global inflation-linked bonds
- [ ] Test the strategy on a longer history, including periods before 2022

## Use of generative AI in this project

I used generative AI (Claude) to help me debug the code and write the tests but the strategy, design choices, features, fund selection and description were all my own. 

---
