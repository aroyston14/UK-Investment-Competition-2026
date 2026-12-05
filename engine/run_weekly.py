#This file runs the weekly process: prices -> target weights -> proposed trades.
#
#Usage:  py engine/run_weekly.py
#Reads:  data/prices/prices_gbp.csv and the latest data/holdings/holdings_*.csv
#Writes: output/targets_<date>.csv and output/orders_proposed_<date>.csv
#
#The orders file is only a proposal for me to place by hand on the platform. Nothing in here trades.

#sys and Path are used to find the other engine files and the data folders
import sys
from pathlib import Path

#numpy and pandas for the data handling
import numpy as np
import pandas as pd

#Making sure the other engine files can be imported, then importing the strategy and the fund list
sys.path.insert(0, str(Path(__file__).parent))
from portfolio import Params, build
from universe import UNIVERSE

#The project's root folder
ROOT = Path(__file__).resolve().parents[1]

#Any trade smaller than 0.5% of the portfolio is skipped
MIN_TRADE = 0.005

#A fallback USD to GBP exchange rate, which is overwritten using the holdings file whenever a USD fund is held
USD_GBP = 0.752

#This dictionary maps the platform's display names (from its holdings page) to my universe keys
NAME_TO_KEY = {
    "iShares MSCI World GBP Hedged ETF Acc": "WORLD_H",
    "iShares Core FTSE 100 ETF GBP Acc": "FTSE100",
    "iShares MSCI Europe ex-UK GBPH ETF Dist": "EUXUK_H",
    "iShares Core MSCI EM IMI ETF USD Acc": "EM",
    "iShares UK Gilts 0-5yr ETF GBP Acc": "GILTS05",
    "iShares Core GBP Corp Bond ETF GBP Dist": "CORP",
    "iShares Core £ Corp Bond ETF GBP Dist": "CORP",
    "iShares £ Index-Linked Gilts ETF GBP Dist": "LINKERS",
    "Vanguard U.K. Gilt ETF GBP Acc": "GILTS",
    "iShares Physical Gold ETC": "GOLD",
    "iShares Diversified Commodity Swap ETF": "COMMOD",
    "Royal London Short Term Money Mkt X Acc": "CASH",

    #Settled sale proceeds that have not been reinvested yet
    "Cash": "UNINVESTED",
}


#This function gets a fund's last unadjusted LSE closing price in the platform's quote currency.
#It is only needed for funds I do not hold yet (Yahoo quotes some of these in pence, so these are converted to pounds).
def last_raw_close(key):
    try:
        import yfinance as yf
        tk = yf.Ticker(UNIVERSE[key][0])
        px = float(tk.history(period="5d", auto_adjust=False)["Close"].dropna().iloc[-1])
        if tk.info.get("currency") == "GBp":
            return px / 100.0
        return px

    #If the download fails the price is left blank and I read it off the order screen instead
    except Exception:
        return np.nan


#This function loads the most recent holdings snapshot and labels each line with its universe key
def load_holdings():
    f = sorted((ROOT / "data" / "holdings").glob("holdings_*.csv"))[-1]
    h = pd.read_csv(f)
    h["key"] = h["name"].map(NAME_TO_KEY)

    #Warning me if the platform has a name I have not mapped yet
    if h["key"].isna().any():
        print("WARNING unmapped holdings:", h.loc[h.key.isna(), "name"].tolist())
    return h


