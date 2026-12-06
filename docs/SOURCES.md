# Sources

Everything this server assumes about Sage 50 and Irish VAT comes from these official pages.

## Sage (Sage Knowledge Base, gb-kb.sage.com, and Sage desktop help)

| What | Source |
| --- | --- |
| The ODBC driver is read-only | KB 200427112155826, "The Sage Accounts ODBC Driver" |
| Installing the 32/64-bit ODBC drivers (v26 to v35) | KB 200427112347837, "Install the ODBC driver" |
| Creating a System DSN, Data Path ending in ACCDATA (v28.1+), logging in with Sage user ID and password | KB 230619135150357, "Link to your data in Microsoft Excel using ODBC - 64-bit" |
| 32-bit DSNs in SysWOW64\odbcad32.exe | KB 200427112237950 |
| DSN naming `SageLine50vXX`, connection string `DSN=SageLine50vXX`, "data files are wrong version" | KB 200427112158373 |
| Architecture mismatch error IM014 | KB 200427112448750 |
| Table joins | KB 200427112158420, "Sage Line50 ODBC table links"; KB 200427112216175, "Common data joins" |
| Coded values (transaction types, statuses, flags) | KB 200427112158435, "List of values for coded variables for use in ODBC"; KB 200519142539858, "Report Designer - List of coded variables" |
| Table and column names | Sage Report Designer variable reference, desktophelp.sage.co.uk/report-design/variables (extracted to `official_columns.json`) |

## Revenue (revenue.ie)

| What | Source |
| --- | --- |
| VAT3 boxes T1 (VAT on sales), T2 (VAT on purchases), T3 payable / T4 repayable | "How do you complete a VAT 3 return?" |
| Bi-monthly taxable periods from 1 Jan, Mar, May, Jul, Sep, Nov; due 19th of the following month, 23rd for ROS filers | "When VAT becomes payable" |
| Current rates 23% / 13.5% / 9% / 4.8% (used for the demo company) | "Current VAT rates" |

## Libraries

| What | Source |
| --- | --- |
| `pyodbc.connect(..., readonly=True)`, `cursor.tables()`, `cursor.columns()` | pyodbc wiki, github.com/mkleehammer/pyodbc/wiki |
| ODBC date literal `{d 'YYYY-MM-DD'}` | Microsoft ODBC Programmer's Reference, "Date, Time, and Timestamp Literals" |
| MCP server API | Model Context Protocol Python SDK (`mcp` 2.x) |
