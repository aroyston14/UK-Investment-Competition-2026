#These are the tests for the engine. Each one checks a specific claim I make about the strategy.
#
#Run:  py -m pytest engine -v

#Path is used to find the data and output folders
from pathlib import Path

#numpy and pandas for the data, and pytest to run the tests
import numpy as np
import pandas as pd
import pytest

#The parts of the strategy being tested
from portfolio import Params, budget_weights, build, risk_budgets, risk_contributions, trend_scores
from universe import GROUPS

#Loading the saved prices and rebuilding the final portfolio of the competition (from 11 Nov 2026)
ROOT = Path(__file__).resolve().parents[1]
PRICES = pd.read_csv(ROOT / "data/prices/prices_gbp.csv", index_col=0, parse_dates=True)
FINAL = build(PRICES.loc[:"2026-11-11"])


#=====================================================================================================================
#Risk budgeting
#=====================================================================================================================

#There are four economic groups, so each should carry 25% of the portfolio's risk
def test_each_group_carries_a_quarter_of_risk():
    t = FINAL.drop("CASH")
    by_group = t.groupby("group")["risk_contrib"].sum()
    assert set(by_group.index) == set(GROUPS)
    assert np.allclose(by_group.values, 0.25, atol=1e-3)


#The optimiser should hit every fund's risk budget, not just the group totals
def test_risk_shares_match_budgets():
    t = FINAL.drop("CASH")
    assert np.allclose(t.risk_contrib, t.budget, atol=1e-3)


#The weights should all be positive and add up to 1 (fully invested, with no borrowing or short selling)
def test_fully_invested_no_borrowing_no_shorts():
    t = FINAL.drop("CASH")
    assert (t.weight >= 0).all()
    assert t.weight.sum() == pytest.approx(1.0, abs=1e-6)


#A known answer that I worked out by hand: for equal risk with volatilities of 10% and 20% and no correlation,
#the calmer asset needs twice the money, so the weights are 2/3 and 1/3 (since w1 * 10% = w2 * 20%)
def test_known_answer_two_uncorrelated_assets():
    cov = pd.DataFrame(np.diag([0.10**2, 0.20**2]), index=["A", "B"], columns=["A", "B"])
    w = budget_weights(cov, pd.Series([0.5, 0.5], index=["A", "B"]))
    assert w["A"] == pytest.approx(2 / 3, abs=1e-4)
    assert w["B"] == pytest.approx(1 / 3, abs=1e-4)


#Within a group, funds with the same score should get the same budget, and a half score should get half the share
def test_budget_split_by_trend_score_within_group():
    assets = [a for members in GROUPS.values() for a in members]
    s = pd.Series(1.0, index=assets)
    s["EM"] = 0.5
    b = risk_budgets(assets, s)
    assert b["WORLD_H"] == pytest.approx(b["FTSE100"])
    assert b["EM"] == pytest.approx(b["WORLD_H"] / 2)
    assert b[GROUPS["Equity"]].sum() == pytest.approx(0.25)


#If every fund in a group is switched off, that group's risk should be handed to the other three groups
def test_group_with_every_fund_off_hands_risk_to_other_groups():
    assets = [a for members in GROUPS.values() for a in members]
    s = pd.Series(1.0, index=assets)
    s[GROUPS["Real assets"]] = 0.0
    b = risk_budgets(assets, s)
    assert b[GROUPS["Real assets"]].sum() == 0
    for g in ("Equity", "Rates", "Credit"):
        assert b[GROUPS[g]].sum() == pytest.approx(1 / 3)


#If every trend is off, the whole portfolio should be held in cash
def test_every_trend_off_means_all_cash():
    cov = pd.DataFrame(np.diag([0.01, 0.04]), index=["A", "B"], columns=["A", "B"])
    w = budget_weights(cov, risk_budgets(["A", "B"], pd.Series(0.0, index=["A", "B"])))
    assert (w == 0).all()


#Gold's trend was off in the final portfolio, so it should hold nothing
def test_trend_off_fund_gets_zero_weight():
    assert FINAL.loc["GOLD", "trend"] == 0
    assert FINAL.loc["GOLD", "weight"] == 0


