"""A fictional Irish catering supplier (food, wine, packaging), served from SQLite with Sage 50's table and
column names, so the server, tests and evals run without Sage or Windows.

Every table and column used here is documented by Sage (docs/official_columns.json and the
KB articles in docs/SOURCES.md). The company, people and figures are invented.
"""

from __future__ import annotations

import datetime as dt
import random
import re
import sqlite3
from collections import defaultdict

from .backend import Backend

SCHEMA = {
    "COMPANY": ["NAME", "ADDRESS_1", "ADDRESS_2", "ADDRESS_3", "COUNTRY_CODE", "VAT_REG_NUMBER", "TELEPHONE",
                "E_MAIL", "VAT_CASH", "SALES_AGED_PERIOD_1", "SALES_AGED_PERIOD_2", "SALES_AGED_PERIOD_3",
                "SALES_AGED_PERIOD_4", "PURCHASE_AGED_PERIOD_1", "PURCHASE_AGED_PERIOD_2", "PURCHASE_AGED_PERIOD_3",
                "PURCHASE_AGED_PERIOD_4"],
    "SALES_LEDGER": ["ACCOUNT_REF", "NAME", "ADDRESS_1", "ADDRESS_2", "CONTACT_NAME", "TELEPHONE", "E_MAIL",
                     "BALANCE", "CREDIT_LIMIT", "PAYMENT_DUE_DAYS", "ACCOUNT_ON_HOLD", "STATUS_NUMBER",
                     "CREDIT_POS_CODE", "INACTIVE_FLAG", "TURNOVER_YTD", "LAST_INV_DATE", "LAST_PAYMENT_DATE",
                     "AVERAGE_PAY_DAYS", "VAT_REG_NUMBER", "COUNTRY_CODE", "PAYMENT_METHOD_ID",
                     "DATE_ACCOUNT_OPENED"],
    "PURCHASE_LEDGER": ["ACCOUNT_REF", "NAME", "ADDRESS_1", "ADDRESS_2", "CONTACT_NAME", "TELEPHONE", "E_MAIL",
                        "BALANCE", "CREDIT_LIMIT", "PAYMENT_DUE_DAYS", "ACCOUNT_ON_HOLD", "STATUS_NUMBER",
                        "INACTIVE_FLAG", "TURNOVER_YTD", "LAST_INV_DATE", "VAT_REG_NUMBER", "COUNTRY_CODE"],
    "AUDIT_HEADER": ["HEADER_NUMBER", "TRAN_NUMBER", "TYPE", "ACCOUNT_REF", "DATE", "DUE_DATE", "INV_REF",
                     "DETAILS", "GROSS_AMOUNT", "OUTSTANDING", "PAID_STATUS", "DELETED_FLAG", "BANK_CODE"],
    "AUDIT_SPLIT": ["HEADER_NUMBER", "SPLIT_NUMBER", "TRAN_NUMBER", "TYPE", "ACCOUNT_REF", "DATE", "NOMINAL_CODE",
                    "DETAILS", "NET_AMOUNT", "TAX_AMOUNT", "GROSS_AMOUNT", "TAX_CODE", "OUTSTANDING", "PAID_FLAG",
                    "DELETED_FLAG", "VAT_FLAG_CODE", "INV_REF"],
    "NOMINAL_LEDGER": ["ACCOUNT_REF", "NAME", "ACCOUNT_TYPE", "BALANCE"],
    "STOCK": ["STOCK_CODE", "DESCRIPTION", "STOCK_CAT_NAME", "QTY_IN_STOCK", "QTY_ALLOCATED", "QTY_ON_ORDER",
              "QTY_REORDER_LEVEL", "QTY_REORDER", "SALES_PRICE", "LAST_PURCHASE_PRICE", "LAST_PURCHASE_DATE",
              "LAST_SALE_DATE", "PURCHASE_REF", "LOCATION", "IGNORE_STK_LVL_FLAG", "INACTIVE_FLAG", "TAX_CODE",
              "NOMINAL_CODE", "UNIT_OF_SALE"],
    "INVOICE": ["INVOICE_NUMBER", "INVOICE_DATE", "ACCOUNT_REF", "NAME", "INVOICE_TYPE_CODE", "POSTED_CODE",
                "INVOICE_GROSS", "CUST_ORDER_NUMBER", "PAYMENT_DUE_DATE", "TAKEN_BY", "NOTES_1"],
    "INVOICE_ITEM": ["INVOICE_NUMBER", "ITEM_NUMBER", "STOCK_CODE", "DESCRIPTION", "QUANTITY", "UNIT_PRICE",
                     "DISCOUNT_AMOUNT", "TAX_CODE", "NOMINAL_CODE"],
    "SALES_ORDER": ["ORDER_NUMBER", "ORDER_DATE", "ACCOUNT_REF", "NAME", "ORDER_TYPE_CODE", "ALLOCATE_STATUS_CODE",
                    "DESPATCH_STATUS_CODE", "DESPATCH_DATE", "INVOICE_GROSS", "CUST_ORDER_NUMBER"],
    "SOP_ITEM": ["ORDER_NUMBER", "ITEM_NUMBER", "STOCK_CODE", "DESCRIPTION", "QTY_ORDER", "QTY_DESPATCH",
                 "QTY_ALLOCATED", "UNIT_PRICE"],
    "PURCHASE_ORDER": ["ORDER_NUMBER", "ORDER_DATE", "DELIVERY_DATE", "ACCOUNT_REF", "NAME", "ORDER_STATUS_CODE",
                       "DELIVERY_STATUS_CODE", "INVOICE_GROSS", "REFERENCE"],
    "POP_ITEM": ["ORDER_NUMBER", "ITEM_NUMBER", "STOCK_CODE", "DESCRIPTION", "QTY_ORDER", "QTY_DELIVERED",
                 "UNIT_PRICE"],
}

