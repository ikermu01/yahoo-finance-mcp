"""Yahoo Finance MCP server: a minimal example with FastMCP + yfinance."""
import json
import time
from typing import Annotated, Literal

import yfinance as yf
from mcp.server.fastmcp import FastMCP
from pydantic import Field

# 1) Create the server. The name is what the client will see.
mcp = FastMCP("mi-yahoo-finance")

TICKER_DESC = (
    "Yahoo Finance symbol. US without suffix (AAPL, MNST); other markets with a suffix: "
    "SAN.MC (Madrid), BMW.DE (Frankfurt), AIR.PA (Paris), VOD.L (London)"
)

# 2) Helpers: normalize the ticker and a simple 30 s cache.
_cache: dict[str, tuple[float, str]] = {}
TTL = 30


def normalize(ticker: str) -> str:
    t = ticker.strip().upper()
    if not t or len(t) > 15:
        raise ValueError("Invalid ticker")
    return t.replace(".", "-") if t.count(".") == 1 and len(t.split(".")[1]) == 1 else t


def cached(key: str, fn) -> str:
    now = time.time()
    if key in _cache and now - _cache[key][0] < TTL:
        return _cache[key][1]
    value = fn()
    _cache[key] = (now, value)
    return value


def err(msg: str) -> str:
    # Errors are returned as text: the model reads them and can react.
    return json.dumps({"error": msg})


# 3) Tools: each function with types + docstring = one tool for the model.
@mcp.tool()
def get_price(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
) -> str:
    """Current quote of a stock, ETF or index, with its currency and the
    percentage change versus the previous close. Use it for quick "how much is X
    worth right now" questions; for price series use get_history.
    Returns JSON: {"ticker", "price", "currency", "change_pct"} (change_pct in %,
    e.g. 0.63 = +0.63 %). Data may be delayed relative to the market. The change
    is computed against the previous regular close (same as Yahoo's website)."""
    try:
        t = normalize(ticker)

        def fetch():
            fi = yf.Ticker(t).fast_info
            # NOTE: fi["previous_close"] comes from a dividend-adjusted history and doesn't
            # match the real close; regular_market_previous_close is the one Yahoo shows.
            last = fi["last_price"]
            prev = fi["regular_market_previous_close"] or fi["previous_close"]
            return json.dumps({
                "ticker": t,
                "price": round(last, 4),
                "currency": fi["currency"],
                "change_pct": round((last - prev) / prev * 100, 2),
            })

        return cached(f"price:{t}", fetch)
    except Exception as e:
        return err(f"{ticker}: {e}")


@mcp.tool()
def get_history(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
    period: Annotated[
        Literal["5d", "1mo", "3mo", "6mo", "1y", "5y", "max"],
        Field(description="Time window back from today (5d = 5 days, 1mo = 1 month, "
                          "1y = 1 year, max = full history)"),
    ] = "1mo",
    interval: Annotated[
        Literal["1d", "1wk", "1mo"],
        Field(description="Size of each candle: 1d = daily, 1wk = weekly, 1mo = monthly"),
    ] = "1d",
) -> str:
    """OHLCV price history (open, high, low, close and volume) of a stock.
    Use it to see performance, returns over a period or highs/lows; for the current
    price use get_price. Match period and interval (e.g. period="1y", interval="1wk").
    Returns JSON {"YYYY-MM-DD": {"Open", "High", "Low", "Close", "Volume"}} with the oldest
    dates first. Prices in the trading currency."""
    try:
        t = normalize(ticker)
        df = yf.Ticker(t).history(period=period, interval=interval)
        if df.empty:
            return err(f"No data for {t}")
        df.index = df.index.strftime("%Y-%m-%d")
        return df[["Open", "High", "Low", "Close", "Volume"]].round(4).to_json(orient="index")
    except Exception as e:
        return err(f"{ticker}: {e}")


