import datetime as dt
import sqlite3

import pytest

from sage50_mcp.backend import Backend, BackendError, normalise
from sage50_mcp.demo import DemoBackend


class PickyBackend(DemoBackend):
    """Behaves like an ODBC driver that rejects WHERE clauses with date literals."""

    def _execute(self, sql, max_rows=None):
        if "{d '" in sql:
            raise sqlite3.OperationalError("driver doesn't support this escape")
        return super()._execute(sql, max_rows)


def test_select_skips_undocumented_missing_columns(backend):
    rows = backend.select("STOCK", ["STOCK_CODE", "NOT_A_COLUMN"])
    assert rows and set(rows[0]) == {"STOCK_CODE"}


def test_required_missing_column_is_a_clear_error(backend):
    with pytest.raises(BackendError, match="no column"):
        backend.select("STOCK", ["STOCK_CODE"], required=["NOT_A_COLUMN"])


def test_where_falls_back_to_local_filtering():
    today = dt.date(2026, 12, 6)
    picky, normal = PickyBackend(today), DemoBackend(today)
    where = [("DATE", ">=", dt.date(2026, 11, 1)), ("TYPE", "=", "SI")]
    a = picky.select("AUDIT_HEADER", ["HEADER_NUMBER"], where)
    b = normal.select("AUDIT_HEADER", ["HEADER_NUMBER"], where)
    assert picky.where_ok is False
    assert sorted(r["HEADER_NUMBER"] for r in a) == sorted(r["HEADER_NUMBER"] for r in b) and a


def test_normalise_values():
    from decimal import Decimal
    assert normalise(Decimal("1.50")) == 1.5
    assert normalise(dt.datetime(2026, 1, 2)) == "2026-01-02"
    assert normalise("ABC   ") == "ABC"


def test_odbc_date_escape(backend):
    assert backend.date_literal(dt.date(2026, 1, 31)) == "{d '2026-01-31'}"


def test_odbc_backend_uses_one_thread_for_the_driver(monkeypatch):
    """Every pyodbc call must happen on the same thread, whichever thread the tool call arrives on."""
    import sys
    import threading
    import types
    from concurrent.futures import ThreadPoolExecutor
    from sage50_mcp.backend import OdbcBackend

    seen = set()

    class Cursor:
        description = [("N",)]
        def execute(self, sql):
            seen.add(threading.get_ident())
        def fetchall(self):
            return [(1,)]
        def close(self):
            pass

    class Cnxn:
        def cursor(self):
            seen.add(threading.get_ident())
            return Cursor()

    fake = types.SimpleNamespace(connect=lambda *a, **k: (seen.add(threading.get_ident()), Cnxn())[1], Error=Exception)
    monkeypatch.setitem(sys.modules, "pyodbc", fake)
    b = OdbcBackend("DSN=x;")
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: b.fetch("SELECT 1 AS N"), range(40)))
    assert all(r == [{"N": 1}] for r in results)
    assert len(seen) == 1 and threading.get_ident() not in seen
