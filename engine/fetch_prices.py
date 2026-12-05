#This file downloads the daily total-return closing prices for every fund in the universe and converts them into GBP.
#
#Usage:  py engine/fetch_prices.py [start_date]
#Writes: data/prices/prices_gbp.csv (one column per universe key, as a GBP total-return index)

#sys lets me read the optional start date from the command line, and Path handles the file locations
import sys
from pathlib import Path

#numpy and pandas for the data handling
import numpy as np
import pandas as pd

#yfinance downloads the prices from Yahoo Finance
import yfinance as yf

#Making sure the other engine files can be imported, then importing the fund list and the exchange rate ticker
sys.path.insert(0, str(Path(__file__).parent))
from universe import UNIVERSE, FX_TICKER

#The project's root folder and the file the prices are saved to
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "prices" / "prices_gbp.csv"


#LSE quotes on Yahoo occasionally flip between pounds (GBP) and pence (GBp, which is x100) for a day.
#This function finds these jumps and rescales the rest of the series to undo them.
def fix_unit_glitches(s):
    r = s / s.shift(1)

    #A day-on-day move of more than x50 (or less than x0.02) can only be a units glitch
    bad = (r > 50) | (r < 0.02)

    #Fixing the first glitch, then checking again until none are left
    while bad.any():
        i = bad.idxmax()
        if r[i] > 1:
            s.loc[i:] = s.loc[i:] / 100
        else:
            s.loc[i:] = s.loc[i:] / 0.01
        r = s / s.shift(1)
        bad = (r > 50) | (r < 0.02)
    return s


#This function prints Yahoo's name for each fund next to mine, as a check that each ticker is the right fund.
#I added this because ISIN lookups on Yahoo can resolve to the wrong fund
#(IE00BFMXYP42 came back as VUKG = Vanguard FTSE 100, not the gilt fund).
def check_names():
    for key, (tkr, _ccy, _isin, name, _cls) in UNIVERSE.items():
        try:
            yname = yf.Ticker(tkr).info.get("longName")

        #A network hiccup should not stop the download, so the error is just printed instead
        except Exception as e:
            yname = f"<lookup failed: {e}>"
        print(f"  {key:8s} {tkr:8s} ours: {name:42s} yahoo: {yname}")


#This is the main function, which downloads, cleans and saves the prices
def main(start="2021-01-01"):
    print("ticker check:")
    check_names()

    #Downloading the adjusted closes (which include dividends) for every fund and the exchange rate in one batch
    tickers = [v[0] for v in UNIVERSE.values()] + [FX_TICKER]
    raw = yf.download(tickers, start=start, auto_adjust=True, progress=False)["Close"]

    #Yahoo sometimes returns nothing for one ticker in a batch (this happened to VGVA.L on 11 Nov 2026),
    #so any ticker that came back empty is downloaded again on its own
    for tkr in tickers:
        if tkr not in raw or raw[tkr].dropna().empty:
            one = yf.download(tkr, start=start, auto_adjust=True, progress=False)["Close"]
            if not one.empty:
                raw[tkr] = one.squeeze()
            else:
                raw[tkr] = np.nan
    fx = raw[FX_TICKER].ffill()

    #Loading the previously saved prices, in case a fund's download fails completely
    if OUT.exists():
        previous = pd.read_csv(OUT, index_col=0, parse_dates=True)
    else:
        previous = pd.DataFrame()

    #Now cleaning each fund's prices and converting any USD funds into GBP
    cols = {}
    for key, (tkr, ccy, *_rest) in UNIVERSE.items():
        s = raw[tkr].dropna()

        #If there is still no data, I keep the last good series rather than saving an empty column
        if s.empty:
            print(f"WARNING {key} ({tkr}): no data from Yahoo; keeping previously saved prices")
            if key in previous:
                cols[key] = previous[key]
            else:
                cols[key] = s
            continue
        s = fix_unit_glitches(s.copy())
        if ccy == "USD":
            s = s / fx.reindex(s.index).ffill()
        cols[key] = s
    px = pd.DataFrame(cols).dropna(how="all").ffill()

    #Saving the prices to the csv file
    OUT.parent.mkdir(parents=True, exist_ok=True)
    px.to_csv(OUT, float_format="%.6f")

    #Finally printing some checks: the date range, when each fund's data starts and each fund's recent volatility
    rets = np.log(px).diff()
    print(f"saved {OUT.relative_to(ROOT)}: {px.index[0].date()} -> {px.index[-1].date()}, {len(px)} rows")
    print("first valid date per asset:")
    print(px.apply(lambda c: c.first_valid_index().date()).to_string())
    print("annualised vol (last 1y, daily log returns):")
    print((rets.tail(252).std() * np.sqrt(252)).round(3).to_string())
    return px


if __name__ == "__main__":
    main(*sys.argv[1:])
