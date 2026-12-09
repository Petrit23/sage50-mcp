# Sage 50 MCP

[![CI](https://github.com/Petrit23/sage50-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Petrit23/sage50-mcp/actions/workflows/ci.yml) [![PyPI](https://img.shields.io/pypi/v/sage50-mcp?label=PyPI)](https://pypi.org/project/sage50-mcp/) [![Glama MCP server](https://glama.ai/mcp/servers/Petrit23/sage50-mcp/badges/score.svg)](https://glama.ai/mcp/servers/Petrit23/sage50-mcp) [![HOL Guard catalog](https://img.shields.io/badge/HOL_Guard-listed-0B6E4F)](https://github.com/hashgraph-online/hol-guard/blob/main/contributions/mcp-servers/mcp.sage50.json)

**Ask Claude about your Sage 50 accounts in plain English. Read-only, runs on your own PC.**

<!-- mcp-name: io.github.Petrit23/sage50-mcp -->

An MCP server for **Sage 50 Accounts (UK & Ireland)** that connects your company data to Claude
(or any MCP client) through Sage's own ODBC driver. Ask "who owes us money?", "what's running
low?", "how are sales against last month?" or "what's our VAT looking like this period?" and get
answers straight from Sage, with no reports to build and no exports.

> **Read-only by design, three times over.** Sage's ODBC driver can't change your data ("you
> cannot update information back into Sage Accounts", Sage KB 200427112155826), the connection is
> opened read-only, and the one free-form tool only accepts a single `SELECT`.
>
> **Early release.** Built from Sage's documentation, tested against a realistic demo company, and
> verified on Sage 50 Accounts v32 (UK & Ireland), where its aged debtors total matched Sage's own
> Aged Debtors report to the penny. Other versions should work the same way; please
> [open an issue](https://github.com/Petrit23/sage50-mcp/issues) if something doesn't look right on yours.
>
> Not made or endorsed by Sage. "Sage" and "Sage 50" are trademarks of The Sage Group plc.

## What you can ask

| Question | Tool |
| --- | --- |
| Who owes us money and how late is it? Who do we owe? | `aged_balances` |
| Tell me about Harbour View before I ring them | `get_account` (`find_accounts` to search by name) |
| How are sales this month against last month and last year? Top customers? Best-selling products? | `sales_summary` |
| What are we spending, and with whom? | `purchases_summary` |
| What's running low? What hasn't sold in 90 days? Margins? | `stock` |
| Which orders haven't gone out? Which deliveries are late? | `open_orders` |
| What's our VAT position this period, and when is it due? | `vat_summary` |
| What's in the bank? | `nominal_balances` |
| Show me invoice 10432 / last month's credit notes | `get_invoice`, `list_transactions` |
| Anything else | `describe_data` then `query` (read-only SELECT) |

Plus `company_info`, and two prompts: `morning_cash_check` and `month_end_review`.

### Built for Irish businesses too

`vat_summary` works in Revenue's **bi-monthly VAT periods** (Jan–Feb, Mar–Apr, ...), totals net
and VAT by tax code, estimates **VAT3 boxes T1–T4** and gives the due date (19th of the following
month, or 23rd if you file and pay through ROS). It's an estimate for checking against Sage's own
VAT Return, not a filed return, and it warns you if the company is on cash-basis VAT. E1, E2, ES1,
ES2 and PA1 depend on how your tax codes are set up, so the totals by tax code are there for you
(or your accountant) to map.

## Requirements

- A **Windows** PC that can open your Sage 50 Accounts company (the PC Sage is installed on, or one
  on the same network with Sage installed).
- **Sage 50 Accounts (UK or Ireland)** with Sage's **ODBC driver** for your version.
- **Claude Desktop** (or another MCP client). Python is only needed for the PyPI install.

## Setup

### 1. Check Sage's ODBC data source (usually already there)

Sage 50 creates its ODBC data sources when it's installed: on v32 we found both a 32-bit and a 64-bit
`SageLine50v32`, pointing at the main company. Check in `C:\Windows\System32\odbcad32.exe` >
**System DSN**: if a 64-bit `SageLine50vXX` is listed, skip to step 2.

If it's missing, or you want a different company, follow Sage's own articles:

1. **Install the 64-bit ODBC driver** for your Sage version: [Sage KB 200427112347837](https://gb-kb.sage.com/portal/app/portlets/results/viewsolution.jsp?solutionid=200427112347837).
2. **Create a System DSN** in the 64-bit `odbcad32.exe`: [Sage KB 230619135150357](https://gb-kb.sage.com/portal/app/portlets/results/viewsolution.jsp?solutionid=230619135150357).
   In Sage, **Help > About** shows the *Data Directory*. On v28.1 and later, add `\ACCDATA` to the end
   of it for the DSN's *Data Path*.

> The 32-bit and 64-bit drivers are separate, and the program must match the driver
> ([Sage KB 200427112448750](https://gb-kb.sage.com/portal/app/portlets/results/viewsolution.jsp?solutionid=200427112448750)).
> This server is 64-bit: the MCP SDK's dependencies no longer ship 32-bit Windows builds.

### 2. Install

**Option A: Claude Desktop extension (easiest, nothing else to install)**

1. Download `sage50-mcp-<version>-windows-x64.mcpb` from the [latest release](https://github.com/Petrit23/sage50-mcp/releases/latest).
2. Claude Desktop > **Settings > Extensions** > drag the file in > **Install**.
3. Enter the Sage username and password. Leave **Sage data source** blank unless the PC has more than
   one Sage company (then enter e.g. `SageLine50v32`).

The extension carries its own 64-bit Python, so it uses Sage's **64-bit** data source. Sage creates
one (`SageLine50vXX`) when it's installed; if yours is missing, install the 64-bit ODBC driver (step 1).

**Option B: from PyPI (any MCP client)**

```powershell
pip install sage50-mcp          # 64-bit Python 3.11+; or: uv tool install sage50-mcp
sage50-mcp setup                # lists the Sage data sources on this PC
sage50-mcp setup --dsn SageLine50v32 --user MANAGER --password ...   # tests the login
sage50-mcp selftest             # runs every tool; prints counts only, safe to share
```

Then add it to your MCP client, e.g. Claude Desktop's `claude_desktop_config.json`
(Settings > Developer > Edit Config; add this next to anything already in the file):

```json
{
  "mcpServers": {
    "sage50": {
      "command": "sage50-mcp",
      "env": {
        "SAGE50_DSN": "SageLine50v32",
        "SAGE50_USER": "MANAGER",
        "SAGE50_PASSWORD": "your Sage password"
      }
    }
  }
}
```

If Claude can't find `sage50-mcp`, use the full path from `where sage50-mcp`.

**Use a separate Sage user** (Settings > Access Rights), e.g. `claude_ro`, with access to the areas
it needs to read (customers, suppliers, products, invoicing, nominal, company settings). Field notes
from installs and Sage community threads (not from Sage's KB, so check on your version):

- Users linked to a Sage account / Sage ID login (offered from v31) don't work with ODBC. If Sage asks
  to migrate the user, choose **Dismiss** for this one.
- Keep its password to 10 characters or fewer.
- 32-bit and 64-bit data sources are separate lists. Give a new one a name that isn't already used
  in the other list, or Windows reports an architecture mismatch (IM014).

**Try it without Sage:** `sage50-mcp --demo` serves a fictional Irish catering supplier,
so you can see what it does before connecting your own data.

### Settings

| Variable | Meaning |
| --- | --- |
| `SAGE50_DSN`, `SAGE50_USER`, `SAGE50_PASSWORD` | Your data source and Sage login |
| `SAGE50_CONNECTION_STRING` | A full ODBC connection string instead (`DSN=...;UID=...;PWD=...;`) |
| `SAGE50_CURRENCY` | Currency label if the company country isn't IE or GB |
| `SAGE50_TOOLS` | `all` (default), `core` (the 10 main tools) or a comma-separated list |

## Privacy

The server runs on your PC and reads Sage directly; nothing is uploaded anywhere by the server
itself. The answers you ask for are sent to your AI provider as part of the conversation, the same
as anything else you type into Claude. Check your plan's data terms (for a business, a Team or
Enterprise plan doesn't use your chats for training). Your Sage password stays in your local
Claude config.

## How it works

- Tools only use tables and columns that Sage documents (see [docs/SOURCES.md](docs/SOURCES.md)).
  If a column isn't present in your Sage version, it's skipped rather than failing the question.
- Filters are pushed into the ODBC query where the driver accepts them and always re-checked in
  Python, so answers stay correct on drivers that reject part of a query.
- Coded values (transaction types, account status, order status, ...) are decoded using Sage's
  published code lists.
- Aged balances are worked out from outstanding transactions and checked against each account's
  balance; mismatches (usually unallocated payments) are flagged.

## Evals

`evals/cases.json` holds real questions with known answers on the demo company ("who owes us the
most?", "what's running low?", "what VAT will we owe and when?", "delete this account" which must
be refused). `evals/run_evals.py` asks Claude each one with the server attached and checks it
called a sensible tool, stated the right figures and didn't invent anything.

```bash
python evals/run_evals.py              # via Claude Code (logged in)
python evals/run_evals.py --tools core --repeat 2
```

## Development

```bash
uv venv && uv pip install -e '.[dev]'
pytest
```

## Licence

**Free and source-available** under the [Functional Source License 1.1 (MIT future licence)](LICENSE.md):

- Use it free in your own business, change it, and have your own IT person or any IT firm install and support it
  (including paid setup work).
- Don't build a competing commercial product or service from it.
- Each version becomes plain MIT two years after it's released.

Want to build it into a commercial product? Get in touch for a separate licence.