@mcp.tool()
def get_company_info(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
) -> str:
    """Company profile: name, sector, industry, business description,
    market cap, P/E, dividend yield and 52-week range. Use it for
    "what is / what does this company do". For valuation and margin analysis use
    get_fundamental_info.
    Returns JSON with: longName, sector, industry, marketCap, trailingPE,
    dividendYield (fraction, 0.02 = 2 %), fiftyTwoWeekHigh, fiftyTwoWeekLow and
    longBusinessSummary. Missing fields are null."""
    try:
        t = normalize(ticker)
        info = yf.Ticker(t).info
        keys = ["longName", "sector", "industry", "marketCap", "trailingPE",
                "dividendYield", "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "longBusinessSummary"]
        return json.dumps({k: info.get(k) for k in keys})
    except Exception as e:
        return err(f"{ticker}: {e}")


def _pick(info: dict, mapping: dict[str, str]) -> dict:
    """Renames yfinance keys to readable labels (None if there is no data)."""
    return {label: info.get(key) for label, key in mapping.items()}


def _date(ts) -> str | None:
    return time.strftime("%Y-%m-%d", time.gmtime(ts)) if isinstance(ts, (int, float)) else None


@mcp.tool()
def get_fundamental_info(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
) -> str:
    """Current valuation and financial highlights (trailing 12 months): valuation
    measures (market cap, enterprise value, P/E, forward P/E, price/sales,
    EV/revenue, EV/EBITDA, PEG, price/book) and highlights (margins, ROA, ROE,
    revenue, EBITDA, net income, EPS, cash, debt, cash flow).
    Use it to judge whether a stock is expensive or cheap and how profitable it is. It is a
    current snapshot: for several years or quarters use get_cash_flow and get_general_balance.
    Returns JSON with "valuation_measures" and "financial_highlights" (grouped into
    profitability, management_effectiveness, income_statement, balance_sheet, cash_flow).
    Amounts in currency UNITS (not thousands); ratios as multiples; margins, returns
    and growth as fractions (0.25 = 25 %). Missing fields = null.
    WARNING: the data comes from the yfinance library (Ticker.info fields), not the website.
    Ratios (P/E, forward P/E, PEG, price/sales, price/book, EV/EBITDA)
    may differ from those on Yahoo's Statistics tab (by ~1 % to
    ~12 %), because the website uses other denominators (normalized EPS, a different quarter, etc.).
    Here each ratio is consistent with the amounts in the same result. If the user compares
    with the website, warn them about this possible difference."""
    try:
        t = normalize(ticker)

        def fetch():
            info = yf.Ticker(t).info
            if not info or "quoteType" not in info:
                return err(f"No data for {t}")
            # The PEG (5-year expected) shown on Yahoo's website = pegRatio. trailingPegRatio
            # comes from a lagged series (previous close date) and is out of date.
            info["_peg"] = info.get("pegRatio") if info.get("pegRatio") is not None else info.get("trailingPegRatio")
            return json.dumps({
                "ticker": t,
                "name": info.get("longName"),
                "currency": info.get("currency"),
                "financial_currency": info.get("financialCurrency"),
                "valuation_measures": _pick(info, {
                    "market_cap": "marketCap",
                    "enterprise_value": "enterpriseValue",
                    "trailing_pe": "trailingPE",
                    "forward_pe": "forwardPE",
                    "price_to_sales_ttm": "priceToSalesTrailing12Months",
                    "enterprise_value_to_revenue": "enterpriseToRevenue",
                    "enterprise_value_to_ebitda": "enterpriseToEbitda",
                    "peg_ratio": "_peg",
                    "price_to_book": "priceToBook",
                }),
                "financial_highlights": {
                    "fiscal_year": {
                        "fiscal_year_ends": _date(info.get("lastFiscalYearEnd")),
                        "most_recent_quarter": _date(info.get("mostRecentQuarter")),
                    },
                    "profitability": _pick(info, {
                        "profit_margin": "profitMargins",
                        "operating_margin_ttm": "operatingMargins",
                        "gross_margin": "grossMargins",
                    }),
                    "management_effectiveness": _pick(info, {
                        "return_on_assets_ttm": "returnOnAssets",
                        "return_on_equity_ttm": "returnOnEquity",
                    }),
                    "income_statement": _pick(info, {
                        "revenue_ttm": "totalRevenue",
                        "revenue_per_share_ttm": "revenuePerShare",
                        "quarterly_revenue_growth_yoy": "revenueGrowth",
                        "gross_profit_ttm": "grossProfits",
                        "ebitda": "ebitda",
                        "net_income_to_common_ttm": "netIncomeToCommon",
                        "diluted_eps_ttm": "trailingEps",
                        "quarterly_earnings_growth_yoy": "earningsGrowth",
                    }),
                    "balance_sheet": _pick(info, {
                        "total_cash_mrq": "totalCash",
                        "total_cash_per_share_mrq": "totalCashPerShare",
                        "total_debt_mrq": "totalDebt",
                        "debt_to_equity_mrq": "debtToEquity",
                        "current_ratio_mrq": "currentRatio",
                        "book_value_per_share_mrq": "bookValue",
                    }),
                    "cash_flow": _pick(info, {
                        "operating_cash_flow_ttm": "operatingCashflow",
                        "levered_free_cash_flow_ttm": "freeCashflow",
                    }),
                },
            })

        return cached(f"fund:{t}", fetch)
    except Exception as e:
        return err(f"{ticker}: {e}")


# Summary rows of the cash flow statement (the ones Yahoo shows without expanding).
CASHFLOW_SUMMARY = [
    "OperatingCashFlow", "InvestingCashFlow", "FinancingCashFlow", "EndCashPosition",
    "IncomeTaxPaidSupplementalData", "InterestPaidSupplementalData", "CapitalExpenditure",
    "IssuanceOfCapitalStock", "IssuanceOfDebt", "RepaymentOfDebt",
    "RepurchaseOfCapitalStock", "FreeCashFlow",
]
CASHFLOW_FREQ = {"annual": "yearly", "quarterly": "quarterly", "ttm": "trailing"}


@mcp.tool()
def get_cash_flow(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
    frequency: Annotated[
        Literal["annual", "quarterly", "ttm"],
        Field(description="annual = fiscal years, quarterly = quarters, ttm = trailing 12 months"),
    ] = "annual",
    detail: Annotated[
        Literal["summary", "full"],
        Field(description="summary = main rows; full = full breakdown (about 60 rows)"),
    ] = "summary",
) -> str:
    """Cash flow statement of a company (Yahoo Finance Cash Flow tab):
    operating, investing and financing cash flow, capex, share buybacks,
    debt issuance/repayment, free cash flow, etc. Use it to analyze how much
    cash the company generates and what it spends it on, and how this evolves over several periods. For
    assets and debt use get_general_balance.
    Returns JSON {"ticker", "currency", "frequency", "cash_flow": {row: {period_end_date:
    amount}}} with the most recent dates first. Rows use Yahoo's English names
    (OperatingCashFlow, CapitalExpenditure, FreeCashFlow...). Amounts in UNITS of
    the "currency" currency (not thousands: 2,098,177,000 = 2,098 million). With frequency="ttm"
    there is only one date. Missing values = null.
    WARNING: annual data matches Yahoo's website, but the TTM may be more recent
    than the one the website shows (different operating cash flow, capex and buyback amounts), and
    FreeCashFlow here is operating cash flow minus capex, not the website's "free cash flow to the
    firm"."""
    try:
        t = normalize(ticker)

        def fetch():
            tk = yf.Ticker(t)
            df = tk.get_cashflow(freq=CASHFLOW_FREQ[frequency])
            if df is None or df.empty:
                return err(f"No cash flow data for {t}")
            df = df.sort_index(axis=1, ascending=False)
            if detail == "summary":
                df = df.loc[[r for r in CASHFLOW_SUMMARY if r in df.index]]
            data = {
                row: {c.strftime("%Y-%m-%d"): (None if v != v else float(v))
                      for c, v in df.loc[row].items()}
                for row in df.index
            }
            return json.dumps({
                "ticker": t,
                "currency": tk.fast_info.get("currency"),
                "frequency": frequency,
                "cash_flow": data,
            })

        return cached(f"cf:{t}:{frequency}:{detail}", fetch)
    except Exception as e:
        return err(f"{ticker}: {e}")


# Summary rows of the balance sheet (the ones Yahoo shows without expanding).
BALANCE_SUMMARY = [
    "TotalAssets", "TotalLiabilitiesNetMinorityInterest", "TotalEquityGrossMinorityInterest",
    "TotalCapitalization", "CommonStockEquity", "CapitalLeaseObligations",
    "NetTangibleAssets", "WorkingCapital", "InvestedCapital", "TangibleBookValue",
    "TotalDebt", "NetDebt", "ShareIssued", "OrdinarySharesNumber",
]


@mcp.tool()
def get_general_balance(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
    frequency: Annotated[
        Literal["annual", "quarterly"],
        Field(description="annual = fiscal year ends, quarterly = quarter ends"),
    ] = "annual",
    detail: Annotated[
        Literal["summary", "full"],
        Field(description="summary = main rows; full = full breakdown (assets, liabilities, equity)"),
    ] = "summary",
) -> str:
    """Balance sheet of a company (Yahoo Finance Balance Sheet tab): total assets,
    total liabilities, equity, total capitalization, working capital, total debt,
    net debt (only if the company reports it), shares issued, etc. With detail="full"
    it includes the full breakdown (cash, inventories, fixed assets, current and
    non-current debt...). Use it to assess solvency, leverage and financial structure.
    For cash generation use get_cash_flow.
    Returns JSON {"ticker", "currency", "frequency", "balance_sheet": {row: {period_end_date:
    amount}}} with the most recent dates first. Rows use Yahoo's English names
    (TotalAssets, TotalDebt, WorkingCapital...). Amounts in UNITS of the "currency" currency
    (not thousands). It is a snapshot at the period end date; there is no ttm version. Missing = null.
    WARNING: most rows match Yahoo's website, but InvestedCapital (here it doesn't
    include leases) and NetDebt (may be null or use a different criterion) may differ
    from the website. For net debt, compute TotalDebt minus cash if you need a reliable figure."""
    try:
        t = normalize(ticker)

        def fetch():
            tk = yf.Ticker(t)
            df = tk.get_balance_sheet(freq="yearly" if frequency == "annual" else "quarterly")
            if df is None or df.empty:
                return err(f"No balance sheet data for {t}")
            df = df.sort_index(axis=1, ascending=False)
            if detail == "summary":
                df = df.loc[[r for r in BALANCE_SUMMARY if r in df.index]]
            data = {
                row: {c.strftime("%Y-%m-%d"): (None if v != v else float(v))
                      for c, v in df.loc[row].items()}
                for row in df.index
            }
            return json.dumps({
                "ticker": t,
                "currency": tk.fast_info.get("currency"),
                "frequency": frequency,
                "balance_sheet": data,
            })

        return cached(f"bs:{t}:{frequency}:{detail}", fetch)
    except Exception as e:
        return err(f"{ticker}: {e}")


PERIOD_LABELS = {
    "0q": "current_quarter", "+1q": "next_quarter",
    "0y": "current_year", "+1y": "next_year", "LTG": "long_term_growth",
}


def _table(df) -> dict:
    """yfinance DataFrame -> {row: {column: value}} with NaN as None."""
    out = {}
    for idx, row in df.iterrows():
        key = PERIOD_LABELS.get(idx, str(idx)[:10])
        out[key] = {
            c: (None if isinstance(v, float) and v != v else (v if isinstance(v, str) else float(v)))
            for c, v in row.items()
        }
    return out


ANALYSIS_SECTIONS = {
    "earnings_estimate": "earnings_estimate",
    "revenue_estimate": "revenue_estimate",
    "earnings_history": "earnings_history",
    "eps_trend": "eps_trend",
    "eps_revisions": "eps_revisions",
    "growth_estimates": "growth_estimates",
}


@mcp.tool()
def get_analysis(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
    section: Annotated[
        Literal["all", "earnings_estimate", "revenue_estimate", "earnings_history",
                "eps_trend", "eps_revisions", "growth_estimates", "price_targets"],
        Field(description="Which part to return; all = every section"),
    ] = "all",
) -> str:
    """Analyst estimates and opinions about the company's future (Yahoo Finance Analysis
    tab). Use it for earnings and revenue expectations, earnings surprises and price
    targets; for already published data use get_fundamental_info,
    get_cash_flow or get_general_balance. With section="all" it returns everything; use a specific
    section for shorter answers. Sections:
    - earnings_estimate: estimated EPS (average, low, high, number of analysts, year-ago EPS, growth)
    - revenue_estimate: estimated revenue (same columns)
    - earnings_history: actual vs. estimated EPS for the last 4 quarters and surprise (surprisePercent, fraction)
    - eps_trend: how the EPS estimate has changed (current, 7/30/60/90 days ago)
    - eps_revisions: number of upward and downward revisions (7 and 30 days)
    - growth_estimates: estimated growth of the stock vs. its index
    - price_targets: per-share price target (current = current price, high, low, mean,
      median), in the trading currency; it is not a percentage
    The periods are current_quarter, next_quarter, current_year, next_year and long_term_growth.
    Returns JSON {"ticker", <section>: {period: {field: value}}}. Amounts in currency
    UNITS; growth and surprises as fractions (0.17 = 17 %). Missing = null."""
    try:
        t = normalize(ticker)

        def fetch():
            tk = yf.Ticker(t)
            wanted = list(ANALYSIS_SECTIONS) + ["price_targets"] if section == "all" else [section]
            result: dict = {"ticker": t}
            for name in wanted:
                try:
                    if name == "price_targets":
                        pt = tk.analyst_price_targets or {}
                        result[name] = {k: (None if v != v else float(v)) for k, v in pt.items()}
                    else:
                        df = getattr(tk, ANALYSIS_SECTIONS[name])
                        result[name] = _table(df) if df is not None and not df.empty else None
                except Exception as e:  # one failing section doesn't bring down the rest
                    result[name] = {"error": str(e)}
            if all(v is None or (isinstance(v, dict) and not v) for k, v in result.items() if k != "ticker"):
                return err(f"No analysis data for {t}")
            return json.dumps(result)

        return cached(f"an:{t}:{section}", fetch)
    except Exception as e:
        return err(f"{ticker}: {e}")


def _news_item(n: dict) -> dict:
    """One news item in a common shape. Ticker news nests everything under "content";
    search news is flat (title, publisher, link, providerPublishTime, relatedTickers)."""
    c = n.get("content")
    if isinstance(c, dict):
        url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url")
        return {
            "title": c.get("title"),
            "summary": c.get("summary") or c.get("description"),
            "date": (c.get("pubDate") or c.get("displayTime") or "")[:16].replace("T", " "),
            "source": (c.get("provider") or {}).get("displayName"),
            "url": url,
        }
    ts = n.get("providerPublishTime")
    return {
        "title": n.get("title"),
        "date": time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts)) if ts else None,
        "source": n.get("publisher"),
        "url": n.get("link"),
        "tickers": n.get("relatedTickers"),
    }


