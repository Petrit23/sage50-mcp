"""What the main tables hold and how they join, from Sage's documentation.

Joins: Sage KB "Sage Line50 ODBC table links" (200427112158420) and "Report Designer - Common
data joins for Sage Accounts" (200427112216175). Column names: Sage's Report Designer variable
reference (desktophelp.sage.co.uk/report-design/variables), saved in docs/official_columns.json.
"""

from __future__ import annotations

TABLES = {
    "COMPANY": "Company details: name, address, VAT number, VAT scheme (VAT_CASH), ageing periods.",
    "SALES_LEDGER": "Customer accounts: balance, credit limit, terms, contact, status, turnover.",
    "PURCHASE_LEDGER": "Supplier accounts: balance, terms, contact, status.",
    "AUDIT_HEADER": "One row per transaction (invoice, credit, receipt, payment, journal): type, account, date, "
                    "due date, gross, outstanding, paid status.",
    "AUDIT_SPLIT": "Transaction lines: nominal code, net, tax, tax code, outstanding. Join on HEADER_NUMBER.",
    "AUDIT_VAT": "VAT entries per transaction.",
    "NOMINAL_LEDGER": "Chart of accounts with current and monthly balances.",
    "STOCK": "Products: quantities in stock / allocated / on order, re-order level, prices, supplier.",
    "STOCK_TRAN": "Stock movements.",
    "INVOICE": "Invoices, credit notes, proformas and quotations created in Sage's invoicing module.",
    "INVOICE_ITEM": "Invoice lines (stock code, quantity, unit price). Join on INVOICE_NUMBER.",
    "SALES_ORDER": "Sales orders, quotations and proformas (SOP).",
    "SOP_ITEM": "Sales order lines. Join on ORDER_NUMBER.",
    "PURCHASE_ORDER": "Purchase orders (POP).",
    "POP_ITEM": "Purchase order lines. Join on ORDER_NUMBER.",
}

JOINS = [
    ("INVOICE.ACCOUNT_REF", "SALES_LEDGER.ACCOUNT_REF"),
    ("SALES_ORDER.ACCOUNT_REF", "SALES_LEDGER.ACCOUNT_REF"),
    ("PURCHASE_ORDER.ACCOUNT_REF", "PURCHASE_LEDGER.ACCOUNT_REF"),
    ("SALES_ORDER.ORDER_NUMBER", "SOP_ITEM.ORDER_NUMBER"),
    ("PURCHASE_ORDER.ORDER_NUMBER", "POP_ITEM.ORDER_NUMBER"),
    ("SOP_ITEM.STOCK_CODE", "STOCK.STOCK_CODE"),
    ("POP_ITEM.STOCK_CODE", "STOCK.STOCK_CODE"),
    ("INVOICE.INVOICE_NUMBER", "INVOICE_ITEM.INVOICE_NUMBER"),
    ("INVOICE_ITEM.STOCK_CODE", "STOCK.STOCK_CODE"),
    ("SALES_LEDGER.ACCOUNT_REF", "AUDIT_HEADER.ACCOUNT_REF"),
    ("PURCHASE_LEDGER.ACCOUNT_REF", "AUDIT_HEADER.ACCOUNT_REF"),
    ("AUDIT_HEADER.HEADER_NUMBER", "AUDIT_SPLIT.HEADER_NUMBER"),
    ("NOMINAL_LEDGER.ACCOUNT_REF", "AUDIT_SPLIT.NOMINAL_CODE"),
    ("AUDIT_HEADER.HEADER_NUMBER", "AUDIT_VAT.HEADER_NUMBER"),
    ("AUDIT_HEADER.BANK_CODE", "NOMINAL_LEDGER.ACCOUNT_REF"),
    ("STOCK.STOCK_CODE", "STOCK_TRAN.STOCK_CODE"),
    ("STOCK.PURCHASE_REF", "PURCHASE_LEDGER.ACCOUNT_REF"),
]

CODED_COLUMNS = {
    "AUDIT_HEADER.TYPE": "codes.TRANSACTION_TYPES", "AUDIT_SPLIT.TYPE": "codes.TRANSACTION_TYPES",
    "AUDIT_HEADER.PAID_STATUS": "codes.PAID_STATUS", "SALES_LEDGER.STATUS_NUMBER": "codes.ACCOUNT_STATUS",
    "PURCHASE_LEDGER.STATUS_NUMBER": "codes.ACCOUNT_STATUS", "SALES_LEDGER.CREDIT_POS_CODE": "codes.CREDIT_POSITION",
    "STOCK.IGNORE_STK_LVL_FLAG": "codes.STOCK_ITEM_TYPE", "INVOICE.INVOICE_TYPE_CODE": "codes.INVOICE_TYPE",
    "SALES_ORDER.ORDER_TYPE_CODE": "codes.SALES_ORDER_TYPE", "SALES_ORDER.ALLOCATE_STATUS_CODE": "codes.ALLOCATE_STATUS",
    "SALES_ORDER.DESPATCH_STATUS_CODE": "codes.DESPATCH_STATUS", "PURCHASE_ORDER.ORDER_STATUS_CODE": "codes.PO_ORDER_STATUS",
    "PURCHASE_ORDER.DELIVERY_STATUS_CODE": "codes.PO_DELIVERY_STATUS", "NOMINAL_LEDGER.ACCOUNT_TYPE": "codes.NOMINAL_ACCOUNT_TYPE",
    "COMPANY.VAT_CASH": "codes.VAT_SCHEME",
}
