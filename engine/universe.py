#This file defines the investable universe: the ten ETFs the strategy can hold and the economic group each belongs to.
#The Yahoo tickers are the LSE listings of the same ISINs that the competition platform trades.
#'ccy' is the platform's quote currency (any USD lines are later converted into GBP).

#Each fund is stored as: key: (Yahoo ticker, currency, ISIN, name, asset class)
UNIVERSE = {
    "WORLD_H": ("IGWD.L", "GBP", "IE00B42YS929", "iShares MSCI World GBP Hedged (Acc)",      "Global equity"),
    "FTSE100": ("CUKX.L", "GBP", "IE00B53HP851", "iShares Core FTSE 100 (Acc)",              "UK equity"),
    "EUXUK_H": ("EUXS.L", "GBP", "IE00BVDPJP67", "iShares MSCI Europe ex-UK GBP Hedged",     "European equity"),
    "EM":      ("EIMI.L", "USD", "IE00BKM4GZ66", "iShares Core MSCI EM IMI (Acc)",           "EM equity"),
    "GILTS":   ("VGVA.L", "GBP", "IE00BH04GW44", "Vanguard U.K. Gilt (Acc)",                 "Gilts"),
    "GILTS05": ("IGL5.L", "GBP", "IE000RCMNFR9", "iShares UK Gilts 0-5yr (Acc)",             "Short gilts"),
    "LINKERS": ("INXG.L", "GBP", "IE00B1FZSD53", "iShares GBP Index-Linked Gilts",           "Inflation-linked"),
    "CORP":    ("SLXX.L", "GBP", "IE00B00FV011", "iShares Core GBP Corp Bond",               "IG credit"),
    "GOLD":    ("IGLN.L", "USD", "IE00B4ND3602", "iShares Physical Gold ETC",                "Gold"),
    "COMMOD":  ("ICOM.L", "USD", "IE00BDFL4P12", "iShares Diversified Commodity Swap",       "Commodities"),
}

#These are the four economic risk groups used for the risk budgeting hierarchy.
#Risk is first split equally across the groups, and then across the funds within each group.
#I grouped the funds by what actually drives them (growth, interest rates, credit spreads and real assets),
#rather than by statistical clustering, so that the groups stay stable from week to week.
GROUPS = {
    "Equity":      ["WORLD_H", "FTSE100", "EUXUK_H", "EM"],
    "Rates":       ["GILTS", "GILTS05", "LINKERS"],
    "Credit":      ["CORP"],
    "Real assets": ["GOLD", "COMMOD"],
}

#Yahoo's ticker for the exchange rate, given as USD per GBP
FX_TICKER = "GBPUSD=X"
