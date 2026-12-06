"""MCP server: read-only questions about a Sage 50 Accounts company."""

from __future__ import annotations

import datetime as dt
import functools
from typing import Annotated, Any, Callable, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from . import config
from .backend import Backend, BackendError
from .service import Service
from .sqlguard import QueryRejected

INSTRUCTIONS = """\
Read-only access to one Sage 50 Accounts (UK & Ireland) company through Sage's ODBC driver.

Start with:
- aged_balances: who owes money (customers) or who we owe (suppliers), and how overdue.
- get_account: one customer or supplier in full, with open items. Use find_accounts first if you
  only have a name.
- sales_summary / purchases_summary: totals by month, customer/supplier, nominal or product, with
  optional comparison to the previous period and last year.
- stock: levels, low stock against re-order levels, slow movers, margins.
- open_orders: sales orders not yet despatched, purchase orders not yet delivered.
- vat_summary: VAT by tax code and an estimate of VAT3 boxes T1-T4 for an Irish bi-monthly period.
- list_transactions / get_invoice for documents; describe_data and query for anything else.

The company is fixed by the ODBC data source this server was set up with: opening a different
company inside Sage doesn't change what you see here. If the user wants another company, tell them
to point the data source (or SAGE50_DSN) at it; don't tell them to open it in Sage.

Amounts are in the company's base currency (see the currency field). Sage can't be changed from
here. VAT figures are estimates to check against Sage's VAT Return, not a filed return. When data
is missing or a table isn't used by this company, say so rather than guessing.
"""

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

DateArg = Annotated[str | None, Field(description="YYYY-MM-DD")]
Kind = Annotated[Literal["customer", "supplier"], Field(description="customer (sales ledger) or supplier (purchase ledger)")]
Limit = Annotated[int, Field(ge=1, le=500)]


