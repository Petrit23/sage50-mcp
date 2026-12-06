import datetime as dt

import pytest

from sage50_mcp.service import vat_period

from .conftest import TODAY


def test_aged_debtors_match_ledger_balances(svc):
    aged = svc.aged_balances("customer", "due", 0.01, 100)
    ledger = sum(a["balance"] for a in svc.find_accounts("customer", None, True, 100)["accounts"])
    assert aged["grand_total"] == pytest.approx(ledger, abs=0.05)
    assert "note" not in aged


def test_burren_is_on_hold_and_over_limit(svc):
    aged = svc.aged_balances("customer", "due", 0.01, 100)
    burren = next(a for a in aged["accounts"] if a["ref"] == "BURREN")
    assert burren["on_hold"] and burren["over_credit_limit_by"] > 10000
    assert burren["oldest_days"] > 90
    assert aged["accounts"][0]["ref"] == "BURREN"


def test_invoice_basis_buckets(svc):
    aged = svc.aged_balances("customer", "invoice", 0.01, 100)
    assert list(aged["totals"]) == ["0-30", "31-60", "61-90", "91-120", "121+"]


def test_get_account_open_items_and_credit_note(svc):
    acct = svc.get_account("customer", "harbour")["account"]
    credits = [i for i in acct["open_items"] if i["type"] == "Sales credit"]
    assert credits and credits[0]["outstanding"] < 0
    assert acct["open_items_total"] == pytest.approx(acct["balance"], abs=0.05)


def test_unknown_account_suggests(svc):
    with pytest.raises(ValueError, match="Did you mean"):
        svc.get_account("customer", "HARBOR")


@pytest.mark.parametrize("today,which,expected", [
    (dt.date(2026, 12, 6), None, ("2026-11-01", "2026-12-31")),
    (dt.date(2026, 1, 15), None, ("2026-01-01", "2026-02-28")),
    (dt.date(2026, 1, 15), "previous", ("2025-11-01", "2025-12-31")),
    (dt.date(2026, 6, 1), "2026-04", ("2026-03-01", "2026-04-30")),
    (dt.date(2028, 2, 10), None, ("2028-01-01", "2028-02-29")),
])
def test_irish_bimonthly_periods(today, which, expected):
    s, e = vat_period(today, which)
    assert (s.isoformat(), e.isoformat()) == expected


def test_vat_estimate_adds_up(svc):
    v = svc.vat_summary(None, None, None, False)
    est = v["vat3_estimate"]
    assert est["T3_payable"] == pytest.approx(est["T1_vat_on_sales"] - est["T2_vat_on_purchases"], abs=0.01)
    assert v["return_due"]["date"] == "2027-01-19" and v["return_due"]["ros_file_and_pay"] == "2027-01-23"
    assert v["by_tax_code"]["sales"]["T1"]["effective_rate_pct"] == pytest.approx(23.0, abs=0.05)


def test_sales_by_month_matches_by_customer(svc):
    a = svc.sales_summary("2026-01-01", "2026-11-30", "month", 100, False)
    b = svc.sales_summary("2026-01-01", "2026-11-30", "customer", 100, False)
    assert a["total_net"] == pytest.approx(b["total_net"], abs=0.05)


def test_product_sales_reconcile_to_ledger_on_demo(svc):
    p = svc.sales_summary("2026-11-01", "2026-11-30", "product", 100, False)
    assert p["total_net"] == pytest.approx(p["ledger_net_for_comparison"], abs=0.05)
    assert p["coverage_note"] is None


def test_compare_periods(svc):
    r = svc.sales_summary("2026-11-01", "2026-11-30", "customer", 5, True)
    assert r["compare"]["previous_period"]["from"] == "2026-10-01"
    assert r["compare"]["previous_period"]["to"] == "2026-10-31"
    assert r["compare"]["same_period_last_year"]["from"] == "2025-11-01"
    mtd = svc.sales_summary("2026-12-01", "2026-12-06", "customer", 5, True)
    assert (mtd["compare"]["previous_period"]["from"], mtd["compare"]["previous_period"]["to"]) == ("2026-11-01", "2026-11-06")
    odd = svc.sales_summary("2026-11-10", "2026-11-19", "customer", 5, True)
    assert odd["compare"]["previous_period"]["from"] == "2026-10-31"


def test_low_stock(svc):
    low = svc.stock(None, None, True, False, None, 100)
    codes = {i["code"] for i in low["items"]}
    assert codes == {"ALBARINO", "BOXES-MD", "MANCHEGO", "PARMIGIANO", "RIOJA-CR"}
    rioja = next(i for i in low["items"] if i["code"] == "RIOJA-CR")
    assert rioja["covered_by_orders"] is True


def test_open_orders(svc):
    sales = svc.open_orders("sales", False, None, 50)
    assert [o["number"] for o in sales["orders"]] == [5001, 5002, 5003]
    with_quotes = svc.open_orders("sales", True, None, 50)
    assert 5005 in [o["number"] for o in with_quotes["orders"]]
    po = svc.open_orders("purchase", False, None, 50)
    assert sorted(o["number"] for o in po["orders"]) == [801, 802]
    assert next(o for o in po["orders"] if o["number"] == 802)["days_late"] == 2


def test_currency_from_company_country(svc):
    assert svc.currency() == "EUR"


def test_credit_note_signs_and_opening_balances(svc, backend):
    """Real Sage stores SC rows negative; totals must still subtract them, and O/BAL must not count as sales."""
    raw = backend.select("AUDIT_HEADER", ["TYPE", "GROSS_AMOUNT", "OUTSTANDING"], [("TYPE", "=", "SC")])
    assert raw and all(r["GROSS_AMOUNT"] < 0 for r in raw)
    month = svc.sales_summary("2026-12-01", "2026-12-06", "customer", 50, False)
    harbour = next(g for g in month["groups"] if g["key"] == "HARBOUR")
    assert harbour["credits"] == 1
    items = svc.get_account("customer", "HARBOUR")["account"]["open_items"]
    assert next(i for i in items if i["type"] == "Sales credit")["outstanding"] == -184.5
    jan = svc.sales_summary("2026-01-01", "2026-01-01", "customer", 50, False)
    assert all(g["key"] != "GRANARY" or g["net"] < 1250 for g in jan["groups"])
    assert "9998" not in {g["key"] for g in svc.sales_summary("2026-01-01", "2026-01-31", "nominal", 50, False)["groups"]}
