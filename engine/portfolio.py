#This file builds the Trend-Filtered Risk Parity portfolio.
#
#The pipeline goes through each of these steps in order, with one function per step:
#   1. prices -> covariance matrix Σ    (weekly_cov: one year of weekly returns, with Ledoit-Wolf shrunk correlations)
#   2. prices -> trend scores           (trend_scores: each fund gets 0, 1/2 or 1 from its 6 and 12 month returns)
#   3. trend scores -> risk budgets     (risk_budgets: 25% of the risk per group, split by trend score)
#   4. budgets -> weights               (budget_weights: each fund's share of the risk equals its budget, weights sum to 1)
#   5. weight caps                      (capped_budget_weights: a maximum weight for each fund)
#   6. volatility cap                   (build: hold cash if the estimated volatility is above 5%)
#
#Notation: w = the weights (fractions of the portfolio's money), Σ = the annualised covariance matrix,
#the portfolio variance is V = w'Σw and the portfolio volatility is σ = sqrt(V).
#The risk contribution of fund i is RC_i = w_i (Σw)_i. These add up to V, so RC_i / V is
#"the share of the portfolio's risk that comes from fund i".
#
#The portfolio is fully invested with no borrowing, so the weights sum to 1 and the volatility is just an output,
#sqrt(w'Σw), unless it is above the volatility cap. In that case every weight is scaled down by the same factor
#k = vol_cap / estimated vol and the rest is held in cash. Scaling every weight by k keeps each fund's share of the
#risk (and so the 25% per group) the same, and only lowers the total risk.
#
#All the functions take a DataFrame of GBP total-return prices (index = dates, columns = universe keys).

#dataclass makes it easy to store all of the strategy's settings in one place
from dataclasses import dataclass, field

#numpy and pandas for the maths and data handling
import numpy as np
import pandas as pd

#minimize is SciPy's optimiser, used to solve for the weights
from scipy.optimize import minimize

#scikit-learn's Ledoit-Wolf estimator, used to shrink the correlation matrix
from sklearn.covariance import LedoitWolf

#The four economic groups defined in universe.py
from universe import GROUPS


#This class stores every setting of the strategy, so they can all be changed in one place
@dataclass
class Params:

    #Number of weeks of returns used to estimate the covariance matrix
    cov_weeks: int = 52

    #The two trend horizons in trading days (about 6 months and 12 months)
    trend_short: int = 126
    trend_long: int = 252

    #The dead-band: a horizon's trend signal only flips once its return moves beyond +/-1%
    trend_band: float = 0.01

    #Number of Fridays replayed to rebuild the dead-band's state
    trend_history_weeks: int = 60

    #The maximum weight for each ETF...
    asset_cap: float = 0.25

    #...except the broad, low-volatility bond index funds. At 25% these could not carry their risk budget
    #(funds with 2-5% volatility need big weights to matter), and relying on one diversified gilt or
    #investment-grade fund is not much dependence on a single instrument.
    cap_overrides: dict = field(default_factory=lambda: {"GILTS05": 0.40, "CORP": 0.40})

    #The volatility cap (None turns it off). The estimated volatility is the higher of the 1-year estimate and a fast
    #20-day estimate, so a sudden spike in volatility cuts the portfolio's exposure within days rather than months.
    vol_cap: float | None = 0.05

    #Half-life in days of the fast volatility estimate: the weight on each day's return halves every 20 days
    fast_halflife: int = 20

    #This method returns the weight cap for each fund in the list
    def caps(self, assets):
        return np.array([self.cap_overrides.get(a, self.asset_cap) for a in assets])


#=====================================================================================================================
#Step 1: The covariance matrix
#=====================================================================================================================