def build_server(backend: Backend, today: Callable[[], dt.date] = dt.date.today) -> MCPServer:
    svc = Service(backend, today=today, currency=config.currency())
    mcp = MCPServer("sage50", instructions=INSTRUCTIONS, version=_version())
    allowed = config.tool_filter()

    def tool(fn):
        if allowed is not None and fn.__name__ not in allowed:
            return fn

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (BackendError, QueryRejected, ValueError) as exc:
                raise ToolError(str(exc)) from exc
        return mcp.tool(annotations=READ)(wrapper)

    @tool
    def company_info() -> dict:
        """Company name, address, VAT number and VAT scheme, record counts and the date range of transactions.
        Call once at the start to learn the currency and what data exists."""
        return svc.company_info()

    @tool
    def find_accounts(
        kind: Kind,
        search: Annotated[str | None, Field(description="Part of the account ref, name, contact or email")] = None,
        include_inactive: bool = False,
        limit: Limit = 25,
    ) -> dict:
        """Search customers or suppliers by name, reference, contact or email. Returns balance, credit limit, hold
        status and contact details, largest balance first. Use the ref with get_account."""
        return svc.find_accounts(kind, search, include_inactive, limit)

    @tool
    def get_account(
        kind: Kind,
        ref: Annotated[str, Field(description="Sage account reference, e.g. HARBOUR")],
    ) -> dict:
        """One customer or supplier in full: balance, credit limit and usage, terms, hold status, contact, every open
        (unpaid) item with days overdue, recent transactions and net sales/purchases by month for the last 12 months.
        Use before ringing a customer or chasing a debt."""
        return svc.get_account(kind, ref)

    @tool
    def aged_balances(
        kind: Kind = "customer",
        basis: Annotated[Literal["due", "invoice"], Field(description="due: days past due date (default); "
                                                                      "invoice: days since transaction date")] = "due",
        min_balance: Annotated[float, Field(description="Only accounts owing at least this much")] = 0.01,
        top: Limit = 25,
    ) -> dict:
        """Aged debtors (customer) or aged creditors (supplier) from today's outstanding transactions, in the
        company's ageing periods: totals per bucket, each account's buckets, oldest items, credit-limit breaches
        and accounts on hold. Answers "who owes us money and how late is it?"."""
        return svc.aged_balances(kind, basis, min_balance, top)

    @tool
    def list_transactions(
        kind: Annotated[Literal["customer", "supplier"] | None, Field(description="Limit to sales or purchase ledger types")] = None,
        account: Annotated[str | None, Field(description="Account reference")] = None,
        types: Annotated[list[str] | None, Field(description="Transaction types, e.g. ['SI','SC'] (SI sales invoice, SC sales "
                                                             "credit, SR receipt, PI purchase invoice, PP payment, BP/BR bank "
                                                             "payment/receipt, JD/JC journals)")] = None,
        start: DateArg = None,
        end: DateArg = None,
        outstanding_only: bool = False,
        search: Annotated[str | None, Field(description="Text in the reference or details")] = None,
        limit: Limit = 50,
    ) -> dict:
        """Transactions from the audit trail (default: last 90 days), newest first, with outstanding amounts and paid
        status. For totals use sales_summary/purchases_summary instead."""
        return svc.list_transactions(kind, account, types, start, end, outstanding_only, search, limit)

    @tool
    def get_invoice(number: Annotated[int, Field(description="Invoice or credit note number")]) -> dict:
        """One invoice or credit note from Sage's invoicing module: customer, dates, lines (stock code, quantity,
        price, net) and whether it's been paid."""
        return svc.get_invoice(number)

    @tool
    def sales_summary(
        start: Annotated[str | None, Field(description="YYYY-MM-DD; default first of this month")] = None,
        end: Annotated[str | None, Field(description="YYYY-MM-DD; default today")] = None,
        group_by: Annotated[Literal["month", "customer", "nominal", "product"], Field()] = "customer",
        top: Limit = 20,
        compare: Annotated[bool, Field(description="Also total the previous period of the same length and the same "
                                                   "period last year")] = False,
    ) -> dict:
        """Net sales (invoices minus credit notes) and VAT for a period, grouped by month, customer, nominal code or
        product, with invoice counts. Set compare=true for "how does this month compare?" questions. Product grouping
        includes a rough margin from last purchase prices."""
        return svc.sales_summary(start, end, group_by, top, compare)

    @tool
    def purchases_summary(
        start: Annotated[str | None, Field(description="YYYY-MM-DD; default first of this month")] = None,
        end: Annotated[str | None, Field(description="YYYY-MM-DD; default today")] = None,
        group_by: Annotated[Literal["month", "supplier", "nominal"], Field()] = "supplier",
        top: Limit = 20,
        compare: bool = False,
    ) -> dict:
        """Net purchases (purchase invoices minus credits) and VAT for a period, grouped by month, supplier or nominal
        code, optionally compared with the previous period and last year."""
        return svc.purchases_summary(start, end, group_by, top, compare)

    @tool
    def stock(
        search: Annotated[str | None, Field(description="Part of the stock code or description")] = None,
        category: Annotated[str | None, Field(description="Part of the stock category name")] = None,
        low_only: Annotated[bool, Field(description="Only items at or below their re-order level")] = False,
        include_non_stock: bool = False,
        not_sold_for_days: Annotated[int | None, Field(description="Only items not sold for at least this many days "
                                                                   "(slow movers)")] = None,
        limit: Limit = 50,
    ) -> dict:
        """Stock levels: in stock, allocated, free, on order, re-order level, prices and margin, last sold date.
        low_only=true answers "what's running low?"; not_sold_for_days finds slow movers."""
        return svc.stock(search, category, low_only, include_non_stock, not_sold_for_days, limit)

    @tool
    def open_orders(
        kind: Annotated[Literal["sales", "purchase"], Field()] = "sales",
        include_quotes: Annotated[bool, Field(description="Sales only: include quotations")] = False,
        account: Annotated[str | None, Field(description="Account reference")] = None,
        limit: Limit = 50,
    ) -> dict:
        """Sales orders not fully despatched, or purchase orders not fully delivered (late ones flagged), with the
        outstanding lines."""
        return svc.open_orders(kind, include_quotes, account, limit)

    @tool
    def vat_summary(
        period: Annotated[str | None, Field(description='Irish bi-monthly VAT period: "current" (default), "previous", '
                                                        'or "YYYY-MM" for the period containing that month')] = None,
        start: DateArg = None,
        end: DateArg = None,
        unreconciled_only: Annotated[bool, Field(description="Exclude lines already flagged as VAT reconciled")] = False,
    ) -> dict:
        """Net and VAT by tax code for sales and purchases in a VAT period, with an estimate of VAT3 boxes T1 (VAT on
        sales), T2 (VAT on purchases), T3 (payable) / T4 (repayable) and the return due date. An estimate for checking,
        not a filed return."""
        return svc.vat_summary(period, start, end, unreconciled_only)

    @tool
    def nominal_balances(
        search: Annotated[str | None, Field(description="Part of the nominal code or name")] = None,
        account_type: Annotated[Literal["nominal", "bank", "control"] | None, Field()] = None,
        include_zero: bool = False,
    ) -> dict:
        """Current balances of nominal accounts (chart of accounts), e.g. bank balances with account_type=bank."""
        return svc.nominal_balances(search, account_type, include_zero)

    @tool
    def describe_data(table: Annotated[str | None, Field(description="Table name, e.g. STOCK")] = None) -> dict:
        """List the Sage tables and how they join, or one table's columns and coded values. Use before query."""
        return svc.describe_data(table)

    @tool
    def query(
        sql: Annotated[str, Field(description="A single SELECT against Sage's ODBC tables")],
        max_rows: Annotated[int, Field(ge=1, le=500)] = 100,
    ) -> dict:
        """Run a read-only SELECT for anything the other tools don't cover. Only SELECT is accepted; Sage's ODBC driver
        is read-only. Check column names with describe_data first; ODBC date literals look like {d '2026-01-31'}."""
        return svc.query(sql, max_rows)

    @mcp.prompt()
    def morning_cash_check() -> str:
        """Who owes us, who we owe, and what needs chasing today."""
        return ("Call aged_balances for customers and for suppliers. In under 150 words: total owed to us and how much "
                "is overdue, the three accounts to chase first (with phone numbers), anyone over their credit limit or "
                "on hold, and supplier bills due this week. Use the currency from the results.")

    @mcp.prompt()
    def month_end_review() -> str:
        """Sales, purchases, stock and VAT for this month."""
        return ("Call sales_summary for this month with compare=true, purchases_summary for this month, stock with "
                "low_only=true, open_orders for sales and purchase, and vat_summary. Summarise: sales vs last month and "
                "last year, top customers, margin pressure, stock to reorder, orders waiting, and the VAT position. "
                "Flag anything unusual.")

    return mcp


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("sage50-mcp")
    except Exception:  # noqa: BLE001
        return "0.0.0"
