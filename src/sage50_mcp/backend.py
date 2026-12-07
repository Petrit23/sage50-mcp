"""Data access: Sage 50 over ODBC, or the bundled demo company over SQLite.

Both backends speak the same small interface. Tools ask for named columns that Sage documents
(see docs/SOURCES.md); a backend only selects the ones that actually exist in this company's
data, so a column missing in some Sage version degrades gracefully instead of failing the call.
Filters are pushed into SQL where the driver accepts them and always re-applied in Python, so
results are correct even on a driver that rejects part of the WHERE clause.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Any, Iterable

from .sqlguard import literal

Cond = tuple[str, str, Any]  # (column, op, value): op in = != > >= < <= in


class BackendError(RuntimeError):
    pass


def normalise(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(timespec="seconds")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.decode("latin-1", "replace")
    if isinstance(value, str):
        return value.rstrip()
    return value


def as_date(value: Any) -> dt.date | None:
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _matches(row: dict, conds: Iterable[Cond]) -> bool:
    for col, op, want in conds:
        have = row.get(col)
        if isinstance(want, dt.date) or (op != "in" and isinstance(have, dt.date)):
            have, want = as_date(have), as_date(want)
        if op == "in":
            if have not in want:
                return False
            continue
        if have is None:
            return False if op != "!=" else want is not None
        try:
            ok = {"=": have == want, "!=": have != want, ">": have > want, ">=": have >= want,
                  "<": have < want, "<=": have <= want}[op]
        except TypeError:
            return False
        if not ok:
            return False
    return True


class Backend:
    name = "base"

    def __init__(self) -> None:
        self._columns: dict[str, list[str]] = {}
        self.where_ok = True

    # ---- to implement --------------------------------------------------------------------
    def _execute(self, sql: str, max_rows: int | None = None) -> tuple[list[str], list[tuple]]:
        raise NotImplementedError

    def _list_tables(self) -> list[str]:
        raise NotImplementedError

    def _list_columns(self, table: str) -> list[tuple[str, str]]:
        raise NotImplementedError

    def date_literal(self, d: dt.date) -> str:
        # ODBC date escape sequence (Microsoft ODBC reference, "Date, Time, and Timestamp Literals").
        return "{d '" + d.isoformat() + "'}"

    # ---- shared --------------------------------------------------------------------------
    def tables(self) -> list[str]:
        return sorted(self._list_tables())

    def columns(self, table: str) -> list[str]:
        key = table.upper()
        if key not in self._columns:
            self._columns[key] = [c.upper() for c, _ in self._list_columns(table)]
        return self._columns[key]

    def column_info(self, table: str) -> list[dict]:
        return [{"name": c.upper(), "type": t} for c, t in self._list_columns(table)]

    def has(self, table: str, column: str) -> bool:
        return column.upper() in self.columns(table)

    def fetch(self, sql: str, max_rows: int | None = None) -> list[dict]:
        cols, rows = self._execute(sql, max_rows)
        names = [c.upper() for c in cols]
        return [{n: normalise(v) for n, v in zip(names, r)} for r in rows]

    def _cond_sql(self, col: str, op: str, value: Any) -> str:
        if op == "in":
            return f"{col} IN ({', '.join(self._lit(v) for v in value)})"
        return f"{col} {'<>' if op == '!=' else op} {self._lit(value)}"

    def _lit(self, value: Any) -> str:
        if isinstance(value, dt.date):
            return self.date_literal(value)
        return literal(value)

    def select(self, table: str, columns: Iterable[str], where: Iterable[Cond] = (),
               required: Iterable[str] = ()) -> list[dict]:
        """SELECT the documented columns that exist, filtered by `where` (SQL + Python)."""
        available = set(self.columns(table))
        if not available:
            raise BackendError(f"Table {table} isn't available in this Sage company.")
        missing = [c for c in required if c.upper() not in available]
        if missing:
            raise BackendError(f"{table} has no column(s) {', '.join(missing)} in this Sage version.")
        where = [(c.upper(), op, v) for c, op, v in where if c.upper() in available]
        wanted = list(dict.fromkeys([c.upper() for c in columns if c.upper() in available] + [c for c, _, _ in where]))
        base = f"SELECT {', '.join(wanted)} FROM {table}"
        rows = None
        if where and self.where_ok:
            try:
                rows = self.fetch(base + " WHERE " + " AND ".join(self._cond_sql(*c) for c in where))
            except Exception:  # noqa: BLE001 - some driver versions reject parts of WHERE; filter locally
                self.where_ok = False
        if rows is None:
            rows = self.fetch(base)
        return [r for r in rows if _matches(r, where)]


class OdbcBackend(Backend):
    """Sage 50 Accounts through Sage's ODBC driver (Windows).

    Connection string follows Sage's documented form "DSN=SageLine50vXX;UID=...;PWD=..."
    (Sage KB 200427112158373). The DSN's Data Path points at the company's ACCDATA folder
    (Sage KB 230619135150357). The connection is opened read-only (pyodbc `readonly=True`).
    """

    name = "odbc"

    def __init__(self, connection_string: str, timeout: int = 60) -> None:
        super().__init__()
        self.connection_string = connection_string
        self.timeout = timeout
        self._cnxn = None
        # Sage's ODBC driver isn't safe to use from several threads (the MCP SDK runs each tool call on
        # a worker thread), so every driver call - connect, query, catalog - runs on this one thread.
        from concurrent.futures import ThreadPoolExecutor
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sage-odbc")

    def _on_worker(self, fn, *args):
        return self._worker.submit(fn, *args).result()

    def _connect(self):
        if self._cnxn is None:
            try:
                import pyodbc
            except ImportError as exc:  # pragma: no cover - Windows only
                raise BackendError(f"pyodbc couldn't be loaded ({exc}). For a pip install: pip install pyodbc. "
                                   "For the Claude extension, reinstall the latest .mcpb.") from exc
            try:
                self._cnxn = pyodbc.connect(self.connection_string, readonly=True, autocommit=True,
                                            timeout=self.timeout)
            except pyodbc.Error as exc:
                raise BackendError(_explain_odbc_error(exc)) from exc
        return self._cnxn

    def _execute(self, sql: str, max_rows: int | None = None):
        return self._on_worker(self._execute_now, sql, max_rows)

    def _list_tables(self):
        return self._on_worker(self._list_tables_now)

    def _list_columns(self, table):
        return self._on_worker(self._list_columns_now, table)

    def _execute_now(self, sql: str, max_rows: int | None = None):
        import pyodbc
        try:
            cur = self._connect().cursor()
            cur.execute(sql)
        except pyodbc.Error as exc:
            self._cnxn = None
            raise BackendError(_explain_odbc_error(exc)) from exc
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
        cur.close()
        return cols, [tuple(r) for r in rows]

    def _list_tables_now(self):
        cur = self._connect().cursor()
        return [r.table_name.upper() for r in cur.tables(tableType="TABLE")]

    def _list_columns_now(self, table):
        cur = self._connect().cursor()
        return [(r.column_name, r.type_name) for r in cur.columns(table=table.upper())]


def _explain_odbc_error(exc: Exception) -> str:
    text = str(exc)
    hints = []
    if "IM002" in text:
        hints.append("The DSN wasn't found. Run `sage50-mcp setup` to list the Sage data sources on this PC.")
    if "IM014" in text:
        hints.append("32/64-bit mismatch between Python and the Sage ODBC driver (Sage KB 200427112448750). "
                     "Use 64-bit Python with the 64-bit Sage ODBC driver, or 32-bit with 32-bit.")
    if "wrong version" in text.lower():
        hints.append("The DSN points at a different Sage version (Sage KB 200427112158373): use the DSN for your "
                     "current version, e.g. SageLine50v33.")
    if "find all files" in text.lower() or "08001" in text:
        hints.append("The DSN's Data Path is wrong: it must end in ACCDATA (Sage KB 230619135150357).")
    if re.search(r"password|logon|login|user", text, re.I):
        from .config import describe_login
        hints.append("Check the Sage username and password (the same ones you log into Sage 50 with). "
                     f"This server tried: {describe_login()}.")
    return text[:400] + ("\n" + " ".join(hints) if hints else "")
