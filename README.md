# yahoo-finance-mcp

A minimal **MCP** (Model Context Protocol) server that lets Claude or any other MCP client query quotes, financial statements and analyst estimates from **Yahoo Finance** through [yfinance](https://github.com/ranaroussi/yfinance).

> Educational, unofficial project. Not affiliated with Yahoo. It provides information, not financial advice.

## What it can do

| Tool | What it's for |
|---|---|
| `get_price` | Current price and daily change |
| `get_history` | OHLCV history (daily, weekly or monthly) |
| `get_company_info` | What the company does, sector, market cap, P/E, dividend |
| `get_fundamental_info` | Valuation (P/E, EV/EBITDA, PEG…), margins, ROE, debt, cash |
| `get_cash_flow` | Cash flow statement (annual, quarterly or TTM) |
| `get_general_balance` | Balance sheet: assets, liabilities, equity, debt (annual or quarterly) |
| `get_analysis` | EPS and revenue estimates, earnings surprises, price targets |

Tickers use Yahoo's format: `AAPL` (US), `SAN.MC` (Madrid), `BMW.DE` (Frankfurt), `AIR.PA` (Paris), `VOD.L` (London).

Example prompt: *"Is Apple expensive compared to Microsoft? Compare their P/E, margins and free cash flow"*.

## Installation

Requirements: Python 3.10+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/ikermu01/yahoo-finance-mcp.git
cd yahoo-finance-mcp
uv sync
```

## Connect it to your client

Replace `/path/to/yahoo-finance-mcp` with the folder where you cloned it. On Windows, use `/` in paths (e.g. `C:/Users/your-user/yahoo-finance-mcp`).

### Claude Code

```bash
claude mcp add yahoo-finance -s user -- uv --directory /path/to/yahoo-finance-mcp run server.py
```

### Antigravity (`agy`)

```bash
agy mcp add yahoo-finance -- uv --directory /path/to/yahoo-finance-mcp run server.py
agy mcp list    # check that it shows as "enabled"
```

It is saved to `~/.gemini/config/mcp_config.json`. To remove it: `agy mcp remove yahoo-finance`.

### OpenCode

Add this to `opencode.json` in your project root, or to `~/.config/opencode/opencode.jsonc` to make it available in every project:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "yahoo-finance": {
      "type": "local",
      "command": ["uv", "--directory", "/path/to/yahoo-finance-mcp", "run", "server.py"],
      "enabled": true
    }
  }
}
```

Run `opencode mcp list` and check that it shows as `connected`. Tested with OpenCode 1.15. For OpenCode V2, the official docs place servers inside `mcp.servers`.

### Other clients (e.g. Claude Desktop)

```json
{
  "mcpServers": {
    "yahoo-finance": {
      "command": "uv",
      "args": ["--directory", "/path/to/yahoo-finance-mcp", "run", "server.py"]
    }
  }
}
```

## Testing

```bash
npx @modelcontextprotocol/inspector uv --directory . run server.py
```

## How it works

Everything lives in `server.py`: each function decorated with `@mcp.tool()` is a tool, and **its docstring is what the model reads** to decide when to use it. Responses are compact JSON, errors are returned as `{"error": ...}` so the model can fix its call, and a 30-second cache avoids repeated requests.

## Limitations

- Data may be delayed relative to the market.
- Some ratios may differ slightly from those on Yahoo's website (each tool's docstring explains why).
- yfinance is not an official API: it may break if Yahoo changes something. Use it for personal purposes and respect Yahoo's terms of use.
