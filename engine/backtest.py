#This file runs a weekly backtest of the strategy against some simple alternatives.
#
#Usage:  py engine/backtest.py
#Writes: output/backtest/summary_platform.csv, summary_real_costs.csv and weekly_values.csv
#
#Every Friday the weights are recomputed using only prices up to that Friday. As on the UMushroom platform, the orders
#are filled at the NEXT trading day's close (a one-close lag), so no future data is ever used. Between rebalances the
#holdings drift with prices. As in the live process, a fund is only traded if its weight is 0.5 percentage points or
#more away from its target. Any uninvested cash earns the overnight rate.
#
#There are two cost settings:
#   platform    no trading costs (the competition platform charged none)
#   real_costs  0.10% of every trade (the bid-ask spread plus commission)
#Neither includes platform/custody fees, FX conversion fees on USD-quoted funds, or tax.
#Fund fees (OCFs) are already inside the ETF prices, and UK-listed ETFs pay no stamp duty.
#
#The ratios use the sterling overnight rate (SONIA) as the risk-free rate: data/prices/cash_gbp.csv is the
#Amundi Smart Overnight Return GBP ETF (CSH2.L), which tracks it.
#
#The strategies compared are:
#   strategy        the engine: risk budgets by group, trend filter, weight caps and the 5% volatility cap
#   strategy_no_cap the same without the volatility cap (always fully invested, as in the competition)
#   rp_no_trend     the same risk budgeting but with every trend score fixed at 1 (no trend filter)
#   equal_weight    equal money in every fund
#   60/40           60% MSCI World (£-hedged) + 40% UK gilts
#
#Funds join once they have a year of prices (the 0-5yr gilt fund, launched in May 2023, joins in mid-2024).

#sys and Path are used to find the other engine files and the data folders
import sys
from pathlib import Path

#replace lets me copy the settings with one value changed (e.g. turning the volatility cap off)
from dataclasses import replace

#numpy and pandas for the maths and data handling
import numpy as np
import pandas as pd

#Making sure the other engine files can be imported, then importing the strategy's functions and the minimum trade size
sys.path.insert(0, str(Path(__file__).parent))
from portfolio import (Params, budget_weights, build, capped_budget_weights,  # noqa: E402
                       risk_budgets, weekly_cov)
from run_weekly import MIN_TRADE  # noqa: E402

#The project's root folder
ROOT = Path(__file__).resolve().parents[1]

#The cost of trading, as a fraction of the money traded, for each cost setting
COSTS = {"platform": 0.0, "real_costs": 0.001}


#This function gives the weights for risk parity without the trend filter (every trend score fixed at 1)
def no_trend_weights(px, p):
    px = px.dropna(axis=1, thresh=p.trend_long + 1)
    cov = weekly_cov(px, p.cov_weeks)
    b = risk_budgets(cov.index, pd.Series(1.0, index=cov.index))
    w = budget_weights(cov, b)

    #Applying the same weight caps as the full strategy
    caps = p.caps(cov.index)
    if (w.values > caps + 1e-9).any():
        vol = float(np.sqrt(w @ cov.values @ w))
        w = pd.Series(capped_budget_weights(cov.values, b.values, vol, caps, x0=w.values), index=cov.index)
    return w


#This function returns the target weights for whichever strategy is being tested
def target_weights(name, px, p):
    if name == "strategy":
        return build(px, p)["weight"].drop("CASH")
    if name == "strategy_no_cap":
        return build(px, replace(p, vol_cap=None))["weight"].drop("CASH")
    if name == "rp_no_trend":
        return no_trend_weights(px, p)
    if name == "equal_weight":
        live = px.columns[px.notna().sum() > p.trend_long]
        return pd.Series(1 / len(live), index=live)
    if name == "60/40":
        return pd.Series({"WORLD_H": 0.6, "GILTS": 0.4})
    raise ValueError(name)


