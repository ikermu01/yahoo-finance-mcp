# yahoo-finance-mcp

Servidor **MCP** (Model Context Protocol) mínimo que permite a Claude u otro cliente MCP consultar cotizaciones, estados financieros y estimaciones de analistas de **Yahoo Finance** mediante [yfinance](https://github.com/ranaroussi/yfinance).

> Proyecto educativo y no oficial. No tiene relación con Yahoo. Ofrece información, no asesoramiento financiero.

## Qué puede hacer

| Tool | Para qué sirve |
|---|---|
| `get_price` | Precio actual y variación del día |
| `get_history` | Histórico OHLCV (diario, semanal o mensual) |
| `get_company_info` | A qué se dedica la empresa, sector, capitalización, PER, dividendo |
| `get_fundamental_info` | Valoración (P/E, VE/EBITDA, PEG…), márgenes, ROE, deuda, caja |
| `get_cash_flow` | Estado de flujos de caja (anual, trimestral o TTM) |
| `get_general_balance` | Balance: activos, pasivos, patrimonio, deuda (anual o trimestral) |
| `get_analysis` | Estimaciones de BPA e ingresos, sorpresas de resultados, precio objetivo |

Los tickers siguen el formato de Yahoo: `AAPL` (EE. UU.), `SAN.MC` (Madrid), `BMW.DE` (Fráncfort), `AIR.PA` (París), `VOD.L` (Londres).

Ejemplo de pregunta: *"¿Está cara Apple frente a Microsoft? Compara su PER, márgenes y flujo de caja libre"*.

## Instalación

Requisitos: Python 3.10+ y [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/ikermu01/yahoo-finance-mcp.git
cd yahoo-finance-mcp
uv sync
```

## Conectarlo a Claude Code

```bash
claude mcp add mi-yahoo-finance -s user -- uv --directory /ruta/a/yahoo-finance-mcp run server.py
```

En otros clientes MCP (p. ej. Claude Desktop), añade esto a su configuración:

```json
{
  "mcpServers": {
    "mi-yahoo-finance": {
      "command": "uv",
      "args": ["--directory", "/ruta/a/yahoo-finance-mcp", "run", "server.py"]
    }
  }
}
```

Para probar las tools sin Claude:

```bash
npx @modelcontextprotocol/inspector uv --directory . run server.py
```

## Cómo funciona

Todo está en `server.py`: cada función con `@mcp.tool()` es una tool, y **su docstring es lo que lee el modelo** para decidir cuándo usarla. Las respuestas son JSON compacto, los errores se devuelven como `{"error": ...}` para que el modelo pueda corregir la llamada, y hay una caché de 30 s para no repetir peticiones.

## Límites

- Los datos pueden llegar con retraso respecto al mercado.
- Algunos ratios pueden diferir un poco de los de la web de Yahoo (la docstring de cada tool explica por qué).
- yfinance no es una API oficial: puede dejar de funcionar si Yahoo cambia algo. Úsalo para fines personales y respeta los términos de uso de Yahoo.
