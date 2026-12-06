"""Coded values from Sage's own documentation.

Sources (Sage Knowledge Base, gb-kb.sage.com):
- "List of values for coded variables for use in ODBC" (solution 200427112158435)
- "Report Designer - List of coded variables for Sage 50 Accounts" (solution 200519142539858)
"""

from __future__ import annotations

# AUDIT_HEADER.TYPE / AUDIT_SPLIT.TYPE
TRANSACTION_TYPES = {
    "SI": "Sales invoice", "SC": "Sales credit", "SR": "Sales receipt", "SA": "Sales receipt on account",
    "SD": "Sales discount", "SP": "Sales payment",
    "PI": "Purchase invoice", "PC": "Purchase credit", "PP": "Purchase payment", "PA": "Purchase payment on account",
    "PD": "Purchase discount", "PR": "Purchase receipt",
    "BP": "Bank payment", "BR": "Bank receipt", "CP": "Cash payment", "CR": "Cash receipt",
    "VP": "Visa/credit card payment", "VR": "Visa/credit card receipt",
    "JD": "Journal debit", "JC": "Journal credit",
}

SALES_LEDGER_TYPES = ("SI", "SC", "SR", "SA", "SD", "SP")
PURCHASE_LEDGER_TYPES = ("PI", "PC", "PP", "PA", "PD", "PR")
# Types that reduce what a customer owes us / what we owe a supplier.
REDUCING_TYPES = {"SC", "SR", "SA", "SD", "PC", "PP", "PA", "PD"}

# AUDIT_HEADER.PAID_STATUS
PAID_STATUS = {"*": "Fully outstanding", "P": "Part paid", "p": "Part paid",
               "dp": "Disputed and part paid", "d*": "Disputed and fully outstanding"}

# SALES_LEDGER / PURCHASE_LEDGER
ACCOUNT_STATUS = {
    0: "Open", 1: "See notes", 2: "Closed (on hold)", 3: "Liquidation (on hold)",
    4: "Expired credit limit (on hold)", 5: "Exceeded credit limit (on hold)", 6: "Bad debt (on hold)",
    7: "Solicitors (on hold)", 8: "New", 9: "Cash only", 10: "Prospect",
}
CREDIT_POSITION = {0: "Good", 1: "Reminder", 2: "Warning", 3: "Legal"}
PAYMENT_METHOD = {1: "BACS", 2: "Cash", 3: "Cheque", 4: "Credit card", 5: "DD/SO", 6: "Other"}

# STOCK.IGNORE_STK_LVL_FLAG
STOCK_ITEM_TYPE = {0: "Stock item", 1: "Non-stock item", 2: "Service item"}

# INVOICE.INVOICE_TYPE_CODE
INVOICE_TYPE = {
    0: "Product invoice", 1: "Product invoice created from a sales order", 2: "Service invoice",
    3: "Product credit note", 4: "Service credit note", 5: "Product proforma", 6: "Product quotation",
    7: "Service proforma", 8: "Service quotation",
}
INVOICE_TYPES_REAL = {0, 1, 2}
CREDIT_NOTE_TYPES = {3, 4}

# SALES_ORDER
SALES_ORDER_TYPE = {0: "Sales order", 9: "Quotation", 11: "Proforma"}
ALLOCATE_STATUS = {0: "Not allocated", 1: "Part allocated", 2: "Fully allocated", 3: "Cancelled", 4: "Held"}
DESPATCH_STATUS = {0: "Not despatched", 1: "Part despatched", 2: "Fully despatched"}

# PURCHASE_ORDER
PO_ORDER_STATUS = {0: "Not ordered", 1: "Cancelled", 2: "On order"}
PO_DELIVERY_STATUS = {0: "Not delivered", 1: "Part delivered", 2: "Complete"}

# NOMINAL_LEDGER.ACCOUNT_TYPE
NOMINAL_ACCOUNT_TYPE = {1: "Nominal account", 2: "Bank account", 4: "Control account"}

# COMPANY.VAT_CASH (Sage Accounts 2011 and later)
VAT_SCHEME = {0: "Standard VAT", 1: "VAT Cash Accounting", 2: "Flat Rate - Invoice Based", 3: "Flat Rate - Cash Based"}
CASH_BASED_SCHEMES = {1, 3}


def decode(table: dict, value) -> str | None:
    if value is None:
        return None
    try:
        return table.get(int(value), str(value)) if not isinstance(value, str) else table.get(value, value)
    except (TypeError, ValueError):
        return str(value)