@mcp.tool()
def get_news(
    ticker: Annotated[str | None, Field(description=TICKER_DESC + ". Leave empty to search by topic.")] = None,
    query: Annotated[str | None, Field(
        description="Topic to search when there's no ticker: sector, theme, country, commodity... "
                    "Write it in ENGLISH (e.g. 'semiconductors', 'European banks', 'oil prices'); "
                    "Spanish queries usually return nothing.")] = None,
    limit: Annotated[int, Field(description="Max number of news items (1-20)", ge=1, le=20)] = 10,
) -> str:
    """Latest news from Yahoo Finance, newest first: for a stock/ETF/index (ticker) or for a
    topic such as a sector or theme (query, in English). For a sector you can also pass a
    sector ETF as ticker (XLK tech, XLF financials, XLE energy, SOXX semiconductors...).
    Funds usually have no news of their own: get the fund's top holdings (e.g. with finect)
    and ask for the news of the main ones.
    Returns JSON: {"ticker"|"query", "news": [{"title", "summary"?, "date" (UTC), "source",
    "url", "tickers"?}]}. Cite source and date; headlines are in English."""
    try:
        if not ticker and not (query and query.strip()):
            return err("Give a ticker or a query")
        if ticker:
            t = normalize(ticker)

            def fetch():
                items = [_news_item(n) for n in (yf.Ticker(t).news or [])[:limit]]
                if not items:
                    return err(f"No news for {t}")
                return json.dumps({"ticker": t, "news": items})

            return cached(f"news:{t}:{limit}", fetch)
        q = query.strip()[:100]

        def fetch_q():
            items = [_news_item(n) for n in yf.Search(q, news_count=limit, max_results=1).news]
            items.sort(key=lambda i: i.get("date") or "", reverse=True)  # search isn't date-ordered
            if not items:
                return err(f"No news for '{q}' (try English keywords or a sector ETF ticker)")
            return json.dumps({"query": q, "news": items})

        return cached(f"newsq:{q.lower()}:{limit}", fetch_q)
    except Exception as e:
        return err(f"{ticker or query}: {e}")


if __name__ == "__main__":
    # stdio: the client (Claude) launches the process and talks over stdin/stdout.
    # IMPORTANT: never use print() here; it corrupts the protocol. Use stderr.
    mcp.run(transport="stdio")