#This function runs the backtest for one strategy. It returns the daily portfolio value (starting at 1)
#and the annual turnover (buys plus sells, as a share of the portfolio's value).
def run(name, px, cash, start, cost, p=Params()):
    rets = px.pct_change().fillna(0.0)
    cash_ret = cash.reindex(px.index).ffill().pct_change().fillna(0.0)
    fridays = set(px.resample("W-FRI").last().index)
    days = px.index[px.index >= start]

    #The portfolio starts fully in cash
    w = pd.Series(0.0, index=px.columns)
    value, values, traded, pending = 1.0, [], 0.0, None

    #Now stepping through the backtest one day at a time
    for i, d in enumerate(days):

        #First applying today's returns to yesterday's holdings (uninvested money earns the cash return)
        if i > 0:
            r = rets.loc[d]
            growth = (w * (1 + r)).sum() + (1 - w.sum()) * (1 + cash_ret.loc[d])
            w = w * (1 + r) / growth
            value *= growth

        #Then filling yesterday's orders at today's close, skipping any trade under the minimum size
        #(apart from the very first trades, out of cash)
        if pending is not None:
            gap = pending - w
            if not w.any():
                trade = gap
            else:
                trade = gap.where(gap.abs() >= MIN_TRADE, 0.0)
            turnover = trade.abs().sum()
            value *= 1 - cost * turnover
            traded += turnover
            w = w + trade
            pending = None

        #On Fridays (and the first day) the new target weights are decided at this close, using data up to this close
        if d in fridays or i == 0:
            pending = target_weights(name, px.loc[:d], p).reindex(px.columns).fillna(0.0)
        values.append(value)

    years = (days[-1] - days[0]).days / 365.25
    return pd.Series(values, index=days), traded / years


#This function works out the performance statistics for a backtest
def stats(v, cash, turnover):
    r = v.pct_change().dropna()
    rf = cash.reindex(v.index).ffill().pct_change().reindex(r.index).fillna(0.0)

    #The daily return above cash
    ex = r - rf
    years = (v.index[-1] - v.index[0]).days / 365.25
    cagr = v.iloc[-1] ** (1 / years) - 1
    cash_cagr = (1 + rf).prod() ** (1 / years) - 1
    vol = r.std() * np.sqrt(252)

    #The downside volatility only counts days that underperformed cash
    downside = np.sqrt((np.minimum(ex, 0) ** 2).mean()) * np.sqrt(252)

    #The maximum drawdown is the worst fall from a previous peak
    dd = (v / v.cummax() - 1).min()

    #The return in each calendar year
    y = v.resample("YE").last()
    yearly = y.pct_change()
    yearly.iloc[0] = y.iloc[0] / v.iloc[0] - 1

    #Rolling returns over about 6 weeks (the length of the competition)
    six_wk = v.iloc[::5].pct_change(6).dropna()

    out = {
        "annual_return": cagr, "cash_annual_return": cash_cagr, "return_above_cash": cagr - cash_cagr,
        "volatility": vol,
        "sharpe": ex.mean() * 252 / vol,                    #excess return / volatility
        "sortino": ex.mean() * 252 / downside,              #excess return / downside volatility
        "max_drawdown": dd, "calmar": cagr / abs(dd),       #return / worst fall
        "worst_6wk": six_wk.min(), "share_6wk_positive": (six_wk > 0).mean(),
        "turnover_per_year": turnover,
    }
    out.update({f"return_{yr.year}": x for yr, x in yearly.items()})
    return out


#This is the main function, which runs every strategy under both cost settings and saves the results
def main():
    px = pd.read_csv(ROOT / "data/prices/prices_gbp.csv", index_col=0, parse_dates=True)
    cash = pd.read_csv(ROOT / "data/prices/cash_gbp.csv", index_col=0, parse_dates=True)["CASH"]
    p = Params()

    #The backtest starts on the first Friday after a full year of prices is available
    first = px.index[p.trend_long + 1]
    start = px.index[px.index >= first + pd.offsets.Week(weekday=4)][0]
    out = ROOT / "output" / "backtest"
    out.mkdir(parents=True, exist_ok=True)

    #These statistics are ratios, so they are printed as numbers rather than percentages
    pct = {"sharpe", "sortino", "calmar"}

    for label, cost in COSTS.items():
        curves, rows = {}, {}
        for name in ("strategy", "strategy_no_cap", "rp_no_trend", "equal_weight", "60/40"):
            v, to = run(name, px, cash, start, cost, p)
            curves[name], rows[name] = v, stats(v, cash, to)
        summary = pd.DataFrame(rows)
        summary.to_csv(out / f"summary_{label}.csv")

        #The weekly portfolio values are only saved for the no-cost (platform) setting
        if label == "platform":
            pd.DataFrame(curves).resample("W-FRI").last().to_csv(out / "weekly_values.csv")
        print(f"\n== {label}: backtest {start.date()} -> {px.index[-1].date()}")
        print(summary.apply(lambda row: row.map(lambda x: f"{x:.2f}" if row.name in pct else f"{x:.1%}"),
                            axis=1).to_string())


if __name__ == "__main__":
    main()