#This is the main function, which works out the target portfolio and the trades needed to reach it
def main():
    today = pd.Timestamp.today().normalize().date()
    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)

    #Step 1: working out the target weights and saving them
    px = pd.read_csv(ROOT / "data/prices/prices_gbp.csv", index_col=0, parse_dates=True)
    t = build(px, Params())
    print(f"targets: {t.attrs['invested']:.0%} invested (5% volatility cap), volatility "
          f"{t.attrs['ex_ante_vol']:.2%} (20-day estimate {t.attrs['fast_vol']:.2%}), "
          f"prices to {px.index[-1].date()}")
    print(t[["group", "trend", "budget", "weight", "risk_contrib"]].round(3).to_string())
    t.to_csv(out_dir / f"targets_{today}.csv")

    #Step 2: comparing the targets with my current holdings to find the trades
    h = load_holdings()

    #The portfolio's total value comes from the GBP lines and their platform weights. The USD lines are then valued
    #using the platform's own weights, which also gives me the platform's USD to GBP exchange rate.
    gbp = h[h.currency.eq("GBP")]
    usd = h[h.currency.eq("USD")]
    total_gbp = gbp.value_ccy.sum() / (gbp.weight_pct.sum() / 100)
    h["value_gbp"] = h.weight_pct / 100 * total_gbp
    if len(usd):
        fx_usd_gbp = h.loc[usd.index, "value_gbp"].sum() / usd.value_ccy.sum()
    else:
        fx_usd_gbp = USD_GBP

    #The current and target amount of money in each fund
    cur = h.groupby("key")["value_gbp"].sum()
    tgt = t["weight"].fillna(0.0) * total_gbp

    #Now going through every fund and proposing a trade if it is far enough from its target
    rows = []
    for key in sorted(set(tgt.index) | set(cur.index)):

        #The money-market fund and uninvested cash are dealt with separately below
        if key in ("CASH", "UNINVESTED"):
            continue
        delta = float(tgt.get(key, 0.0) - cur.get(key, 0.0))

        #Skipping any trade smaller than 0.5% of the portfolio
        if abs(delta) < MIN_TRADE * total_gbp:
            continue

        #Finding the fund's price: from the holdings file if I hold it, otherwise from the latest LSE close
        #(the platform prices off the same official close)
        line = h[h.key.eq(key)]
        if len(line):
            price, ccy = float(line.price.iloc[0]), line.currency.iloc[0]
        else:
            ccy, price = UNIVERSE[key][1], last_raw_close(key)
        if ccy == "USD":
            px_gbp = price * fx_usd_gbp
        else:
            px_gbp = price * 1.0

        #Working out the approximate number of units (a missing price is NaN, and NaN is not equal to itself)
        if px_gbp == px_gbp:
            units = int(round(abs(delta) / px_gbp))
        else:
            units = "read price on order screen"
        if price == price:
            price_text = f"{ccy} {price:.2f}"
        else:
            price_text = ccy

        #Adding the proposed trade to the list
        if delta > 0:
            side = "BUY"
        else:
            side = "SELL"
        rows.append({
            "key": key, "name": UNIVERSE[key][3], "side": side,
            "gbp_amount": round(abs(delta), 0),
            "units_approx": units,
            "price_ccy": price_text,
            "target_w": round(float(t["weight"].get(key, 0.0)), 4),
            "current_w": round(float(cur.get(key, 0.0) / total_gbp), 4),
        })

    #The money-market fund pays for the buys (or absorbs the sells), so it gets one line for its net change
    mmf = h[h.key.eq("CASH")]
    if len(mmf):
        mmf_target = max(float(t.loc["CASH", "weight"]), 0.0) * total_gbp
        delta = mmf_target - float(mmf.value_gbp.sum())
        if abs(delta) >= MIN_TRADE * total_gbp:
            price = float(mmf.price.iloc[0])
            if delta > 0:
                side = "BUY"
            else:
                side = "SELL"
            rows.insert(0, {
                "key": "CASH", "name": mmf.name.iloc[0], "side": side,
                "gbp_amount": round(abs(delta), 0), "units_approx": int(round(abs(delta) / price)),
                "price_ccy": f"GBP {price:.4f}", "target_w": round(mmf_target / total_gbp, 4),
                "current_w": round(float(mmf.value_gbp.sum()) / total_gbp, 4),
            })
    orders = pd.DataFrame(rows)

    #Checking the sells (plus any uninvested cash) cover the buys
    if len(orders):
        buys = orders.loc[orders.side.eq("BUY"), "gbp_amount"].sum()
        sells = orders.loc[orders.side.eq("SELL"), "gbp_amount"].sum()
        idle = float(cur.get("UNINVESTED", 0.0))
        print(f"funding: buys £{buys:,.0f} vs sells £{sells:,.0f} + uninvested cash £{idle:,.0f} "
              f"-> left over £{sells + idle - buys:,.0f}")

    #Finally printing the proposed trades for me to place, and saving them
    cash_after = 1 - t["weight"].drop("CASH").sum()
    print(f"\nportfolio value ~GBP {total_gbp:,.0f}; USD->GBP {fx_usd_gbp:.4f}; "
          f"money-market fund after trades ~{cash_after:.1%}")
    print("PROPOSED trades (for you to place; nothing has been sent):")
    if len(orders):
        print(orders.to_string(index=False))
    else:
        print("  none above the 0.5% threshold")
    orders.to_csv(out_dir / f"orders_proposed_{today}.csv", index=False)


if __name__ == "__main__":
    main()
