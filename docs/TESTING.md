# Testing on a real Sage 50 (Windows)

Uses Sage's own sample company, so no real business data is involved.

## 1. Sage 50 trial and sample data
1. Sign up for the 30-day free trial on sage.com/en-ie (Sage 50 Accounts). Sage emails a download link.
2. Install it, then on the Company Selection screen choose **Demonstration data**
   ("Stationery & Computer Mart UK", Sage KB 250321150159997). It's a UK company in GBP, which is fine
   for testing; the Irish VAT period logic is the same code either way.
3. In Sage: **Help > About**, note the version (e.g. v35) and the **Data Directory**.
4. Add a user for testing: **Settings > Access Rights** (e.g. `claude_ro`, password 10 characters or
   fewer, not linked to a Sage account login).

## 2. ODBC data source (64-bit)
Use 64-bit Python and the 64-bit Sage ODBC driver. (32-bit Python doesn't work: the MCP SDK's
dependencies, e.g. pydantic-core, no longer ship 32-bit Windows builds.) Sage v32 installs a 64-bit
`SageLine50v32` DSN alongside the 32-bit one; if yours doesn't, install the 64-bit driver from Sage KB
200427112347837.
1. In Sage, with the Demonstration data open: **Help > About** > note the **Data Directory** and version.
2. Run `C:\Windows\SysWOW64\odbcad32.exe` as administrator (Sage KB 200427112237950) > **System DSN** >
   **Add** > the Sage driver for your version > Data Source Name `SageDemo`, **Data Path** = the Data
   Directory + `\ACCDATA` (Sage KB 200427112200038).

## 3. Python (64-bit) and the server
1. python.org/downloads/windows > latest Python 3.12 or 3.13 > **Windows installer (64-bit)**. Tick
   "Add python.exe to PATH".
2. Download this repo (GitHub > Code > Download ZIP) and unzip it to `C:\sage50-mcp`.
3. In PowerShell:
   ```powershell
   cd C:\sage50-mcp
   py -3.13 -m venv .venv
   .venv\Scripts\pip install -e .
   .venv\Scripts\sage50-mcp setup --dsn SageDemo --user MANAGER --password ""
   ```

## 4. Self-test (safe to share: counts and timings only)
```powershell
$env:SAGE50_DSN="SageDemo"; $env:SAGE50_USER="claude_ro"; $env:SAGE50_PASSWORD="YOURPASS"
.venv\Scripts\sage50-mcp selftest
```
Send the whole output back. Every line should say `ok`.

## 5. Claude Desktop (optional, the real experience)
Add to `%APPDATA%\Claude\claude_desktop_config.json`:
```json
{"mcpServers": {"sage50": {"command": "C:\\sage50-mcp\\.venv\\Scripts\\sage50-mcp.exe",
  "env": {"SAGE50_DSN": "SageDemo", "SAGE50_USER": "claude_ro", "SAGE50_PASSWORD": "YOURPASS"}}}}
```
Restart Claude Desktop and ask: "Who owes us the most?", "What's running low?", "Sales last month vs the month
before?". Compare against Sage's own reports: Aged Debtors, Day Books (Customer Invoices/Credits), Re-order report.