#This function estimates the annualised covariance matrix of weekly log returns, as Σ = D C D,
#where D is a diagonal matrix of the funds' volatilities and C is their correlation matrix.
def weekly_cov(px, weeks):

    #First I take Friday closes and work out the weekly log returns over the lookback period
    weekly_returns = np.log(px.resample("W-FRI").last()).diff().dropna(how="all").tail(weeks)

    #Funds with less than 80% of the lookback period's data are dropped, and any remaining gaps are set to 0
    weekly_returns = weekly_returns.dropna(axis=1, thresh=int(0.8 * weeks)).fillna(0.0)
    vols = weekly_returns.std(ddof=1)

    #Now the correlations are Ledoit-Wolf shrunk: C* = (1-δ) C_sample + δ I, with δ chosen to minimise the expected error.
    #I shrink the correlations rather than the raw covariance so each fund keeps its own volatility, since sklearn's
    #default target would pull every variance towards the average and inflate the low-volatility bond funds.
    corr = LedoitWolf(assume_centered=False).fit((weekly_returns / vols).values).covariance_

    #Rescaling so the diagonal is exactly 1 again, making it a proper correlation matrix
    d = np.sqrt(np.diag(corr))
    corr = corr / np.outer(d, d)

    #Finally converting back to a covariance matrix and annualising it (52 weeks a year)
    cov = corr * np.outer(vols, vols) * 52
    return pd.DataFrame(cov, index=weekly_returns.columns, columns=weekly_returns.columns)


#This function gives the fast covariance estimate: the annualised covariance of daily log returns, exponentially
#weighted so that a day's weight halves every 'halflife' days. This reacts within days when markets turn volatile.
def fast_cov(px, halflife, cols):
    daily_returns = np.log(px[cols]).diff().dropna()
    return daily_returns.ewm(halflife=halflife).cov().iloc[-len(cols):].droplevel(0) * 252


#=====================================================================================================================
#Step 2: The trend filter
#=====================================================================================================================

#This function returns each fund's return over the short (6 month) and long (12 month) horizons
def _horizon_returns(px, p):
    last = px.iloc[-1]
    return last / px.iloc[-1 - p.trend_short] - 1, last / px.iloc[-1 - p.trend_long] - 1


#This function gives each fund a trend score: s_i = 0.5 * [1(6m trend up) + 1(12m trend up)], so either 0, 0.5 or 1.
#This is a form of time-series momentum.
#
#The scores are only worked out on Friday closes, so the signal does not jitter between the weekly rebalances.
#Each horizon has a dead-band b = p.trend_band, so that it is:
#   up   if its return is above +b
#   down if its return is below -b
#   otherwise unchanged from the previous Friday
#The state is rebuilt by replaying the last p.trend_history_weeks Fridays, so the function does not need to store
#anything between runs and gives the same answer whenever it is run.
def trend_scores(px, p):
    px = px.ffill()

    #Finding the Fridays to replay (each needs a full 12 months of prices before it)
    fridays = [d for d in px.resample("W-FRI").last().index if d <= px.index[-1]]
    dates = [d for d in fridays[-p.trend_history_weeks:] if len(px.loc[:d]) > p.trend_long + 1]
    if not dates:
        dates = [px.index[-1]]

    up6 = up12 = None
    b = p.trend_band

    #Now looping through each Friday in order, updating whether each horizon is trending up
    for d in dates:
        r6, r12 = _horizon_returns(px.loc[:d], p)

        #On the first Friday there is no previous state, so the trend is simply whether the return is positive
        if up6 is None:
            up6, up12 = r6 > 0, r12 > 0

        #After that, a horizon only changes direction once its return has moved outside the dead-band
        else:
            up6 = pd.Series(np.where(r6 > b, True, np.where(r6 < -b, False, up6)), index=r6.index)
            up12 = pd.Series(np.where(r12 > b, True, np.where(r12 < -b, False, up12)), index=r12.index)

    #Each horizon trending up is worth half a point
    return 0.5 * (up6.astype(float) + up12.astype(float))


#=====================================================================================================================
#Step 3: The risk budgets
#=====================================================================================================================