# Demo tax codes and their rates (Irish rates per Revenue: 23 / 13.5 / 9 / 0).
DEMO_TAX = {"T0": 0.0, "T1": 0.23, "T2": 0.0, "T3": 0.135, "T4": 0.09}

CUSTOMERS = [
    # ref, name, contact, credit limit, terms, size (avg monthly spend), payer (days late spread)
    ("ATLANTIC", "Atlantic Way Hotel", "Niamh Brennan", 25000, 30, 9000, 5),
    ("HARBOUR", "Harbour View Restaurant", "Ciaran Moloney", 8000, 30, 3200, 8),
    ("OLDFORGE", "The Old Forge Bistro", "Aoife Kelleher", 5000, 30, 1800, 3),
    ("LAKESIDE", "Lakeside Lodge", "Declan Fitzgerald", 10000, 30, 4100, 12),
    ("BURREN", "Burren Rock Hotel", "Sinead O'Connell", 6000, 30, 2600, 0),
    ("MARKETCAFE", "Market Street Cafe", "Tomas Walsh", 3000, 14, 900, 2),
    ("CLIFFTOP", "Clifftop Golf Club", "Mairead Daly", 7000, 30, 2200, 6),
    ("GRANARY", "The Granary Deli", "Padraig Sheehan", 4000, 30, 1500, 4),
    ("SEASALT", "Sea Salt Seafood Bar", "Eimear Quinn", 5000, 30, 2000, 10),
    ("HILLSIDE", "Hillside Nursing Home", "Brendan Murphy", 6000, 30, 2400, 1),
    ("RIVERBANK", "Riverbank Gastropub", "Orla Cronin", 6000, 30, 2700, 15),
    ("TOWNHALL", "Town Hall Catering", "Kevin Lynch", 9000, 30, 3500, 7),
]
SUPPLIERS = [
    ("BODEGASUR", "Bodegas del Sur SL", "Spain", "ES"),
    ("ALIMENTA", "Alimentari Toscani Srl", "Italy", "IT"),
    ("MIDDAIRY", "Midlands Dairy Co-op", "Co. Westmeath", "IE"),
    ("PACKRITE", "PackRite Packaging Ltd", "Cork", "IE"),
    ("POWERCO", "PowerCo Energy", "Dublin", "IE"),
]
STOCK = [
    # code, description, category, cost, price, tax, nominal, supplier, qty_in, allocated, reorder_level, reorder_qty
    ("RIOJA-CR", "Rioja Crianza 75cl", "Wine", 7.20, 12.50, "T1", "4010", "BODEGASUR", 40, 32, 60, 120),
    ("RIOJA-RS", "Rioja Reserva 75cl", "Wine", 10.80, 18.90, "T1", "4010", "BODEGASUR", 85, 10, 36, 72),
    ("ALBARINO", "Albarino Rias Baixas 75cl", "Wine", 8.40, 14.60, "T1", "4010", "BODEGASUR", 22, 18, 24, 48),
    ("CAVA-BR", "Cava Brut 75cl", "Wine", 6.10, 10.90, "T1", "4010", "BODEGASUR", 140, 20, 48, 96),
    ("CHIANTI", "Chianti Classico 75cl", "Wine", 9.30, 16.20, "T1", "4010", "ALIMENTA", 64, 12, 36, 72),
    ("PROSECCO", "Prosecco DOC 75cl", "Wine", 6.70, 11.80, "T1", "4010", "ALIMENTA", 96, 24, 48, 96),
    ("OLIVE-OIL", "Extra Virgin Olive Oil 5L", "Food", 31.00, 46.00, "T0", "4000", "ALIMENTA", 30, 6, 12, 24),
    ("PARMIGIANO", "Parmigiano Reggiano 1kg", "Food", 18.50, 27.90, "T0", "4000", "ALIMENTA", 14, 9, 10, 20),
    ("MANCHEGO", "Manchego Curado 1kg", "Food", 16.20, 24.50, "T0", "4000", "BODEGASUR", 6, 4, 8, 16),
    ("CHORIZO", "Chorizo Iberico 1kg", "Food", 14.80, 22.40, "T0", "4000", "BODEGASUR", 45, 8, 12, 24),
    ("ARBORIO", "Arborio Rice 5kg", "Food", 11.00, 17.50, "T0", "4000", "ALIMENTA", 50, 5, 10, 20),
    ("PASTA-PEN", "Penne Rigate 3kg", "Food", 5.40, 8.90, "T0", "4000", "ALIMENTA", 120, 30, 30, 60),
    ("BUTTER", "Irish Butter 10x454g", "Dairy", 28.00, 38.50, "T0", "4000", "MIDDAIRY", 35, 10, 15, 30),
    ("CREAM", "Double Cream 2L", "Dairy", 6.20, 9.40, "T0", "4000", "MIDDAIRY", 48, 12, 20, 40),
    ("CHEDDAR", "Mature Cheddar 2.5kg", "Dairy", 19.00, 27.00, "T0", "4000", "MIDDAIRY", 26, 6, 10, 20),
    ("NAPKINS", "Dinner Napkins x500", "Packaging", 9.00, 14.50, "T1", "4020", "PACKRITE", 70, 5, 20, 40),
    ("BOXES-MD", "Takeaway Boxes Medium x250", "Packaging", 21.00, 32.00, "T1", "4020", "PACKRITE", 18, 4, 15, 30),
    ("DELIVERY", "Delivery charge", "Service", 0.00, 15.00, "T1", "4900", "", 0, 0, 0, 0),
]
NOMINALS = [
    ("1100", "Debtors Control Account", 4), ("1200", "Bank Current Account", 2), ("2100", "Creditors Control Account", 4),
    ("2200", "Sales Tax Control Account", 4), ("2201", "Purchase Tax Control Account", 4),
    ("4000", "Sales - Food", 1), ("4010", "Sales - Wine", 1), ("4020", "Sales - Packaging", 1),
    ("4900", "Delivery Charges", 1), ("5000", "Purchases - Food", 1), ("5010", "Purchases - Wine", 1),
    ("5020", "Purchases - Packaging", 1), ("7100", "Rent", 1), ("7200", "Electricity", 1),
]
PURCHASE_NOMINAL = {"4000": "5000", "4010": "5010", "4020": "5020"}


