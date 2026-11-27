"""Mi MCP de Yahoo Finance: ejemplo mínimo con FastMCP + yfinance."""
import json
import time
from typing import Annotated, Literal

import yfinance as yf
from mcp.server.fastmcp import FastMCP
from pydantic import Field

# 1) Crear el servidor. El nombre es lo que verá el cliente.
mcp = FastMCP("mi-yahoo-finance")

TICKER_DESC = (
    "Símbolo de Yahoo Finance. EE. UU. sin sufijo (AAPL, MNST); otros mercados con sufijo: "
    "SAN.MC (Madrid), BMW.DE (Fráncfort), AIR.PA (París), VOD.L (Londres)"
)

# 2) Utilidades: normalizar ticker y caché sencilla de 30 s.
_cache: dict[str, tuple[float, str]] = {}
TTL = 30


def normalize(ticker: str) -> str:
    t = ticker.strip().upper()
    if not t or len(t) > 15:
        raise ValueError("Ticker inválido")
    return t.replace(".", "-") if t.count(".") == 1 and len(t.split(".")[1]) == 1 else t


def cached(key: str, fn) -> str:
    now = time.time()
    if key in _cache and now - _cache[key][0] < TTL:
        return _cache[key][1]
    value = fn()
    _cache[key] = (now, value)
    return value


def err(msg: str) -> str:
    # Los errores se devuelven como texto: el modelo los lee y puede reaccionar.
    return json.dumps({"error": msg})


# 3) Tools: cada función con tipos + docstring = una tool para el modelo.
@mcp.tool()
def get_price(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
) -> str:
    """Precio de cotización actual de una acción, ETF o índice, con su moneda y la
    variación porcentual frente al cierre anterior. Úsala para preguntas rápidas de
    "cuánto vale X ahora"; para series de precios usa get_history.
    Devuelve JSON: {"ticker", "price", "currency", "change_pct"} (change_pct en %,
    p.ej. 0.63 = +0,63 %). Los datos pueden tener retraso respecto al mercado. La variación
    se calcula contra el cierre regular anterior (igual que la web de Yahoo)."""
    try:
        t = normalize(ticker)

        def fetch():
            fi = yf.Ticker(t).fast_info
            # OJO: fi["previous_close"] sale de un histórico ajustado por dividendos y no
            # coincide con el cierre real; regular_market_previous_close es el que muestra Yahoo.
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
        Field(description="Ventana de tiempo hacia atrás desde hoy (5d = 5 días, 1mo = 1 mes, "
                          "1y = 1 año, max = todo el histórico)"),
    ] = "1mo",
    interval: Annotated[
        Literal["1d", "1wk", "1mo"],
        Field(description="Tamaño de cada vela: 1d = diaria, 1wk = semanal, 1mo = mensual"),
    ] = "1d",
) -> str:
    """Histórico de precios OHLCV (apertura, máximo, mínimo, cierre y volumen) de una acción.
    Úsala para ver evolución, rentabilidad en un periodo o máximos/mínimos; para el precio de
    ahora usa get_price. Ajusta period e interval entre sí (p.ej. period="1y", interval="1wk").
    Devuelve JSON {"AAAA-MM-DD": {"Open", "High", "Low", "Close", "Volume"}} con las fechas
    más antiguas primero. Precios en la moneda de cotización."""
    try:
        t = normalize(ticker)
        df = yf.Ticker(t).history(period=period, interval=interval)
        if df.empty:
            return err(f"Sin datos para {t}")
        df.index = df.index.strftime("%Y-%m-%d")
        return df[["Open", "High", "Low", "Close", "Volume"]].round(4).to_json(orient="index")
    except Exception as e:
        return err(f"{ticker}: {e}")


