"""Keep ad-hoc queries to a single read-only SELECT.

Sage's ODBC driver is read-only anyway ("you cannot update information back into Sage
Accounts", Sage KB 200427112155826) and the connection is opened read-only, so this is a
third layer: it stops a model from wasting a call on anything that isn't a SELECT.
"""

from __future__ import annotations

import re

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|replace|grant|revoke|exec|execute|call|attach|"
    r"pragma|vacuum|commit|rollback|into)\b", re.I)


class QueryRejected(ValueError):
    pass


def _strip_literals(sql: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def check_select(sql: str) -> str:
    s = sql.strip().rstrip(";").strip()
    if not s:
        raise QueryRejected("Empty query.")
    bare = _strip_literals(s)
    if ";" in bare:
        raise QueryRejected("One statement only.")
    if "--" in bare or "/*" in bare:
        raise QueryRejected("Comments aren't allowed in queries.")
    if not re.match(r"(?is)^\s*select\b", bare):
        raise QueryRejected("Only SELECT queries are allowed (the Sage ODBC driver is read-only).")
    if m := _FORBIDDEN.search(bare):
        raise QueryRejected(f"'{m.group(1).upper()}' isn't allowed: queries are read-only.")
    return s


def literal(value) -> str:
    """SQL literal for values this server builds into queries itself."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value)
    if len(text) > 200:
        raise ValueError("value too long")
    return "'" + text.replace("'", "''") + "'"