#This function sets each fund's risk budget: its target share of the portfolio's risk (b_i >= 0 and they sum to 1).
#
#   b_i = (1/G) * s_i / (sum of s_j over the funds j in the same group)
#   where G is the number of groups (equity, rates, credit and real assets), so each group gets 25% of the risk,
#   and s_i is the trend score, which splits the group's share between its funds.
#
#A group keeps its full 1/G as long as ANY of its funds is trending up, as a fund that is trending down hands its share
#to the other funds in its group, not to other groups. Only when every fund in a group is off does the group's risk go
#to the rest of the portfolio (through the final division by the sum of the budgets).
def risk_budgets(assets, scores):
    assets = list(assets)
    s = scores.reindex(assets).fillna(0.0)
    budgets = pd.Series(0.0, index=assets)

    #Keeping only the groups that have at least one fund available
    groups = {g: [a for a in members if a in assets] for g, members in GROUPS.items()}
    groups = {g: m for g, m in groups.items() if m}

    #Now splitting each group's 1/G of the risk between its funds in proportion to their trend scores
    for members in groups.values():
        total_score = s[members].sum()
        if total_score > 0:
            budgets[members] = (1 / len(groups)) * s[members] / total_score

    #Rescaling so the budgets add up to 1 (this only changes anything if a whole group is switched off)
    if budgets.sum() > 0:
        return budgets / budgets.sum()
    return budgets


#=====================================================================================================================
#Step 4: The weights
#=====================================================================================================================

#This function finds the long-only weights where each fund's share of the risk equals its budget:
#w_i (Σw)_i / w'Σw = b_i.
#
#This is solved as the convex problem from Spinu (2013):
#   minimise  ½ y'Σy - Σ_i b_i log(y_i),   with y > 0
#The first-order condition is (Σy)_i = b_i / y_i, so y_i (Σy)_i = b_i, meaning each risk contribution is exactly
#proportional to its budget. The objective is strictly convex, so there is only one solution and the optimiser finds it.
#Then w = y / sum(y) rescales the weights to add up to 1 (which does not change the risk *shares*).
#Funds with a budget of 0 are left with zero weight.
def budget_weights(cov, budgets):
    live = budgets[budgets > 0].index

    #If every trend is off then the whole portfolio is held in cash
    if len(live) == 0:
        return pd.Series(0.0, index=cov.index)

    S = cov.loc[live, live].values
    b = budgets[live].values

    #The objective function to minimise
    def objective(y):
        return 0.5 * y @ S @ y - b @ np.log(y)

    #And its gradient, which helps the optimiser converge quickly
    def gradient(y):
        return S @ y - b / y

    #Starting guess: each fund's budget scaled by its volatility
    y0 = np.sqrt(b) / np.sqrt(np.diag(S))
    result = minimize(objective, y0, jac=gradient, bounds=[(1e-10, None)] * len(b), method="L-BFGS-B")

    #Rescaling the solution so the weights add up to 1
    weights = pd.Series(0.0, index=cov.index)
    weights[live] = result.x / result.x.sum()
    return weights


#This function is used when a fund's weight is over its cap, as the exact budgets are then impossible.
#Instead it finds the weights that come as close as possible:
#
#   minimise  Σ_i (RC_i/V - b_i)²  +  λ (σ / σ_uncapped - 1)²
#   such that 0 <= w_i <= cap, and Σ w_i <= 1
#
#The first term keeps each risk share near its budget, and the second (λ = vol_penalty) keeps the volatility of the
#uncapped portfolio. I found that simply clipping the capped fund instead dumped its risk onto whichever fund was
#largest. (The caps did not bind in the final competition portfolio.)
def capped_budget_weights(S, budgets, vol, cap, x0, vol_penalty=50.0):
    n = len(budgets)
    live = budgets > 1e-12

    #The objective function measuring how far the risk shares are from their budgets
    def objective(x):
        v = x @ S @ x
        if v <= 0:
            return 1e3
        shares = x * (S @ x) / v
        return float(((shares - budgets)[live] ** 2).sum() + vol_penalty * (np.sqrt(v) / vol - 1) ** 2)

    #Each fund's weight must be between 0 and its cap (funds with no budget are fixed at 0)
    bounds = []
    for i in range(n):
        if live[i]:
            bounds.append((0.0, cap[i]))
        else:
            bounds.append((0.0, 0.0))

    #The weights can add up to at most 1 (no borrowing)
    def total_at_most_one(x):
        return 1.0 - x.sum()
    constraints = [{"type": "ineq", "fun": total_at_most_one}]

    #Starting from the uncapped weights, clipped to the caps
    x0 = np.where(live, np.maximum(np.minimum(x0, cap), 1e-4), 0.0)
    result = minimize(objective, x0, method="SLSQP", bounds=bounds, constraints=constraints,
                      options={"maxiter": 500, "ftol": 1e-12})
    return np.clip(result.x, 0.0, cap)


