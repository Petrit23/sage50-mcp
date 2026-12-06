"""sage50-mcp: run the server, check the Sage connection, or serve demo data."""

from __future__ import annotations

import argparse
import json
import os
import sys


def _backend(demo: bool):
    if demo:
        from .demo import DemoBackend
        return DemoBackend()
    from . import config
    from .backend import OdbcBackend
    try:
        cs = config.connection_string()
    except config.DsnChoiceNeeded as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
    if not cs:
        print("No Sage connection configured. Set SAGE50_DSN, SAGE50_USER and SAGE50_PASSWORD (or "
              "SAGE50_CONNECTION_STRING), run `sage50-mcp setup` to find your DSN, or use --demo.", file=sys.stderr)
        raise SystemExit(2)
    return OdbcBackend(cs, timeout=int(os.environ.get("SAGE50_TIMEOUT", "60")))


def cmd_setup(args) -> int:
    """List Sage ODBC data sources and test a login."""
    try:
        import pyodbc
    except ImportError:
        print("pyodbc isn't installed. On Windows: pip install pyodbc", file=sys.stderr)
        return 2
    import platform
    sources = pyodbc.dataSources()
    sage = {k: v for k, v in sources.items() if "sage" in (k + v).lower()}
    print(f"Python is {platform.architecture()[0]}. The Sage ODBC driver must match (Sage KB 200427112448750).")
    if not sage:
        print("No Sage data sources found. Install the Sage 50 ODBC driver for your version (Sage KB 200427112347837) "
              "and create a System DSN pointing at your company's ACCDATA folder (Sage KB 230619135150357).")
        return 1
    for name, driver in sage.items():
        print(f"  {name}  ({driver})")
    dsn = args.dsn or os.environ.get("SAGE50_DSN") or next(iter(sage))
    user = args.user or os.environ.get("SAGE50_USER")
    pwd = os.environ.get("SAGE50_PASSWORD") if args.password is None else args.password
    if not user:
        print(f"\nTo test a login: sage50-mcp setup --dsn {dsn} --user MANAGER --password ...")
        return 0
    from .backend import BackendError, OdbcBackend
    from .service import Service
    try:
        info = Service(OdbcBackend(f"DSN={dsn};UID={user};PWD={pwd or ''};")).company_info()
    except BackendError as exc:
        print(f"\nConnection failed: {exc}")
        return 1
    print(f"\nConnected to: {info.get('name')} ({info.get('counts')})")
    print(json.dumps({"mcpServers": {"sage50": {"command": "sage50-mcp", "env": {
        "SAGE50_DSN": dsn, "SAGE50_USER": user, "SAGE50_PASSWORD": "<your password>"}}}}, indent=2))
    return 0