#=====================================================================================================================
#Trend filter
#=====================================================================================================================

#This helper turns a list of prices into a DataFrame of business days ending on a Friday
def _prices(path):
    idx = pd.bdate_range(end="2025-06-27", periods=len(path))
    return pd.DataFrame({"X": path}, index=idx)


#Short horizons keep the test data small
SHORT = Params(trend_short=5, trend_long=10)


#A rising price should score 1, a falling price 0, and a price that has just turned down should score a half
def test_trend_scores_on_half_off():
    n = 80
    up = np.linspace(100, 150, n)
    down = np.linspace(150, 100, n)

    #Rising for months, then a 2% dip in the last week: the short horizon is down but the long horizon is still up
    turn = np.r_[np.linspace(100, 150, n - 5), np.linspace(149.5, 147, 5)]
    for path, expected in ((up, 1.0), (down, 0.0), (turn, 0.5)):
        assert trend_scores(_prices(path), SHORT)["X"] == expected


#A trend that is up should stay up when the return only slips to -0.5%, as this is inside the ±1% band.
#Without the band, the same data would switch it off.
def test_dead_band_ignores_small_moves():
    path = np.r_[np.linspace(100, 150, 60), np.full(20, 150.0)]
    px = _prices(path)

    #A -0.5% move on the final Friday: with the band on, the trend is unchanged
    px.iloc[-1] = 150 * 0.995
    assert trend_scores(px, SHORT)["X"] == 1.0
    assert trend_scores(px, Params(trend_short=5, trend_long=10, trend_band=0.0))["X"] == 0.0

    #A -3% move is outside the band, so the trend switches off
    px.iloc[-1] = 150 * 0.97
    assert trend_scores(px, SHORT)["X"] == 0.0


#=====================================================================================================================
#Weight caps
#=====================================================================================================================

#With tighter caps that do bind, no fund should be over its cap and the weights should not add up to more than 1
def test_caps_respected_when_they_bind():
    t = build(PRICES.loc[:"2026-11-11"], Params(cap_overrides={"GILTS05": 0.20, "CORP": 0.20}))
    assert t.attrs["capped"]
    w = t.weight.drop("CASH")
    assert (w <= 0.20 + 1e-6).all()
    assert w.sum() <= 1 + 1e-6


#The caps did not bind in the final competition portfolio
def test_caps_did_not_bind_in_final_portfolio():
    assert not FINAL.attrs["capped"]


#=====================================================================================================================
#Volatility cap
#=====================================================================================================================

#With a 2% cap (below the portfolio's ~3.6% volatility) the engine should hold cash, the estimated volatility should
#land exactly on the cap, and each fund's share of the risk should be unchanged
def test_vol_cap_moves_to_cash_and_keeps_risk_split():
    t = build(PRICES.loc[:"2026-11-11"], Params(vol_cap=0.02))
    w = t.drop("CASH")
    assert t.attrs["invested"] < 1
    assert t.loc["CASH", "weight"] == pytest.approx(1 - t.attrs["invested"])
    assert max(t.attrs["ex_ante_vol"], t.attrs["fast_vol"]) == pytest.approx(0.02, abs=1e-6)
    assert np.allclose(w.risk_contrib, w.budget, atol=1e-3)


#At 5% the cap never bound during the competition, so adding it did not change any of the trades I made
def test_vol_cap_did_not_bind_in_competition():
    for d in ("2026-10-19", "2026-10-26", "2026-11-03", "2026-11-11"):
        assert build(PRICES.loc[:d]).attrs["invested"] == 1.0


#=====================================================================================================================
#Matching what was actually traded
#=====================================================================================================================

#Rebuilding the 3 Nov run from today's price file should give the weights I actually traded
#(to within 0.5 percentage points, as the price history can be revised slightly)
def test_reproduces_last_implemented_rebalance():
    saved = pd.read_csv(ROOT / "output/implemented/targets_2026-11-03.csv", index_col=0)["weight"]
    now = build(PRICES.loc[:"2026-11-03"])["weight"]
    assert np.allclose(now.reindex(saved.index).fillna(0), saved.fillna(0), atol=0.005)