def _r2(x: float) -> float:
    return round(x + 1e-9, 2)


def build(today: dt.date | None = None, seed: int = 7) -> sqlite3.Connection:
    today = today or dt.date.today()
    rnd = random.Random(seed)
    db = sqlite3.connect(":memory:", check_same_thread=False)
    for table, cols in SCHEMA.items():
        db.execute(f"CREATE TABLE {table} ({', '.join(cols)})")

    stock = {s[0]: s for s in STOCK}
    header_no = [0]
    hdrs, splits = [], []
    invoices, inv_items = [], []
    outstanding_by_acct: dict[tuple[str, str], float] = defaultdict(float)

    def add_tran(typ, acct, date, due, ref, details, lines, outstanding, bank="1200"):
        """lines: [(nominal, net, tax, tax_code)]. Stored with the signs real Sage data shows (Hyperext sandbox,
        Oct 2026): SC rows negative throughout; PC outstanding negative with positive net."""
        header_no[0] += 1
        neg_all, neg_out = typ == "SC", typ == "PC"
        h = header_no[0]
        gross = _r2(sum(n + t for _, n, t, _ in lines))
        status = "" if outstanding == 0 else ("*" if abs(outstanding - gross) < 0.005 else "P")
        k, ko = (-1 if neg_all else 1), (-1 if neg_all or neg_out else 1)
        hdrs.append((h, h, typ, acct, date.isoformat(), due.isoformat() if due else None, ref, details, k * gross,
                     ko * _r2(outstanding), status, 0, bank))
        for i, (nom, net, tax, code) in enumerate(lines, 1):
            g = _r2(net + tax)
            share = 0.0 if gross == 0 else _r2(outstanding * g / gross)
            splits.append((h, i, h, typ, acct, date.isoformat(), nom, details, k * _r2(net), k * _r2(tax), k * g, code,
                           ko * share, "N" if share else "Y", 0, 0, ref))
        return h

    # Opening balance brought forward when the company started on Sage (excluded from period totals).
    add_tran("SI", "GRANARY", dt.date(2026, 1, 1) if today.year == 2026 else today.replace(month=1, day=1),
             None, "O/BAL", "Opening Balance", [("9998", 1250.0, 0.0, "T9")], 0.0)

    # ---- sales: 14 months of invoices ---------------------------------------------------------
    start = (today.replace(day=1) - dt.timedelta(days=400)).replace(day=1)
    inv_no = 10000
    sellable = [s for s in STOCK if s[4] > 0 and s[0] != "DELIVERY"]
    for ref, name, _, limit, terms, size, late in CUSTOMERS:
        d = start + dt.timedelta(days=rnd.randint(0, 6))
        while d <= today - dt.timedelta(days=1):
            seasonal = 1.25 if d.month in (6, 7, 8, 12) else 0.9 if d.month in (1, 2) else 1.0
            target = size / 4 * seasonal * rnd.uniform(0.7, 1.3)
            items, total = [], 0.0
            while total < target:
                s = rnd.choice(sellable)
                qty = rnd.randint(2, 12)
                items.append((s[0], qty))
                total += qty * s[4]
            if rnd.random() < 0.5:
                items.append(("DELIVERY", 1))
            inv_no += 1
            lines: dict[tuple[str, str], float] = defaultdict(float)
            for n, (code, qty) in enumerate(items, 1):
                s = stock[code]
                net = _r2(qty * s[4])
                lines[(s[6], s[5])] += net
                inv_items.append((inv_no, n, code, s[1], qty, s[4], 0.0, s[5], s[6]))
            split_lines = [(nom, _r2(net), _r2(net * DEMO_TAX[code]), code) for (nom, code), net in lines.items()]
            gross = _r2(sum(n + t for _, n, t, _ in split_lines))
            due = d + dt.timedelta(days=terms)
            invoices.append((inv_no, d.isoformat(), ref, name, 0, 1, gross, f"PO{rnd.randint(1000, 9999)}",
                             due.isoformat(), "Mary", ""))
            # Payment behaviour: most pay a few days around terms; BURREN stopped paying ~4 months ago.
            pay_lag = terms + rnd.randint(-5, late + 5)
            paid_on = d + dt.timedelta(days=max(1, pay_lag))
            unpaid = paid_on > today or (ref == "BURREN" and d >= today - dt.timedelta(days=125))
            outstanding = gross if unpaid else 0.0
            add_tran("SI", ref, d, due, str(inv_no), f"Invoice {inv_no}", split_lines, outstanding)
            outstanding_by_acct[("S", ref)] += outstanding
            if not unpaid:
                add_tran("SR", ref, paid_on, None, str(inv_no), f"Receipt inv {inv_no}", [("1200", gross, 0.0, "T9")], 0.0)
            d += dt.timedelta(days=rnd.randint(5, 9))

    # A credit note for HARBOUR this month (damaged case of wine), still unallocated.
    cn_date = max(today.replace(day=1), today - dt.timedelta(days=3))
    inv_no += 1
    cn_net = 12 * stock["RIOJA-CR"][4]
    cn_lines = [("4010", _r2(cn_net), _r2(cn_net * 0.23), "T1")]
    cn_gross = _r2(cn_net * 1.23)
    invoices.append((inv_no, cn_date.isoformat(), "HARBOUR", "Harbour View Restaurant", 3, 1, cn_gross, "", None, "Mary",
                     "Damaged case returned"))
    inv_items.append((inv_no, 1, "RIOJA-CR", stock["RIOJA-CR"][1], 12, stock["RIOJA-CR"][4], 0.0, "T1", "4010"))
    add_tran("SC", "HARBOUR", cn_date, None, str(inv_no), f"Credit note {inv_no}", cn_lines, cn_gross)
    outstanding_by_acct[("S", "HARBOUR")] -= cn_gross

    # ---- purchases --------------------------------------------------------------------------------
    pinv = 0
    d = start
    while d <= today:
        for ref, sname, _, _cc in SUPPLIERS[:4]:
            items = [s for s in STOCK if s[7] == ref]
            lines: dict[tuple[str, str], float] = defaultdict(float)
            for s in items:
                qty = rnd.randint(10, 40)
                lines[(PURCHASE_NOMINAL[s[6]], s[5])] += qty * s[3]
            pinv += 1
            pdate = d + dt.timedelta(days=rnd.randint(1, 20))
            if pdate > today:
                continue
            split_lines = [(nom, _r2(net), _r2(net * DEMO_TAX[code]), code) for (nom, code), net in lines.items()]
            gross = _r2(sum(n + t for _, n, t, _ in split_lines))
            due = pdate + dt.timedelta(days=30)
            unpaid = due + dt.timedelta(days=3) > today
            add_tran("PI", ref, pdate, due, f"S{pinv:05d}", f"{sname} invoice", split_lines, gross if unpaid else 0.0)
            outstanding_by_acct[("P", ref)] += gross if unpaid else 0.0
            if not unpaid:
                add_tran("PP", ref, due + dt.timedelta(days=rnd.randint(-3, 3)), None, f"S{pinv:05d}", "Payment",
                         [("1200", gross, 0.0, "T9")], 0.0)
        # Monthly overheads: electricity bill from PowerCo (purchase ledger) and rent (bank payment, exempt).
        bill_date = d + dt.timedelta(days=12)
        if bill_date <= today:
            net = _r2(rnd.uniform(620, 980))
            pinv += 1
            due = bill_date + dt.timedelta(days=14)
            unpaid = due > today
            gross = _r2(net * 1.09)
            add_tran("PI", "POWERCO", bill_date, due, f"E{pinv:05d}", "Electricity", [("7200", net, _r2(net * 0.09), "T4")],
                     gross if unpaid else 0.0)
            outstanding_by_acct[("P", "POWERCO")] += gross if unpaid else 0.0
            if not unpaid:
                add_tran("PP", "POWERCO", due, None, f"E{pinv:05d}", "DD Electricity", [("1200", gross, 0.0, "T9")], 0.0)
            add_tran("BP", "1200", d, None, "SO", "Rent - unit 4", [("7100", 2500.0, 0.0, "T2")], 0.0)
        d = (d + dt.timedelta(days=32)).replace(day=1)

    # ---- write ledgers ----------------------------------------------------------------------------
    ytd_start = today.replace(month=1, day=1)
    for ref, name, contact, limit, terms, _, late in CUSTOMERS:
        bal = _r2(outstanding_by_acct[("S", ref)])
        mine = [h for h in hdrs if h[3] == ref and h[2] == "SI"]
        turnover = _r2(sum(abs(s[8]) for s in splits if s[4] == ref and s[3] == "SI" and s[5] >= ytd_start.isoformat()
                           and s[16] != "O/BAL")
                       - sum(abs(s[8]) for s in splits if s[4] == ref and s[3] == "SC" and s[5] >= ytd_start.isoformat()))
        last_inv = max(h[4] for h in mine) if mine else None
        pays = [h[4] for h in hdrs if h[3] == ref and h[2] == "SR"]
        on_hold = 1 if ref == "BURREN" else 0
        status = 5 if ref == "BURREN" else 0
        credit_pos = 2 if ref == "BURREN" else 0
        db.execute(f"INSERT INTO SALES_LEDGER VALUES ({','.join('?' * len(SCHEMA['SALES_LEDGER']))})",
                   (ref, name, f"{rnd.randint(1, 40)} Main Street", "Co. Westmeath", contact, f"01 000 {rnd.randint(1000, 9999)}",
                    f"accounts@{ref.lower()}.example.ie", bal, limit, terms, on_hold, status, credit_pos, 0, turnover,
                    last_inv, max(pays) if pays else None, terms + late // 2, None, "IE", 1, start.isoformat()))
    for ref, name, place, cc in SUPPLIERS:
        bal = _r2(outstanding_by_acct[("P", ref)])
        db.execute(f"INSERT INTO PURCHASE_LEDGER VALUES ({','.join('?' * len(SCHEMA['PURCHASE_LEDGER']))})",
                   (ref, name, "Unit 1", place, "Accounts", "", f"ar@{ref.lower()}.example.com", bal, 20000, 30, 0, 0,
                    0, 0.0, None, f"{cc}000000", cc))

    db.executemany(f"INSERT INTO AUDIT_HEADER VALUES ({','.join('?' * len(SCHEMA['AUDIT_HEADER']))})", hdrs)
    db.executemany(f"INSERT INTO AUDIT_SPLIT VALUES ({','.join('?' * len(SCHEMA['AUDIT_SPLIT']))})", splits)
    db.executemany(f"INSERT INTO INVOICE VALUES ({','.join('?' * len(SCHEMA['INVOICE']))})", invoices)
    db.executemany(f"INSERT INTO INVOICE_ITEM VALUES ({','.join('?' * len(SCHEMA['INVOICE_ITEM']))})", inv_items)

    # Nominal balances (positive = debit) from the splits.
    bal: dict[str, float] = defaultdict(float)
    for s in splits:
        typ, nom, net, tax = s[3], s[6], abs(s[8]), abs(s[9])
        if s[16] == "O/BAL":
            continue
        if typ == "SI":
            bal[nom] -= net; bal["2200"] -= tax; bal["1100"] += net + tax
        elif typ == "SC":
            bal[nom] += net; bal["2200"] += tax; bal["1100"] -= net + tax
        elif typ == "SR":
            bal["1200"] += net; bal["1100"] -= net
        elif typ == "PI":
            bal[nom] += net; bal["2201"] += tax; bal["2100"] -= net + tax
        elif typ == "PP":
            bal["1200"] -= net; bal["2100"] += net
        elif typ == "BP":
            bal[nom] += net; bal["2201"] += tax; bal["1200"] -= net + tax
    db.executemany("INSERT INTO NOMINAL_LEDGER VALUES (?,?,?,?)", [(r, n, t, _r2(bal[r])) for r, n, t in NOMINALS])

    # ---- stock, orders --------------------------------------------------------------------------------
    last_sale: dict[str, str] = {}
    inv_dates = {i[0]: i[1] for i in invoices}
    for it in inv_items:
        last_sale[it[2]] = max(last_sale.get(it[2], ""), inv_dates[it[0]])
    for s in STOCK:
        code, desc, cat, cost, price, tax, nom, supp, qty, alloc, lvl, reorder = s
        on_order = reorder if code in ("RIOJA-CR", "MANCHEGO") else 0
        db.execute(f"INSERT INTO STOCK VALUES ({','.join('?' * len(SCHEMA['STOCK']))})",
                   (code, desc, cat, qty, alloc, on_order, lvl, reorder, price, cost,
                    (today - dt.timedelta(days=rnd.randint(5, 40))).isoformat() if supp else None,
                    last_sale.get(code), supp or None, "Main warehouse", 2 if code == "DELIVERY" else 0, 0, tax, nom,
                    "Each"))

    so = [
        # number, days ago, account, type, allocate, despatch, lines [(code, qty, despatched)]
        (5001, 2, "ATLANTIC", 0, 1, 0, [("RIOJA-CR", 24, 0), ("CAVA-BR", 12, 0), ("PARMIGIANO", 4, 0)]),
        (5002, 1, "LAKESIDE", 0, 2, 1, [("CHIANTI", 12, 6), ("OLIVE-OIL", 2, 2)]),
        (5003, 0, "SEASALT", 0, 0, 0, [("ALBARINO", 18, 0), ("BUTTER", 3, 0)]),
        (5004, 6, "HARBOUR", 0, 2, 2, [("PROSECCO", 12, 12)]),
        (5005, 3, "CLIFFTOP", 9, 0, 0, [("RIOJA-RS", 36, 0)]),
    ]
    for num, ago, acct, typ, alloc, desp, lines in so:
        name = next(c[1] for c in CUSTOMERS if c[0] == acct)
        gross = _r2(sum(q * stock[c][4] * (1 + DEMO_TAX[stock[c][5]]) for c, q, _ in lines))
        db.execute(f"INSERT INTO SALES_ORDER VALUES ({','.join('?' * len(SCHEMA['SALES_ORDER']))})",
                   (num, (today - dt.timedelta(days=ago)).isoformat(), acct, name, typ, alloc, desp,
                    (today - dt.timedelta(days=1)).isoformat() if desp else None, gross, f"CUST{num}"))
        for i, (c, q, sent) in enumerate(lines, 1):
            db.execute("INSERT INTO SOP_ITEM VALUES (?,?,?,?,?,?,?,?)",
                       (num, i, c, stock[c][1], q, sent, q if alloc else 0, stock[c][4]))

    po = [
        (801, 4, 3, "BODEGASUR", 2, 0, [("RIOJA-CR", 120, 0), ("MANCHEGO", 16, 0)]),
        (802, 9, -2, "MIDDAIRY", 2, 1, [("BUTTER", 30, 15), ("CREAM", 40, 40)]),
        (803, 20, -12, "PACKRITE", 2, 2, [("NAPKINS", 40, 40)]),
        (804, 5, 10, "ALIMENTA", 1, 0, [("PROSECCO", 96, 0)]),
    ]
    for num, ago, due_in, acct, status, delivery, lines in po:
        name = next(s[1] for s in SUPPLIERS if s[0] == acct)
        gross = _r2(sum(q * stock[c][3] * (1 + DEMO_TAX[stock[c][5]]) for c, q, _ in lines))
        db.execute(f"INSERT INTO PURCHASE_ORDER VALUES ({','.join('?' * len(SCHEMA['PURCHASE_ORDER']))})",
                   (num, (today - dt.timedelta(days=ago)).isoformat(), (today + dt.timedelta(days=due_in)).isoformat(),
                    acct, name, status, delivery, gross, f"REF{num}"))
        for i, (c, q, got) in enumerate(lines, 1):
            db.execute("INSERT INTO POP_ITEM VALUES (?,?,?,?,?,?,?)", (num, i, c, stock[c][1], q, got, stock[c][3]))

    db.execute(f"INSERT INTO COMPANY VALUES ({','.join('?' * len(SCHEMA['COMPANY']))})",
               ("Demo Catering Supplies Ltd", "Unit 4, Demo Business Park", "Athlone", "Co. Westmeath", "IE",
                "IE9999999XX", "01 000 0000", "accounts@democatering.example.ie", 0, 30, 60, 90, 120, 30, 60, 90, 120))
    db.commit()
    return db


class DemoBackend(Backend):
    """SQLite stand-in for Sage 50's ODBC data. Accepts the ODBC date escape {d '...'}."""

    name = "demo"

    def __init__(self, today: dt.date | None = None) -> None:
        super().__init__()
        self.today = today or dt.date.today()
        self.db = build(self.today)

    def _execute(self, sql, max_rows=None):
        sql = re.sub(r"\{d\s*'(\d{4}-\d{2}-\d{2})'\}", r"'\1'", sql)
        cur = self.db.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
        return cols, rows

    def _list_tables(self):
        return [r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")]

    def _list_columns(self, table):
        return [(r[1], r[2] or "TEXT") for r in self.db.execute(f"PRAGMA table_info({table.upper()})")]