#=====================================================================================================================
#Step 5: Reporting
#=====================================================================================================================

#This function works out each fund's share of the portfolio's risk, RC_i / V = w_i (Σw)_i / w'Σw (these add up to 1)
def risk_contributions(w, cov):
    w = w.reindex(cov.index).fillna(0.0)
    rc = w.values * (cov.values @ w.values)
    if rc.sum() > 0:
        return pd.Series(rc / rc.sum(), index=cov.index)
    return pd.Series(rc, index=cov.index)


#=====================================================================================================================
#The full pipeline
#=====================================================================================================================

#This function runs the whole pipeline and returns a table with one row per fund: its group, trend score, risk budget,
#weight, achieved share of risk and volatility, plus a CASH row for anything left uninvested.
#It also stores the 1-year and fast volatility estimates, the share invested after the volatility cap,
#and whether a weight cap was binding (in the table's attrs).
def build(px, p=Params()):

    #Only funds with at least a year of prices can be used
    px = px.dropna(axis=1, thresh=p.trend_long + 1)

    #Running steps 1 to 4: these weights add up to 1, so the portfolio is fully invested with no borrowing
    cov = weekly_cov(px, p.cov_weeks)
    s = trend_scores(px[cov.index], p)
    b = risk_budgets(cov.index, s)
    w = budget_weights(cov, b)

    #Step 5: if any fund is over its cap, re-solve for the closest weights that respect the caps
    caps = p.caps(cov.index)
    capped = bool((w.values > caps + 1e-9).any())
    if capped:
        vol = float(np.sqrt(w @ cov.values @ w))
        w = pd.Series(capped_budget_weights(cov.values, b.values, vol, caps, x0=w.values), index=cov.index)

    #Step 6: the volatility cap. I estimate the volatility two ways and take the higher one,
    #then scale everything down into cash if this is above the cap.
    vol_1y = float(np.sqrt(w @ cov.values @ w))
    fc = fast_cov(px, p.fast_halflife, list(cov.index)).loc[cov.index, cov.index]
    vol_fast = float(np.sqrt(w @ fc.values @ w))
    est = max(vol_1y, vol_fast)
    if p.vol_cap and est > 0:
        k = min(1.0, p.vol_cap / est)
    else:
        k = 1.0
    w = w * k

    #Now putting all of the results together into one table
    group_of = {a: g for g, members in GROUPS.items() for a in members}
    out = pd.DataFrame({
        "group": [group_of.get(a, "Other") for a in cov.index],
        "trend": s,
        "budget": b,
        "weight": w,
        "risk_contrib": risk_contributions(w, cov),
        "asset_vol": np.sqrt(np.diag(cov)),
    }, index=cov.index)
    out.loc["CASH", "weight"] = 1.0 - w.sum()
    out.attrs.update(
        ex_ante_vol=float(np.sqrt(w @ cov.values @ w)),
        fast_vol=float(np.sqrt(w @ fc.values @ w)),
        invested=k,
        capped=capped,
    )
    return out


#Running this file directly prints the current target portfolio
if __name__ == "__main__":
    from pathlib import Path
    px = pd.read_csv(Path(__file__).resolve().parents[1] / "data/prices/prices_gbp.csv",
                     index_col=0, parse_dates=True)
    t = build(px)
    print(f"volatility {t.attrs['ex_ante_vol']:.2%} (20-day {t.attrs['fast_vol']:.2%}), "
          f"invested {t.attrs['invested']:.0%}, weight cap bound={t.attrs['capped']}")
    print(t.round(3).to_string())
