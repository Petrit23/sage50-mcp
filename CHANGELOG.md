# Changelog

## 0.1.2 (unreleased)

- 14 read-only tools over Sage 50 Accounts (UK & Ireland) via Sage's ODBC driver: company info,
  account search and detail, aged debtors/creditors, transactions, invoices, sales and purchase
  summaries (with period comparisons and product margins), stock levels, open orders, VAT summary
  with Irish VAT3 T1-T4 estimate, nominal balances, schema browser and a guarded SELECT.
- Demo company (fictional Irish catering supplier) for trying it without Sage.
- `sage50-mcp setup` to find Sage data sources and test a login.
- Evals with known answers on the demo data.
- Licensed under FSL-1.1-MIT (free to use and install; no competing products; MIT after two years).
- Credit-type amounts are signed by transaction type, not by how Sage stores them (SC rows are
  stored negative, PC outstanding negative), and O/BAL opening balances are left out of period totals.