@mcp.tool()
def get_company_info(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
) -> str:
    """Ficha descriptiva de la empresa: nombre, sector, industria, descripción del negocio,
    capitalización, PER, rentabilidad por dividendo y rango de 52 semanas. Úsala para
    "qué es / a qué se dedica esta empresa". Para análisis de valoración y márgenes usa
    get_fundamental_info.
    Devuelve JSON con: longName, sector, industry, marketCap, trailingPE, dividendYield
    (fracción, 0.02 = 2 %), fiftyTwoWeekHigh, fiftyTwoWeekLow y longBusinessSummary
    (texto en inglés). Los campos sin dato salen como null."""
    try:
        t = normalize(ticker)
        info = yf.Ticker(t).info
        keys = ["longName", "sector", "industry", "marketCap", "trailingPE",
                "dividendYield", "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "longBusinessSummary"]
        return json.dumps({k: info.get(k) for k in keys})
    except Exception as e:
        return err(f"{ticker}: {e}")


def _pick(info: dict, mapping: dict[str, str]) -> dict:
    """Renombra claves de yfinance a etiquetas legibles (None si no hay dato)."""
    return {label: info.get(key) for label, key in mapping.items()}


def _date(ts) -> str | None:
    return time.strftime("%Y-%m-%d", time.gmtime(ts)) if isinstance(ts, (int, float)) else None


@mcp.tool()
def get_fundamental_info(
    ticker: Annotated[str, Field(description=TICKER_DESC)],
) -> str:
    """Valoración y destacados financieros actuales (últimos 12 meses): medidas de
    valoración (capitalización, valor de empresa, P/E, P/E anticipado, precio/ventas,
    VE/ingresos, VE/EBITDA, PEG, precio/valor contable) y destacados (márgenes, ROA, ROE,
    ingresos, EBITDA, beneficio neto, BPA, caja, deuda, flujo de caja).
    Úsala para saber si una acción está cara o barata y cómo de rentable es. Es una foto
    actual: para varios años o trimestres usa get_cash_flow y get_general_balance.
    Devuelve JSON con "valuation_measures" y "financial_highlights" (agrupado por
    profitability, management_effectiveness, income_statement, balance_sheet, cash_flow).
    Importes en UNIDADES de moneda (no en miles); ratios en veces; márgenes, rentabilidades
    y crecimientos como fracción (0.25 = 25 %). Campos sin dato = null.
    AVISO: los datos vienen de la librería yfinance (campos de Ticker.info), no de la web.
    Los ratios (P/E, P/E anticipado, PEG, precio/ventas, precio/valor contable, VE/EBITDA)
    pueden diferir de los que muestra la pestaña Estadísticas de la web de Yahoo (de ~1 % a
    ~12 %), porque la web usa otros denominadores (BPA normalizado, otro trimestre, etc.).
    Aquí cada ratio es coherente con los importes del propio resultado. Si el usuario compara
    con la web, avísale de esta posible diferencia."""
    try:
        t = normalize(ticker)

        def fetch():
            info = yf.Ticker(t).info
            if not info or "quoteType" not in info:
                return err(f"Sin datos para {t}")
            # PEG (5 años esperado) que muestra la web de Yahoo = pegRatio. trailingPegRatio
            # viene de una serie con retraso (fecha de cierre anterior) y desfasa el valor.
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


# Filas del resumen del estado de flujos de caja (las que Yahoo muestra sin expandir).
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
        Field(description="annual = ejercicios, quarterly = trimestres, ttm = últimos 12 meses"),
    ] = "annual",
    detail: Annotated[
        Literal["summary", "full"],
        Field(description="summary = filas principales; full = todo el desglose (unas 60 filas)"),
    ] = "summary",
) -> str:
    """Estado de flujos de caja de una empresa (pestaña Flujo de caja de Yahoo Finance):
    flujo operativo, de inversión y de financiación, capex, recompra de acciones,
    emisión/amortización de deuda, flujo de caja libre, etc. Úsala para analizar cuánta
    caja genera la empresa y en qué la gasta, y su evolución en varios periodos. Para la
    situación de activos y deuda usa get_general_balance.
    Devuelve JSON {"ticker", "currency", "frequency", "cash_flow": {fila: {fecha_de_cierre:
    importe}}} con las fechas más recientes primero. Las filas usan los nombres de Yahoo en
    inglés (OperatingCashFlow, CapitalExpenditure, FreeCashFlow...). Importes en UNIDADES de
    la moneda "currency" (no en miles: 2.098.177.000 = 2.098 millones). Con frequency="ttm"
    solo hay una fecha. Valores sin dato = null.
    AVISO: los datos anuales coinciden con la web de Yahoo, pero el TTM puede ser más reciente
    que el que muestra la web (distintos importes de flujo operativo, capex, recompras) y
    FreeCashFlow aquí es flujo operativo menos capex, no el "flujo de caja libre para la
    empresa" de la web."""
    try:
        t = normalize(ticker)

        def fetch():
            tk = yf.Ticker(t)
            df = tk.get_cashflow(freq=CASHFLOW_FREQ[frequency])
            if df is None or df.empty:
                return err(f"Sin datos de flujo de caja para {t}")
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


