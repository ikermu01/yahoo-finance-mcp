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

## Conectarlo a tu cliente

Sustituye `/ruta/a/yahoo-finance-mcp` por la ruta donde lo clonaste. En Windows usa `/` en las rutas (p. ej. `C:/Users/tu-usuario/yahoo-finance-mcp`).

### Claude Code

```bash
claude mcp add yahoo-finance -s user -- uv --directory /ruta/a/yahoo-finance-mcp run server.py
```

### Antigravity (`agy`)

```bash
agy mcp add yahoo-finance -- uv --directory /ruta/a/yahoo-finance-mcp run server.py
agy mcp list    # comprueba que aparece como "enabled"
```

Se guarda en `~/.gemini/config/mcp_config.json`. Para quitarlo: `agy mcp remove yahoo-finance`.

### OpenCode

Añade esto a `opencode.json` en la raíz de tu proyecto, o a `~/.config/opencode/opencode.jsonc` para tenerlo en todos:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "yahoo-finance": {
      "type": "local",
      "command": ["uv", "--directory", "/ruta/a/yahoo-finance-mcp", "run", "server.py"],
      "enabled": true
    }
  }
}
```

Comprueba con `opencode mcp list` que sale como `connected`. Probado con OpenCode 1.15. En OpenCode V2 la documentación oficial coloca los servidores dentro de `mcp.servers`.

### Otros clientes (p. ej. Claude Desktop)

```json
{
  "mcpServers": {
    "yahoo-finance": {
      "command": "uv",
      "args": ["--directory", "/ruta/a/yahoo-finance-mcp", "run", "server.py"]
    }
  }
}
```

## Probarlo

```bash
npx @modelcontextprotocol/inspector uv --directory . run server.py
```

## Cómo funciona

Todo está en `server.py`: cada función con `@mcp.tool()` es una tool, y **su docstring es lo que lee el modelo** para decidir cuándo usarla. Las respuestas son JSON compacto, los errores se devuelven como `{"error": ...}` para que el modelo pueda corregir la llamada, y hay una caché de 30 s para no repetir peticiones.

## Límites

- Los datos pueden llegar con retraso respecto al mercado.
- Algunos ratios pueden diferir un poco de los de la web de Yahoo (la docstring de cada tool explica por qué).
- yfinance no es una API oficial: puede dejar de funcionar si Yahoo cambia algo. Úsalo para fines personales y respeta los términos de uso de Yahoo.
