"""The questions a business asks its accounts, answered from Sage 50 data.

Everything here is read-only and computed from documented Sage tables. Amounts are in the
company's base currency. Where a figure is an estimate (VAT3 boxes), the response says so.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from typing import Any, Callable

from . import codes
from .backend import Backend, BackendError, as_date
from .schema import CODED_COLUMNS, JOINS, TABLES
from .sqlguard import check_select

SALES_VAT_TYPES = ("SI", "SC", "BR", "CR", "VR")
PURCHASE_VAT_TYPES = ("PI", "PC", "BP", "CP", "VP")
CREDIT_TYPES = {"SC", "PC"}


OPENING_BALANCE_REF = "O/BAL"  # INV_REF Sage gives opening-balance postings; excluded from period totals


def signed(typ: str, value) -> float:
    """Sage stores credit-type amounts inconsistently (SC rows negative, PC outstanding negative while its net is
    positive), so take the absolute value and apply the sign from the transaction type."""
    v = abs(value or 0.0)
    return -v if typ in codes.REDUCING_TYPES else v


def r2(x: float | None) -> float:
    return round((x or 0.0) + 1e-9, 2)


def parse_date(value: str | None, default: dt.date) -> dt.date:
    if not value:
        return default
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Dates must be YYYY-MM-DD, got {value!r}") from exc


def shift_months(d: dt.date, months: int, last_day: bool = False) -> dt.date:
    idx = d.year * 12 + d.month - 1 + months
    y, m = divmod(idx, 12)
    first = dt.date(y, m + 1, 1)
    end = (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return end if last_day else min(dt.date(y, m + 1, min(d.day, 28)), end).replace(day=min(d.day, end.day))


def previous_period(s: dt.date, e: dt.date) -> tuple[dt.date, dt.date]:
    """Whole months (or month-to-date) compare with the same span of the previous month(s); else same length."""
    if s.day == 1:
        months = (e.year - s.year) * 12 + e.month - s.month + 1
        e_is_month_end = (e + dt.timedelta(days=1)).day == 1
        return shift_months(s, -months), shift_months(e, -months, last_day=e_is_month_end)
    days = (e - s).days
    return s - dt.timedelta(days=days + 1), s - dt.timedelta(days=1)


def vat_period(today: dt.date, which: str | None) -> tuple[dt.date, dt.date]:
    """Irish bi-monthly VAT period: starts 1 Jan, Mar, May, Jul, Sep, Nov (Revenue)."""
    def period_of(d: dt.date) -> tuple[dt.date, dt.date]:
        start_month = d.month - ((d.month - 1) % 2)
        start = dt.date(d.year, start_month, 1)
        nxt = dt.date(d.year + (start_month + 2 > 12), (start_month + 1) % 12 + 1, 1)
        return start, nxt - dt.timedelta(days=1)

    if which in (None, "", "current"):
        return period_of(today)
    if which == "previous":
        return period_of(period_of(today)[0] - dt.timedelta(days=1))
    try:
        y, m = (int(p) for p in which.split("-")[:2])
        return period_of(dt.date(y, m, 1))
    except ValueError as exc:
        raise ValueError('period must be "current", "previous" or "YYYY-MM"') from exc


class Service:
    def __init__(self, backend: Backend, today: Callable[[], dt.date] = dt.date.today,
                 currency: str | None = None) -> None:
        self.db = backend
        self.today = today
        self._currency = currency
        self._names: dict[str, dict[str, str]] = {}

    # ---- helpers ------------------------------------------------------------------------------
    def _company(self) -> dict:
        rows = self.db.select("COMPANY", ["NAME", "ADDRESS_1", "ADDRESS_2", "ADDRESS_3", "ADDRESS_4", "ADDRESS_5",
                                          "COUNTRY_CODE", "VAT_REG_NUMBER", "TELEPHONE", "E_MAIL", "WEB_ADDRESS",
                                          "VAT_CASH", "SALES_AGED_PERIOD_1", "SALES_AGED_PERIOD_2",
                                          "SALES_AGED_PERIOD_3", "SALES_AGED_PERIOD_4", "PURCHASE_AGED_PERIOD_1",
                                          "PURCHASE_AGED_PERIOD_2", "PURCHASE_AGED_PERIOD_3", "PURCHASE_AGED_PERIOD_4"])
        return rows[0] if rows else {}

    def currency(self) -> str | None:
        if self._currency:
            return self._currency
        cc = (self._company().get("COUNTRY_CODE") or "").upper()
        return {"IE": "EUR", "GB": "GBP", "UK": "GBP"}.get(cc)

    def _ledger(self, kind: str) -> str:
        if kind not in ("customer", "supplier"):
            raise ValueError('kind must be "customer" or "supplier"')
        return "SALES_LEDGER" if kind == "customer" else "PURCHASE_LEDGER"

    def _names_for(self, table: str) -> dict[str, str]:
        if table not in self._names:
            key = "ACCOUNT_REF"
            self._names[table] = {r[key]: r.get("NAME") for r in self.db.select(table, [key, "NAME"])}
        return self._names[table]

    def _not_deleted(self, table: str) -> list:
        return [("DELETED_FLAG", "!=", 1)] if self.db.has(table, "DELETED_FLAG") else []

    @staticmethod
    def _sign(typ: str) -> int:
        return -1 if typ in codes.REDUCING_TYPES else 1

    def _meta(self, **extra) -> dict:
        return {"currency": self.currency(), "as_of": self.today().isoformat(), **extra}

    # ---- company ------------------------------------------------------------------------------
    def company_info(self) -> dict:
        c = self._company()
        out = {
            "name": c.get("NAME"),
            "address": ", ".join(str(c[k]) for k in ("ADDRESS_1", "ADDRESS_2", "ADDRESS_3", "ADDRESS_4", "ADDRESS_5")
                                 if c.get(k)),
            "country": c.get("COUNTRY_CODE"), "vat_number": c.get("VAT_REG_NUMBER"),
            "vat_scheme": codes.decode(codes.VAT_SCHEME, c.get("VAT_CASH")),
            "telephone": c.get("TELEPHONE"), "email": c.get("E_MAIL"),
            "counts": {},
            "data_source": self.db.name,
        }
        for label, table in (("customers", "SALES_LEDGER"), ("suppliers", "PURCHASE_LEDGER"), ("stock_items", "STOCK")):
            try:
                out["counts"][label] = len(self.db.select(table, ["ACCOUNT_REF" if "LEDGER" in table else "STOCK_CODE"]))
            except BackendError:
                out["counts"][label] = None
        try:
            dates = [as_date(r["DATE"]) for r in self.db.select("AUDIT_HEADER", ["DATE"])]
            dates = [d for d in dates if d]
            out["transactions"] = {"count": len(dates), "first": min(dates).isoformat() if dates else None,
                                   "last": max(dates).isoformat() if dates else None}
        except BackendError:
            pass
        return {**out, **self._meta()}

    # ---- accounts -----------------------------------------------------------------------------
    ACCOUNT_COLS = ["ACCOUNT_REF", "NAME", "CONTACT_NAME", "TELEPHONE", "E_MAIL", "BALANCE", "CREDIT_LIMIT",
                    "PAYMENT_DUE_DAYS", "ACCOUNT_ON_HOLD", "STATUS_NUMBER", "CREDIT_POS_CODE", "INACTIVE_FLAG",
                    "TURNOVER_YTD", "LAST_INV_DATE", "LAST_PAYMENT_DATE", "AVERAGE_PAY_DAYS", "ADDRESS_1",
                    "ADDRESS_2", "ADDRESS_3", "VAT_REG_NUMBER", "COUNTRY_CODE", "PAYMENT_METHOD_ID",
                    "DATE_ACCOUNT_OPENED", "TERMS"]

    def _account_row(self, r: dict, full: bool = False) -> dict:
        out = {"ref": r.get("ACCOUNT_REF"), "name": r.get("NAME"), "balance": r2(r.get("BALANCE")),
               "credit_limit": r.get("CREDIT_LIMIT"), "on_hold": bool(r.get("ACCOUNT_ON_HOLD")),
               "status": codes.decode(codes.ACCOUNT_STATUS, r.get("STATUS_NUMBER")),
               "contact": r.get("CONTACT_NAME"), "telephone": r.get("TELEPHONE"), "email": r.get("E_MAIL")}
        limit = r.get("CREDIT_LIMIT") or 0
        if limit:
            out["over_credit_limit"] = (r.get("BALANCE") or 0) > limit
            out["credit_used_pct"] = round(100 * (r.get("BALANCE") or 0) / limit)
        if r.get("INACTIVE_FLAG"):
            out["inactive"] = True
        if full:
            out.update({
                "terms_days": r.get("PAYMENT_DUE_DAYS"), "credit_position": codes.decode(codes.CREDIT_POSITION,
                                                                                          r.get("CREDIT_POS_CODE")),
                "turnover_ytd": r.get("TURNOVER_YTD"), "last_invoice": r.get("LAST_INV_DATE"),
                "last_payment": r.get("LAST_PAYMENT_DATE"), "average_days_to_pay": r.get("AVERAGE_PAY_DAYS"),
                "payment_method": codes.decode(codes.PAYMENT_METHOD, r.get("PAYMENT_METHOD_ID")),
                "address": ", ".join(str(r[k]) for k in ("ADDRESS_1", "ADDRESS_2", "ADDRESS_3") if r.get(k)) or None,
                "vat_number": r.get("VAT_REG_NUMBER"), "country": r.get("COUNTRY_CODE"),
                "opened": r.get("DATE_ACCOUNT_OPENED"),
            })
        return {k: v for k, v in out.items() if v not in (None, "")}

    def find_accounts(self, kind: str, search: str | None, include_inactive: bool, limit: int) -> dict:
        table = self._ledger(kind)
        rows = self.db.select(table, self.ACCOUNT_COLS)
        q = (search or "").lower().strip()
        hits = []
        for r in rows:
            if not include_inactive and r.get("INACTIVE_FLAG"):
                continue
            hay = " ".join(str(r.get(k) or "") for k in ("ACCOUNT_REF", "NAME", "CONTACT_NAME", "E_MAIL")).lower()
            if q and q not in hay:
                continue
            hits.append(self._account_row(r))
        hits.sort(key=lambda a: -(a.get("balance") or 0))
        return {"kind": kind, "matches": len(hits), "accounts": hits[:limit], **self._meta()}

    def _ledger_types(self, kind: str) -> tuple[str, ...]:
        return codes.SALES_LEDGER_TYPES if kind == "customer" else codes.PURCHASE_LEDGER_TYPES

    def get_account(self, kind: str, ref: str) -> dict:
        table = self._ledger(kind)
        rows = self.db.select(table, self.ACCOUNT_COLS, [("ACCOUNT_REF", "=", ref.upper())])
        if not rows:
            import difflib
            every = self.db.select(table, ["ACCOUNT_REF", "NAME"])
            by_key = {str(r["ACCOUNT_REF"]).upper(): r for r in every}
            by_key.update({str(r.get("NAME") or "").upper(): r for r in every})
            close = difflib.get_close_matches(ref.upper(), list(by_key), n=5, cutoff=0.6)
            found = list({by_key[k]["ACCOUNT_REF"]: by_key[k] for k in close}.values())
            hint = f" Did you mean: {', '.join(str(a['ACCOUNT_REF']) + ' (' + str(a.get('NAME')) + ')' for a in found)}?" if found else ""
            raise ValueError(f"No {kind} with account reference {ref!r}.{hint}")
        acct = self._account_row(rows[0], full=True)
        types = self._ledger_types(kind)
        trans = self.db.select("AUDIT_HEADER", ["HEADER_NUMBER", "TYPE", "DATE", "DUE_DATE", "INV_REF", "DETAILS",
                                                "GROSS_AMOUNT", "OUTSTANDING", "PAID_STATUS"],
                               [("ACCOUNT_REF", "=", ref.upper()), ("TYPE", "in", types)] + self._not_deleted("AUDIT_HEADER"))
        today = self.today()
        open_items = []
        for t in trans:
            if not t.get("OUTSTANDING"):
                continue
            due = as_date(t.get("DUE_DATE"))
            open_items.append({"type": codes.TRANSACTION_TYPES.get(t["TYPE"], t["TYPE"]), "ref": t.get("INV_REF"),
                               "date": t.get("DATE"), "due": t.get("DUE_DATE"),
                               "gross": r2(abs(t.get("GROSS_AMOUNT") or 0)),
                               "outstanding": r2(signed(t["TYPE"], t["OUTSTANDING"])),
                               "days_overdue": max(0, (today - due).days) if due else None})
        open_items.sort(key=lambda i: i["date"] or "")
        recent = sorted(trans, key=lambda t: (t.get("DATE") or "", t.get("HEADER_NUMBER") or 0), reverse=True)[:10]
        acct["open_items"] = open_items
        acct["open_items_total"] = r2(sum(i["outstanding"] for i in open_items))
        acct["overdue_total"] = r2(sum(i["outstanding"] for i in open_items if (i["days_overdue"] or 0) > 0))
        acct["recent_transactions"] = [{"type": codes.TRANSACTION_TYPES.get(t["TYPE"], t["TYPE"]), "date": t.get("DATE"),
                                        "ref": t.get("INV_REF"), "gross": r2(abs(t.get("GROSS_AMOUNT") or 0))}
                                       for t in recent]
        # Monthly net sales/purchases over the last 12 months, from the transaction lines.
        start = (today.replace(day=1) - dt.timedelta(days=335)).replace(day=1)
        inv, cr = ("SI", "SC") if kind == "customer" else ("PI", "PC")
        lines = self.db.select("AUDIT_SPLIT", ["TYPE", "DATE", "NET_AMOUNT", "INV_REF"],
                               [("ACCOUNT_REF", "=", ref.upper()), ("TYPE", "in", (inv, cr)), ("DATE", ">=", start)]
                               + self._not_deleted("AUDIT_SPLIT"))
        by_month: dict[str, float] = defaultdict(float)
        for ln in lines:
            if ln.get("INV_REF") == OPENING_BALANCE_REF:
                continue
            by_month[str(ln["DATE"])[:7]] += signed(ln["TYPE"], ln.get("NET_AMOUNT"))
        acct["net_by_month_last_12"] = {m: r2(v) for m, v in sorted(by_month.items())}
        if abs(acct["open_items_total"] - acct.get("balance", 0)) > 0.05:
            acct["note"] = "Open items don't add up to the account balance; check for unallocated payments in Sage."
        return {"kind": kind, "account": acct, **self._meta()}

    # ---- ageing -------------------------------------------------------------------------------
    def aged_balances(self, kind: str, basis: str, min_balance: float, top: int) -> dict:
        table = self._ledger(kind)
        if basis not in ("due", "invoice"):
            raise ValueError('basis must be "due" (days overdue) or "invoice" (days since invoice date)')
        comp = self._company()
        prefix = "SALES" if kind == "customer" else "PURCHASE"
        periods = [comp.get(f"{prefix}_AGED_PERIOD_{i}") for i in range(1, 5)]
        periods = [int(p) for p in periods if p] or [30, 60, 90, 120]
        labels = ["current" if basis == "due" else f"0-{periods[0]}"]
        edges = [0 if basis == "due" else periods[0]] + (periods if basis == "due" else periods[1:])
        lo = 1 if basis == "due" else periods[0] + 1
        for e in (periods if basis == "due" else periods[1:]):
            labels.append(f"{lo}-{e}")
            lo = e + 1
        labels.append(f"{lo}+")
        today = self.today()
        rows = self.db.select("AUDIT_HEADER", ["TYPE", "ACCOUNT_REF", "DATE", "DUE_DATE", "INV_REF", "OUTSTANDING",
                                               "GROSS_AMOUNT"],
                              [("TYPE", "in", self._ledger_types(kind)), ("OUTSTANDING", "!=", 0)]
                              + self._not_deleted("AUDIT_HEADER"))
        accounts = {r["ACCOUNT_REF"]: r for r in self.db.select(table, ["ACCOUNT_REF", "NAME", "BALANCE", "CREDIT_LIMIT",
                                                                       "ACCOUNT_ON_HOLD", "STATUS_NUMBER", "TELEPHONE",
                                                                       "CONTACT_NAME"])}
        per: dict[str, dict] = {}
        items = []
        for r in rows:
            ref = r["ACCOUNT_REF"]
            if ref not in accounts:
                continue
            amt = signed(r["TYPE"], r.get("OUTSTANDING"))
            d = as_date(r.get("DUE_DATE") if basis == "due" else r.get("DATE")) or as_date(r.get("DATE"))
            age = (today - d).days if d else 0
            idx = sum(1 for e in edges if age > e)
            a = per.setdefault(ref, {"buckets": [0.0] * len(labels), "oldest_days": None})
            a["buckets"][idx] += amt
            if amt > 0:
                a["oldest_days"] = max(a["oldest_days"] or 0, age)
                items.append({"account": ref, "ref": r.get("INV_REF"), "date": r.get("DATE"), "due": r.get("DUE_DATE"),
                              "outstanding": r2(amt), "days": age})
        out_accounts, totals = [], [0.0] * len(labels)
        mismatches = []
        for ref, a in per.items():
            total = sum(a["buckets"])
            if total < min_balance:
                continue
            acc = accounts[ref]
            row = {"ref": ref, "name": acc.get("NAME"), "total": r2(total),
                   "buckets": {l: r2(v) for l, v in zip(labels, a["buckets"]) if abs(v) >= 0.005},
                   "oldest_days": a["oldest_days"], "contact": acc.get("CONTACT_NAME"), "telephone": acc.get("TELEPHONE")}
            if acc.get("CREDIT_LIMIT") and total > acc["CREDIT_LIMIT"]:
                row["over_credit_limit_by"] = r2(total - acc["CREDIT_LIMIT"])
            if acc.get("ACCOUNT_ON_HOLD"):
                row["on_hold"] = True
            out_accounts.append(row)
            totals = [t + v for t, v in zip(totals, a["buckets"])]
            if acc.get("BALANCE") is not None and abs((acc["BALANCE"] or 0) - total) > 0.05:
                mismatches.append(ref)
        out_accounts.sort(key=lambda x: -x["total"])
        items.sort(key=lambda i: -i["days"])
        overdue_from = 1 if basis == "due" else 2
        result = {
            "kind": kind, "basis": "days past due date" if basis == "due" else "days since transaction date",
            "totals": {l: r2(v) for l, v in zip(labels, totals)}, "grand_total": r2(sum(totals)),
            "overdue_total": r2(sum(totals[overdue_from:])) if basis == "due" else None,
            "accounts": out_accounts[:top], "accounts_with_balance": len(out_accounts),
            "oldest_items": items[:10], **self._meta(),
        }
        if mismatches:
            result["note"] = ("Open items differ from the ledger balance for " + ", ".join(mismatches[:10])
                              + " (often unallocated receipts/payments).")
        return result

    # ---- transactions & documents ---------------------------------------------------------------
    def list_transactions(self, kind: str | None, account: str | None, types: list[str] | None, start: str | None,
                          end: str | None, outstanding_only: bool, search: str | None, limit: int) -> dict:
        today = self.today()
        s, e = parse_date(start, today - dt.timedelta(days=90)), parse_date(end, today)
        where: list = [("DATE", ">=", s), ("DATE", "<=", e)] + self._not_deleted("AUDIT_HEADER")
        wanted = [t.upper() for t in types] if types else None
        if kind:
            wanted = [t for t in (wanted or self._ledger_types(kind)) if t in self._ledger_types(kind)]
        if wanted:
            unknown = [t for t in wanted if t not in codes.TRANSACTION_TYPES]
            if unknown:
                raise ValueError(f"Unknown type(s) {unknown}; valid: {sorted(codes.TRANSACTION_TYPES)}")
            where.append(("TYPE", "in", tuple(wanted)))
        if account:
            where.append(("ACCOUNT_REF", "=", account.upper()))
        if outstanding_only:
            where.append(("OUTSTANDING", "!=", 0))
        rows = self.db.select("AUDIT_HEADER", ["HEADER_NUMBER", "TYPE", "ACCOUNT_REF", "DATE", "DUE_DATE", "INV_REF",
                                               "DETAILS", "GROSS_AMOUNT", "OUTSTANDING", "PAID_STATUS", "BANK_CODE"],
                              where)
        q = (search or "").lower()
        if q:
            rows = [r for r in rows if q in f"{r.get('INV_REF') or ''} {r.get('DETAILS') or ''}".lower()]
        rows.sort(key=lambda r: (r.get("DATE") or "", r.get("HEADER_NUMBER") or 0), reverse=True)
        out = [{"type": r["TYPE"], "type_name": codes.TRANSACTION_TYPES.get(r["TYPE"], r["TYPE"]),
                "account": r.get("ACCOUNT_REF"), "date": r.get("DATE"), "due": r.get("DUE_DATE"), "ref": r.get("INV_REF"),
                "details": r.get("DETAILS"), "gross": r2(abs(r.get("GROSS_AMOUNT") or 0)),
                "outstanding": r2(signed(r["TYPE"], r.get("OUTSTANDING"))),
                "paid_status": codes.PAID_STATUS.get(r.get("PAID_STATUS") or "", "Paid" if not r.get("OUTSTANDING") else None)}
               for r in rows[:limit]]
        return {"from": s.isoformat(), "to": e.isoformat(), "matches": len(rows), "transactions": out,
                "total_gross": r2(sum(abs(r.get("GROSS_AMOUNT") or 0) for r in rows)), **self._meta()}

    def get_invoice(self, number: int) -> dict:
        heads = self.db.select("INVOICE", ["INVOICE_NUMBER", "INVOICE_DATE", "ACCOUNT_REF", "NAME", "INVOICE_TYPE_CODE",
                                           "POSTED_CODE", "INVOICE_GROSS", "CUST_ORDER_NUMBER", "PAYMENT_DUE_DATE",
                                           "TAKEN_BY", "NOTES_1", "QUOTE_STATUS_ID"],
                               [("INVOICE_NUMBER", "=", int(number))])
        if not heads:
            raise ValueError(f"No invoice or credit note number {number} in Sage's invoicing module.")
        h = heads[0]
        items = self.db.select("INVOICE_ITEM", ["ITEM_NUMBER", "STOCK_CODE", "DESCRIPTION", "QUANTITY", "UNIT_PRICE",
                                                "DISCOUNT_AMOUNT", "NET_AMOUNT", "TAX_CODE", "NOMINAL_CODE"],
                               [("INVOICE_NUMBER", "=", int(number))])
        lines = []
        for it in sorted(items, key=lambda i: i.get("ITEM_NUMBER") or 0):
            net = it.get("NET_AMOUNT")
            if net is None:
                net = (it.get("QUANTITY") or 0) * (it.get("UNIT_PRICE") or 0) - (it.get("DISCOUNT_AMOUNT") or 0)
            lines.append({"stock_code": it.get("STOCK_CODE"), "description": it.get("DESCRIPTION"),
                          "quantity": it.get("QUANTITY"), "unit_price": it.get("UNIT_PRICE"), "net": r2(net),
                          "tax_code": it.get("TAX_CODE")})
        paid = self.db.select("AUDIT_HEADER", ["TYPE", "OUTSTANDING", "GROSS_AMOUNT", "PAID_STATUS"],
                              [("INV_REF", "=", str(number)), ("TYPE", "in", ("SI", "SC"))] + self._not_deleted("AUDIT_HEADER"))
        out = {"number": h["INVOICE_NUMBER"], "type": codes.decode(codes.INVOICE_TYPE, h.get("INVOICE_TYPE_CODE")),
               "date": h.get("INVOICE_DATE"), "account": h.get("ACCOUNT_REF"), "name": h.get("NAME"),
               "gross": r2(h.get("INVOICE_GROSS")), "net": r2(sum(l["net"] for l in lines)),
               "customer_order": h.get("CUST_ORDER_NUMBER"), "due": h.get("PAYMENT_DUE_DATE"),
               "posted": bool(h.get("POSTED_CODE")) if h.get("POSTED_CODE") is not None else None,
               "notes": h.get("NOTES_1"), "lines": lines}
        if paid:
            p = paid[0]
            out["outstanding"] = r2(abs(p.get("OUTSTANDING") or 0))
            out["payment_status"] = "Paid" if not p.get("OUTSTANDING") else codes.PAID_STATUS.get(p.get("PAID_STATUS"), "Outstanding")
        return {k: v for k, v in out.items() if v not in (None, "")} | self._meta()

    # ---- sales & purchases ---------------------------------------------------------------------
    def _period(self, start: str | None, end: str | None) -> tuple[dt.date, dt.date]:
        today = self.today()
        s = parse_date(start, today.replace(day=1))
        e = parse_date(end, today)
        if s > e:
            raise ValueError("start must be on or before end")
        return s, e

    def _ledger_totals(self, inv: str, cr: str, s: dt.date, e: dt.date) -> list[dict]:
        rows = self.db.select("AUDIT_SPLIT", ["TYPE", "ACCOUNT_REF", "DATE", "NOMINAL_CODE", "NET_AMOUNT", "TAX_AMOUNT",
                                              "INV_REF"],
                              [("TYPE", "in", (inv, cr)), ("DATE", ">=", s), ("DATE", "<=", e)]
                              + self._not_deleted("AUDIT_SPLIT"))
        return [r for r in rows if r.get("INV_REF") != OPENING_BALANCE_REF]

    def _summary(self, kind: str, start, end, group_by: str, top: int, compare: bool) -> dict:
        inv, cr = ("SI", "SC") if kind == "sales" else ("PI", "PC")
        s, e = self._period(start, end)
        if group_by == "product" and kind == "sales":
            return self._sales_by_product(s, e, top)
        allowed = ("month", "customer" if kind == "sales" else "supplier", "nominal")
        if group_by not in allowed:
            raise ValueError(f"group_by must be one of {allowed + (('product',) if kind == 'sales' else ())}")
        rows = self._ledger_totals(inv, cr, s, e)
        names = self._names_for("SALES_LEDGER" if kind == "sales" else "PURCHASE_LEDGER")
        noms = self._names_for("NOMINAL_LEDGER")
        groups: dict[str, dict] = {}
        for r in rows:
            if group_by == "month":
                key, label = str(r["DATE"])[:7], None
            elif group_by == "nominal":
                key, label = r.get("NOMINAL_CODE"), noms.get(r.get("NOMINAL_CODE"))
            else:
                key, label = r.get("ACCOUNT_REF"), names.get(r.get("ACCOUNT_REF"))
            g = groups.setdefault(key, {"key": key, "name": label, "net": 0.0, "vat": 0.0, "invoices": 0, "credits": 0})
            g["net"] += signed(r["TYPE"], r.get("NET_AMOUNT"))
            g["vat"] += signed(r["TYPE"], r.get("TAX_AMOUNT"))
        counts = self.db.select("AUDIT_HEADER", ["TYPE", "ACCOUNT_REF", "DATE", "INV_REF"],
                                [("TYPE", "in", (inv, cr)), ("DATE", ">=", s), ("DATE", "<=", e)]
                                + self._not_deleted("AUDIT_HEADER"))
        counts = [c for c in counts if c.get("INV_REF") != OPENING_BALANCE_REF]
        for c in counts:
            key = (str(c["DATE"])[:7] if group_by == "month" else c.get("ACCOUNT_REF") if group_by != "nominal" else None)
            if key in groups:
                groups[key]["invoices" if c["TYPE"] == inv else "credits"] += 1
        out = sorted(groups.values(), key=(lambda g: g["key"]) if group_by == "month" else (lambda g: -g["net"]))
        for g in out:
            g["net"], g["vat"] = r2(g["net"]), r2(g["vat"])
            g["gross"] = r2(g["net"] + g["vat"])
            if g["name"] is None:
                del g["name"]
            if group_by == "nominal":
                del g["invoices"], g["credits"]
        total_net = r2(sum(g["net"] for g in out))
        result = {"kind": kind, "from": s.isoformat(), "to": e.isoformat(), "group_by": group_by,
                  "total_net": total_net, "total_vat": r2(sum(g["vat"] for g in out)),
                  "invoice_count": sum(1 for c in counts if c["TYPE"] == inv),
                  "credit_count": sum(1 for c in counts if c["TYPE"] == cr),
                  "groups": out if group_by == "month" else out[:top], "group_count": len(out),
                  "method": f"Net of {inv} minus {cr} transaction lines in the audit trail, by transaction date.",
                  **self._meta()}
        if compare:
            ps, pe = previous_period(s, e)
            try:
                ly_s, ly_e = s.replace(year=s.year - 1), e.replace(year=e.year - 1)
            except ValueError:  # 29 Feb
                ly_s, ly_e = s - dt.timedelta(days=365), e - dt.timedelta(days=365)

            def tot(a, b):
                return r2(sum(signed(r["TYPE"], r.get("NET_AMOUNT")) for r in self._ledger_totals(inv, cr, a, b)))

            prev, ly = tot(ps, pe), tot(ly_s, ly_e)
            result["compare"] = {
                "previous_period": {"from": ps.isoformat(), "to": pe.isoformat(), "net": prev,
                                    "change_pct": round(100 * (total_net - prev) / prev, 1) if prev else None},
                "same_period_last_year": {"from": ly_s.isoformat(), "to": ly_e.isoformat(), "net": ly,
                                          "change_pct": round(100 * (total_net - ly) / ly, 1) if ly else None},
            }
        return result

    def _sales_by_product(self, s: dt.date, e: dt.date, top: int) -> dict:
        heads = self.db.select("INVOICE", ["INVOICE_NUMBER", "INVOICE_DATE", "INVOICE_TYPE_CODE"],
                               [("INVOICE_DATE", ">=", s), ("INVOICE_DATE", "<=", e)])
        kinds = {h["INVOICE_NUMBER"]: h.get("INVOICE_TYPE_CODE") for h in heads
                 if h.get("INVOICE_TYPE_CODE") in codes.INVOICE_TYPES_REAL | codes.CREDIT_NOTE_TYPES
                 or h.get("INVOICE_TYPE_CODE") is None}
        items = self.db.select("INVOICE_ITEM", ["INVOICE_NUMBER", "STOCK_CODE", "DESCRIPTION", "QUANTITY", "UNIT_PRICE",
                                                "DISCOUNT_AMOUNT", "NET_AMOUNT"])
        stock = {r["STOCK_CODE"]: r for r in self.db.select("STOCK", ["STOCK_CODE", "DESCRIPTION", "LAST_PURCHASE_PRICE",
                                                                      "STOCK_CAT_NAME"])}
        groups: dict[str, dict] = {}
        for it in items:
            if it["INVOICE_NUMBER"] not in kinds:
                continue
            sign = -1 if kinds[it["INVOICE_NUMBER"]] in codes.CREDIT_NOTE_TYPES else 1
            net = it.get("NET_AMOUNT")
            if net is None:
                net = (it.get("QUANTITY") or 0) * (it.get("UNIT_PRICE") or 0) - (it.get("DISCOUNT_AMOUNT") or 0)
            code = it.get("STOCK_CODE") or "(no stock code)"
            g = groups.setdefault(code, {"stock_code": code, "description": it.get("DESCRIPTION"), "quantity": 0.0,
                                         "net": 0.0})
            g["quantity"] += sign * (it.get("QUANTITY") or 0)
            g["net"] += sign * net
        for code, g in groups.items():
            st = stock.get(code)
            g["net"] = r2(g["net"])
            g["quantity"] = round(g["quantity"], 2)
            if st:
                g["category"] = st.get("STOCK_CAT_NAME")
                cost = st.get("LAST_PURCHASE_PRICE")
                if cost and g["quantity"] > 0 and g["net"] > 0:
                    g["est_margin_pct"] = round(100 * (g["net"] - cost * g["quantity"]) / g["net"], 1)
        out = sorted(groups.values(), key=lambda g: -g["net"])
        ledger = r2(sum(signed(r["TYPE"], r.get("NET_AMOUNT")) for r in self._ledger_totals("SI", "SC", s, e)))
        total = r2(sum(g["net"] for g in out))
        return {"kind": "sales", "from": s.isoformat(), "to": e.isoformat(), "group_by": "product",
                "total_net": total, "products": out[:top], "product_count": len(out),
                "ledger_net_for_comparison": ledger,
                "coverage_note": ("Product figures come from invoices raised in Sage's invoicing module; invoices "
                                  "posted as batch entries have no product lines.") if abs(ledger - total) > 1 else None,
                "margin_note": "est_margin_pct uses each product's last purchase price, so it's a rough guide.",
                **self._meta()}

    def sales_summary(self, start, end, group_by, top, compare) -> dict:
        return self._summary("sales", start, end, group_by, top, compare)

    def purchases_summary(self, start, end, group_by, top, compare) -> dict:
        return self._summary("purchases", start, end, group_by, top, compare)

    # ---- stock ------------------------------------------------------------------------------------
    def stock(self, search: str | None, category: str | None, low_only: bool, include_non_stock: bool,
              not_sold_for_days: int | None, limit: int) -> dict:
        rows = self.db.select("STOCK", ["STOCK_CODE", "DESCRIPTION", "STOCK_CAT_NAME", "QTY_IN_STOCK", "QTY_ALLOCATED",
                                        "QTY_ON_ORDER", "QTY_REORDER_LEVEL", "QTY_REORDER", "SALES_PRICE",
                                        "LAST_PURCHASE_PRICE", "LAST_SALE_DATE", "LAST_PURCHASE_DATE", "PURCHASE_REF",
                                        "LOCATION", "IGNORE_STK_LVL_FLAG", "INACTIVE_FLAG", "UNIT_OF_SALE"])
        today = self.today()
        q, cat = (search or "").lower(), (category or "").lower()
        out = []
        for r in rows:
            if r.get("INACTIVE_FLAG"):
                continue
            item_type = r.get("IGNORE_STK_LVL_FLAG") or 0
            if item_type and not include_non_stock:
                continue
            if q and q not in f"{r.get('STOCK_CODE')} {r.get('DESCRIPTION')}".lower():
                continue
            if cat and cat not in str(r.get("STOCK_CAT_NAME") or "").lower():
                continue
            in_stock, alloc = r.get("QTY_IN_STOCK") or 0, r.get("QTY_ALLOCATED") or 0
            on_order, level = r.get("QTY_ON_ORDER") or 0, r.get("QTY_REORDER_LEVEL") or 0
            free = in_stock - alloc
            low = item_type == 0 and level > 0 and free <= level
            last_sale = as_date(r.get("LAST_SALE_DATE"))
            idle = (today - last_sale).days if last_sale else None
            if low_only and not low:
                continue
            if not_sold_for_days is not None and idle is not None and idle < not_sold_for_days:
                continue
            item = {"code": r.get("STOCK_CODE"), "description": r.get("DESCRIPTION"), "category": r.get("STOCK_CAT_NAME"),
                    "in_stock": in_stock, "allocated": alloc, "free": free, "on_order": on_order,
                    "reorder_level": level or None, "reorder_qty": r.get("QTY_REORDER") or None,
                    "below_reorder_level": low or None,
                    "covered_by_orders": (free + on_order > level) if low else None,
                    "sales_price": r.get("SALES_PRICE"), "last_cost": r.get("LAST_PURCHASE_PRICE"),
                    "supplier": r.get("PURCHASE_REF"), "last_sold": r.get("LAST_SALE_DATE"), "days_since_sold": idle}
            price, cost = r.get("SALES_PRICE") or 0, r.get("LAST_PURCHASE_PRICE") or 0
            if price and cost:
                item["margin_pct"] = round(100 * (price - cost) / price, 1)
            if item_type:
                item["item_type"] = codes.decode(codes.STOCK_ITEM_TYPE, item_type)
            out.append({k: v for k, v in item.items() if v is not None})
        out.sort(key=lambda i: (not i.get("below_reorder_level", False), i["code"] or ""))
        return {"matches": len(out), "items": out[:limit],
                "stock_value_at_last_cost": r2(sum((i.get("in_stock") or 0) * (i.get("last_cost") or 0) for i in out)),
                "method": "free = in stock - allocated; low when free <= re-order level (stock items only).",
                **self._meta()}

    # ---- orders -----------------------------------------------------------------------------------
    def open_orders(self, kind: str, include_quotes: bool, account: str | None, limit: int) -> dict:
        today = self.today()
        if kind == "sales":
            where = [("ORDER_TYPE_CODE", "in", (0, 9) if include_quotes else (0,)), ("DESPATCH_STATUS_CODE", "!=", 2)]
            if account:
                where.append(("ACCOUNT_REF", "=", account.upper()))
            heads = self.db.select("SALES_ORDER", ["ORDER_NUMBER", "ORDER_DATE", "ACCOUNT_REF", "NAME", "ORDER_TYPE_CODE",
                                                   "ALLOCATE_STATUS_CODE", "DESPATCH_STATUS_CODE", "INVOICE_GROSS",
                                                   "CUST_ORDER_NUMBER", "DESPATCH_DATE"], where)
            heads = [h for h in heads if h.get("ALLOCATE_STATUS_CODE") != 3]  # 3 = cancelled
            items = self.db.select("SOP_ITEM", ["ORDER_NUMBER", "STOCK_CODE", "DESCRIPTION", "QTY_ORDER", "QTY_DESPATCH",
                                                "QTY_ALLOCATED", "UNIT_PRICE"])
            sent_key = "QTY_DESPATCH"
        elif kind == "purchase":
            where = [("ORDER_STATUS_CODE", "!=", 1), ("DELIVERY_STATUS_CODE", "!=", 2)]
            if account:
                where.append(("ACCOUNT_REF", "=", account.upper()))
            heads = self.db.select("PURCHASE_ORDER", ["ORDER_NUMBER", "ORDER_DATE", "DELIVERY_DATE", "ACCOUNT_REF", "NAME",
                                                      "ORDER_STATUS_CODE", "DELIVERY_STATUS_CODE", "INVOICE_GROSS",
                                                      "GROSS_AMOUNT", "REFERENCE"], where)
            items = self.db.select("POP_ITEM", ["ORDER_NUMBER", "STOCK_CODE", "DESCRIPTION", "QTY_ORDER", "QTY_DELIVERED",
                                                "UNIT_PRICE"])
            sent_key = "QTY_DELIVERED"
        else:
            raise ValueError('kind must be "sales" or "purchase"')
        by_order: dict[Any, list] = defaultdict(list)
        for it in items:
            by_order[it["ORDER_NUMBER"]].append(it)
        out = []
        for h in sorted(heads, key=lambda h: h.get("ORDER_DATE") or ""):
            lines = [{"stock_code": i.get("STOCK_CODE"), "description": i.get("DESCRIPTION"), "ordered": i.get("QTY_ORDER"),
                      "outstanding": (i.get("QTY_ORDER") or 0) - (i.get(sent_key) or 0)}
                     for i in by_order.get(h["ORDER_NUMBER"], [])]
            o = {"number": h["ORDER_NUMBER"], "date": h.get("ORDER_DATE"), "account": h.get("ACCOUNT_REF"),
                 "name": h.get("NAME"), "gross": r2(h.get("INVOICE_GROSS") or h.get("GROSS_AMOUNT")),
                 "lines": [l for l in lines if l["outstanding"]] or lines}
            if kind == "sales":
                o["type"] = codes.decode(codes.SALES_ORDER_TYPE, h.get("ORDER_TYPE_CODE"))
                o["allocation"] = codes.decode(codes.ALLOCATE_STATUS, h.get("ALLOCATE_STATUS_CODE"))
                o["despatch"] = codes.decode(codes.DESPATCH_STATUS, h.get("DESPATCH_STATUS_CODE"))
                o["customer_order"] = h.get("CUST_ORDER_NUMBER")
            else:
                o["status"] = codes.decode(codes.PO_ORDER_STATUS, h.get("ORDER_STATUS_CODE"))
                o["delivery"] = codes.decode(codes.PO_DELIVERY_STATUS, h.get("DELIVERY_STATUS_CODE"))
                o["due"] = h.get("DELIVERY_DATE")
                due = as_date(h.get("DELIVERY_DATE"))
                if due and due < today:
                    o["days_late"] = (today - due).days
            out.append({k: v for k, v in o.items() if v not in (None, "")})
        return {"kind": kind, "open_orders": len(out), "orders": out[:limit],
                "total_gross": r2(sum(o.get("gross") or 0 for o in out)), **self._meta()}

    # ---- VAT ---------------------------------------------------------------------------------------
    def vat_summary(self, period: str | None, start: str | None, end: str | None, unreconciled_only: bool) -> dict:
        if start or end:
            s, e = self._period(start, end)
        else:
            s, e = vat_period(self.today(), period)
        flag_col = next((c for c in ("VAT_FLAG_CODE", "VAT_FLAG") if self.db.has("AUDIT_SPLIT", c)), None)
        rows = self.db.select("AUDIT_SPLIT", ["TYPE", "DATE", "TAX_CODE", "NET_AMOUNT", "TAX_AMOUNT", "INV_REF"]
                              + ([flag_col] if flag_col else []),
                              [("DATE", ">=", s), ("DATE", "<=", e),
                               ("TYPE", "in", SALES_VAT_TYPES + PURCHASE_VAT_TYPES + ("JD", "JC"))]
                              + self._not_deleted("AUDIT_SPLIT"))
        rows = [r for r in rows if r.get("INV_REF") != OPENING_BALANCE_REF]
        reconciled = 0
        if flag_col:
            reconciled = sum(1 for r in rows if str(r.get(flag_col) or "0") not in ("0", "N", ""))
            if unreconciled_only:
                rows = [r for r in rows if str(r.get(flag_col) or "0") in ("0", "N", "")]
        sides = {"sales": defaultdict(lambda: {"net": 0.0, "vat": 0.0, "lines": 0}),
                 "purchases": defaultdict(lambda: {"net": 0.0, "vat": 0.0, "lines": 0})}
        journals_with_vat = 0
        for r in rows:
            typ = r["TYPE"]
            if typ in ("JD", "JC"):
                journals_with_vat += 1 if r.get("TAX_AMOUNT") else 0
                continue
            side = "sales" if typ in SALES_VAT_TYPES else "purchases"
            g = sides[side][r.get("TAX_CODE") or "?"]
            g["net"] += signed(typ, r.get("NET_AMOUNT"))
            g["vat"] += signed(typ, r.get("TAX_AMOUNT"))
            g["lines"] += 1
        out_sides = {}
        for side, groups in sides.items():
            out_sides[side] = {code: {"net": r2(g["net"]), "vat": r2(g["vat"]), "lines": g["lines"],
                                      "effective_rate_pct": round(100 * g["vat"] / g["net"], 2) if g["net"] else None}
                               for code, g in sorted(groups.items())}
        t1 = r2(sum(g["vat"] for g in out_sides["sales"].values()))
        t2 = r2(sum(g["vat"] for g in out_sides["purchases"].values()))
        notes = ["Estimate from the audit trail for checking, not a filed return: compare with Sage's own VAT "
                 "Return before submitting to Revenue.",
                 "E1, E2, ES1, ES2 and PA1 depend on how this company's tax codes are set up, so they aren't "
                 "calculated; the totals by tax code show what feeds them."]
        scheme = self._company().get("VAT_CASH")
        if scheme is not None and int(scheme) in codes.CASH_BASED_SCHEMES:
            notes.insert(0, f"This company uses {codes.VAT_SCHEME.get(int(scheme))}: VAT is due on receipts and "
                            "payments, so these invoice-date figures will differ from the return.")
        if journals_with_vat:
            notes.append(f"{journals_with_vat} journal line(s) carry VAT and aren't included above.")
        if flag_col and reconciled and not unreconciled_only:
            notes.append(f"{reconciled} line(s) in this range are already flagged as VAT reconciled (included in a "
                         "previous return).")
        due = (e.replace(day=1) + dt.timedelta(days=32)).replace(day=19)
        return {"from": s.isoformat(), "to": e.isoformat(), "by_tax_code": out_sides,
                "vat3_estimate": {"T1_vat_on_sales": t1, "T2_vat_on_purchases": t2,
                                  "T3_payable": r2(t1 - t2) if t1 >= t2 else 0.0,
                                  "T4_repayable": r2(t2 - t1) if t2 > t1 else 0.0},
                "return_due": {"date": due.isoformat(), "ros_file_and_pay": due.replace(day=23).isoformat(),
                               "rule": "19th of the month after the period; 23rd if filed and paid through ROS (Revenue)."},
                "notes": notes, **self._meta()}

    # ---- nominal --------------------------------------------------------------------------------
    def nominal_balances(self, search: str | None, account_type: str | None, include_zero: bool) -> dict:
        rows = self.db.select("NOMINAL_LEDGER", ["ACCOUNT_REF", "NAME", "ACCOUNT_TYPE", "BALANCE"])
        q = (search or "").lower()
        out = []
        for r in rows:
            typ = codes.decode(codes.NOMINAL_ACCOUNT_TYPE, r.get("ACCOUNT_TYPE"))
            if q and q not in f"{r.get('ACCOUNT_REF')} {r.get('NAME')}".lower():
                continue
            if account_type and (typ or "").lower().split()[0] != account_type.lower():
                continue
            if not include_zero and not r.get("BALANCE"):
                continue
            out.append({"code": r.get("ACCOUNT_REF"), "name": r.get("NAME"), "type": typ, "balance": r2(r.get("BALANCE"))})
        out.sort(key=lambda x: x["code"] or "")
        return {"accounts": out, "count": len(out),
                "note": "Current balances as stored by Sage (debits positive, credits negative).", **self._meta()}

    # ---- schema & ad-hoc -----------------------------------------------------------------------
    def describe_data(self, table: str | None) -> dict:
        if not table:
            present = set(self.db.tables())
            return {"key_tables": {t: d for t, d in TABLES.items() if t in present or not present},
                    "other_tables": sorted(present - set(TABLES)),
                    "joins": [f"{a} = {b}" for a, b in JOINS],
                    "tip": "Call describe_data with a table name to see its columns."}
        t = table.upper()
        cols = self.db.column_info(t)
        if not cols:
            raise ValueError(f"No table {t}. Call describe_data without a table to list them.")
        coded = {k.split(".")[1]: v for k, v in CODED_COLUMNS.items() if k.startswith(t + ".")}
        decode_tables = {}
        for col, ref in coded.items():
            decode_tables[col] = getattr(codes, ref.split(".")[1])
        return {"table": t, "description": TABLES.get(t), "columns": cols,
                "coded_values": {c: {str(k): v for k, v in m.items()} for c, m in decode_tables.items()},
                "joins": [f"{a} = {b}" for a, b in JOINS if a.startswith(t + ".") or b.startswith(t + ".")]}

    def query(self, sql: str, max_rows: int) -> dict:
        safe = check_select(sql)
        rows = self.db.fetch(safe, max_rows=max_rows + 1)
        return {"rows": rows[:max_rows], "row_count": min(len(rows), max_rows), "truncated": len(rows) > max_rows,
                "note": "Read-only query against Sage's ODBC driver. Dates in ODBC use {d 'YYYY-MM-DD'}."}