def cmd_selftest(args) -> int:
    """Run every tool against the connected company and report counts, timings and consistency checks.
    Prints no names, amounts or other business data, so the output is safe to share."""
    import time
    from .backend import BackendError
    from .service import Service
    backend = _backend(args.demo)
    svc = Service(backend)
    results, ok_all = [], True

    def run(label, fn, summarise):
        nonlocal ok_all
        t0 = time.time()
        try:
            out = fn()
            results.append((label, "ok", round(time.time() - t0, 2), summarise(out)))
            return out
        except (BackendError, ValueError, KeyError, TypeError) as exc:
            ok_all = False
            results.append((label, "FAIL", round(time.time() - t0, 2), f"{type(exc).__name__}: {str(exc)[:200]}"))
            return None

    info = run("company_info", svc.company_info, lambda o: f"counts={o.get('counts')} transactions={o.get('transactions', {}).get('count')} vat_scheme={o.get('vat_scheme')} currency={o.get('currency')}")
    run("find_accounts", lambda: svc.find_accounts("customer", None, True, 5), lambda o: f"{o['matches']} customers")
    aged = run("aged_balances (customers)", lambda: svc.aged_balances("customer", "due", 0.01, 500),
               lambda o: f"{o['accounts_with_balance']} accounts, buckets={list(o['totals'])}, ledger_mismatches={'yes' if o.get('note') else 'none'}")
    run("aged_balances (suppliers)", lambda: svc.aged_balances("supplier", "due", 0.01, 500),
        lambda o: f"{o['accounts_with_balance']} accounts, ledger_mismatches={'yes' if o.get('note') else 'none'}")
    if aged and aged["accounts"]:
        run("get_account", lambda: svc.get_account("customer", aged["accounts"][0]["ref"]),
            lambda o: f"{len(o['account']['open_items'])} open items, matches_balance={'note' not in o['account']}")
    run("list_transactions", lambda: svc.list_transactions(None, None, None, None, None, False, None, 5),
        lambda o: f"{o['matches']} in last 90 days")
    m = run("sales_summary (month)", lambda: svc.sales_summary(None, None, "month", 50, True),
            lambda o: f"invoices={o['invoice_count']} credits={o['credit_count']} compare={'ok' if o.get('compare') else 'none'}")
    c = run("sales_summary (customer)", lambda: svc.sales_summary(None, None, "customer", 500, False), lambda o: f"{o['group_count']} customers")
    if m and c:
        results.append(("check: month total == customer total", "ok" if abs(m["total_net"] - c["total_net"]) < 0.05 else "FAIL", 0, ""))
    last = (info or {}).get("transactions", {}).get("last")
    if last:
        import datetime as _dt
        end = _dt.date.fromisoformat(last)
        start = (end.replace(day=1) - _dt.timedelta(days=60)).replace(day=1).isoformat()
        run("sales_summary (last 3 months of data)", lambda: svc.sales_summary(start, last, "month", 50, False),
            lambda o: f"{o['from']}..{o['to']} invoices={o['invoice_count']} credits={o['credit_count']}")
        run("vat_summary (latest data period)", lambda: svc.vat_summary(last[:7], None, None, False),
            lambda o: f"{o['from']}..{o['to']} lines={sum(g['lines'] for side in o['by_tax_code'].values() for g in side.values())}")
    run("sales_summary (product)", lambda: svc.sales_summary(None, None, "product", 5, False),
        lambda o: f"{o['product_count']} products, matches_ledger={o.get('coverage_note') is None}")
    run("purchases_summary", lambda: svc.purchases_summary(None, None, "supplier", 5, False), lambda o: f"invoices={o['invoice_count']}")
    run("stock", lambda: svc.stock(None, None, False, False, None, 5), lambda o: f"{o['matches']} items")
    run("stock (low)", lambda: svc.stock(None, None, True, False, None, 5), lambda o: f"{o['matches']} low")
    run("open_orders (sales)", lambda: svc.open_orders("sales", False, None, 5), lambda o: f"{o['open_orders']} open")
    run("open_orders (purchase)", lambda: svc.open_orders("purchase", False, None, 5), lambda o: f"{o['open_orders']} open")
    run("vat_summary (previous period)", lambda: svc.vat_summary("previous", None, None, False),
        lambda o: f"{o['from']}..{o['to']} sales codes={list(o['by_tax_code']['sales'])} purchase codes={list(o['by_tax_code']['purchases'])} notes={len(o['notes'])}")
    run("nominal_balances", lambda: svc.nominal_balances(None, None, False), lambda o: f"{o['count']} accounts")
    run("describe_data", lambda: svc.describe_data(None), lambda o: f"{len(o['key_tables'])} key tables, {len(o['other_tables'])} others")
    sc = run("credit-note sign check", lambda: backend.select("AUDIT_HEADER", ["TYPE", "GROSS_AMOUNT"], [("TYPE", "in", ("SC", "PC"))]),
             lambda rows: "SC stored " + ("negative" if any((r.get('GROSS_AMOUNT') or 0) < 0 for r in rows if r['TYPE'] == 'SC') else "positive/none")
             + ", PC stored " + ("negative" if any((r.get('GROSS_AMOUNT') or 0) < 0 for r in rows if r['TYPE'] == 'PC') else "positive/none"))
    results.append(("driver accepts WHERE filters", "ok" if backend.where_ok else "fallback", 0,
                    "" if backend.where_ok else "filtering locally (slower on big companies)"))
    width = max(len(r[0]) for r in results)
    for label, status, secs, detail in results:
        print(f"{status:<8} {label:<{width}}  {secs:>6}s  {detail}")
    print("\nAll good." if ok_all else "\nSome checks failed - send this output to the developer.")
    return 0 if ok_all else 1


def main(argv: list[str] | None = None) -> int:
    import faulthandler
    faulthandler.enable()  # a crash inside a native driver prints a traceback to stderr (the MCP client's log)
    p = argparse.ArgumentParser(prog="sage50-mcp", description=__doc__)
    p.add_argument("--demo", action="store_true", help="serve a fictional demo company (no Sage needed)")
    p.add_argument("--tools", help='"all" (default), "core", or a comma-separated list of tools')
    p.add_argument("--http", action="store_true", help="serve streamable HTTP on localhost instead of stdio")
    p.add_argument("--port", type=int, default=8493)
    sub = p.add_subparsers(dest="command")
    sub.add_parser("serve", help="run the MCP server (default)")
    sub.add_parser("selftest", help="run every tool against your company and print a shareable report (no business data)")
    s = sub.add_parser("setup", help="find Sage ODBC data sources and test a login (Windows)")
    s.add_argument("--dsn")
    s.add_argument("--user")
    s.add_argument("--password")
    args = p.parse_args(argv)
    if args.command == "setup":
        return cmd_setup(args)
    if args.command == "selftest":
        return cmd_selftest(args)
    if args.tools:
        os.environ["SAGE50_TOOLS"] = args.tools
    from .server import build_server
    server = build_server(_backend(args.demo))
    if args.http:
        server.run("streamable-http", host="127.0.0.1", port=args.port)
    else:
        server.run("stdio")
    return 0