# Filas del resumen del balance (las que Yahoo muestra sin expandir).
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
        Field(description="annual = cierres de ejercicio, quarterly = cierres trimestrales"),
    ] = "annual",
    detail: Annotated[
        Literal["summary", "full"],
        Field(description="summary = filas principales; full = todo el desglose (activos, pasivos, patrimonio)"),
    ] = "summary",
) -> str:
    """Balance general de una empresa (pestaña Balance de Yahoo Finance): activos totales,
    pasivos totales, patrimonio, capitalización total, capital circulante, deuda total,
    deuda neta (solo si la empresa la informa), acciones emitidas, etc. Con detail="full"
    incluye el desglose completo (caja, inventarios, inmovilizado, deuda corriente y no
    corriente...). Úsala para evaluar solvencia, endeudamiento y estructura financiera.
    Para la generación de caja usa get_cash_flow.
    Devuelve JSON {"ticker", "currency", "frequency", "balance_sheet": {fila: {fecha_de_cierre:
    importe}}} con las fechas más recientes primero. Filas con nombres de Yahoo en inglés
    (TotalAssets, TotalDebt, WorkingCapital...). Importes en UNIDADES de la moneda "currency"
    (no en miles). Es una foto a fecha de cierre; no existe versión ttm. Sin dato = null.
    AVISO: la mayoría de filas coinciden con la web de Yahoo, pero InvestedCapital (aquí no
    incluye arrendamientos) y NetDebt (puede salir null o con otro criterio) pueden diferir
    de la web. Para la deuda neta calcula TotalDebt menos caja si necesitas un dato fiable."""
    try:
        t = normalize(ticker)

        def fetch():
            tk = yf.Ticker(t)
            df = tk.get_balance_sheet(freq="yearly" if frequency == "annual" else "quarterly")
            if df is None or df.empty:
                return err(f"Sin datos de balance para {t}")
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
    """DataFrame de yfinance -> {fila: {columna: valor}} con NaN como None."""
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
        Field(description="Qué parte devolver; all = todas"),
    ] = "all",
) -> str:
    """Estimaciones y opiniones de analistas sobre el futuro de la empresa (pestaña Análisis
    de Yahoo Finance). Úsala para expectativas de beneficios e ingresos, sorpresas de
    resultados y precio objetivo; para datos ya publicados usa get_fundamental_info,
    get_cash_flow o get_general_balance. Con section="all" devuelve todo; usa una sección
    concreta para respuestas más cortas. Secciones:
    - earnings_estimate: BPA estimado (medio, mínimo, máximo, nº de analistas, BPA hace un año, crecimiento)
    - revenue_estimate: ingresos estimados (mismas columnas)
    - earnings_history: BPA real vs. estimado de los últimos 4 trimestres y sorpresa (surprisePercent, fracción)
    - eps_trend: evolución de la estimación de BPA (actual, hace 7/30/60/90 días)
    - eps_revisions: nº de revisiones al alza y a la baja (7 y 30 días)
    - growth_estimates: crecimiento estimado de la acción vs. su índice
    - price_targets: precio objetivo por acción (current = precio actual, high, low, mean,
      median), en la moneda de cotización; no es un porcentaje
    Los periodos son current_quarter, next_quarter, current_year, next_year y long_term_growth.
    Devuelve JSON {"ticker", <sección>: {periodo: {campo: valor}}}. Importes en UNIDADES de
    moneda; crecimientos y sorpresas como fracción (0.17 = 17 %). Sin dato = null."""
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
                except Exception as e:  # una sección que falle no tumba el resto
                    result[name] = {"error": str(e)}
            if all(v is None or (isinstance(v, dict) and not v) for k, v in result.items() if k != "ticker"):
                return err(f"Sin datos de análisis para {t}")
            return json.dumps(result)

        return cached(f"an:{t}:{section}", fetch)
    except Exception as e:
        return err(f"{ticker}: {e}")


if __name__ == "__main__":
    # stdio: el cliente (Claude) lanza el proceso y habla por stdin/stdout.
    # IMPORTANTE: nunca uses print() aquí; ensucia el protocolo. Usa stderr.
    mcp.run(transport="stdio")
