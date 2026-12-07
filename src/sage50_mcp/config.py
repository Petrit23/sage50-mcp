"""Settings, all from environment variables (set them in your MCP client's config).

SAGE50_DSN                ODBC data source name, e.g. SageLine50v33 (see `sage50-mcp setup`)
SAGE50_USER               Sage 50 username
SAGE50_PASSWORD           Sage 50 password
SAGE50_CONNECTION_STRING  full ODBC connection string instead of the three above
SAGE50_CURRENCY           override the currency label (default from the company country: IE -> EUR, GB -> GBP)
SAGE50_TOOLS              "all" (default), "core", or a comma-separated list of tool names
"""

from __future__ import annotations

import os

CORE_TOOLS = frozenset({
    "company_info", "find_accounts", "get_account", "aged_balances", "list_transactions", "sales_summary",
    "purchases_summary", "stock", "open_orders", "vat_summary",
})


def find_sage_dsns() -> dict[str, str]:
    """Sage 50 ODBC data sources visible to this Python (32- and 64-bit sources are separate)."""
    try:
        import pyodbc
    except ImportError:
        return {}
    return {name: drv for name, drv in pyodbc.dataSources().items() if "sage line 50" in drv.lower()
            or name.lower().startswith("sageline50")}


class DsnChoiceNeeded(RuntimeError):
    pass


def env(name: str) -> str:
    """Environment value, treating an unfilled Claude extension placeholder (${user_config.x}) as empty.
    Optional extension settings left blank can arrive as the literal placeholder text."""
    value = os.environ.get(name, "")
    return "" if value.strip().startswith("${") else value


def describe_login() -> str:
    """What the server will log in with, minus the password, for error messages."""
    if os.environ.get("SAGE50_CONNECTION_STRING"):
        return "using SAGE50_CONNECTION_STRING"
    return (f"data source={env('SAGE50_DSN') or '(auto)'}, user={env('SAGE50_USER') or '(none)'}, "
            f"password={'set' if env('SAGE50_PASSWORD') else 'blank'}")


def connection_string() -> str | None:
    if cs := os.environ.get("SAGE50_CONNECTION_STRING"):
        return cs
    dsn = env("SAGE50_DSN").strip()
    if not dsn and env("SAGE50_USER"):
        found = find_sage_dsns()
        if len(found) == 1:
            dsn = next(iter(found))
        elif found:
            raise DsnChoiceNeeded("This PC has more than one Sage data source: " + ", ".join(sorted(found))
                                  + ". Set SAGE50_DSN (the extension's 'Sage data source' setting) to the one "
                                    "for the company you want.")
        else:
            raise DsnChoiceNeeded("No Sage 50 ODBC data source found for 64-bit programs. Sage creates one "
                                  "(SageLine50vXX) when it's installed; if it's missing, install Sage's 64-bit ODBC "
                                  "driver (Sage KB 200427112347837) and create a System DSN pointing at the "
                                  "company's ACCDATA folder.")
    if not dsn:
        return None
    parts = [f"DSN={dsn}"]
    if user := env("SAGE50_USER").strip():
        parts.append(f"UID={user}")
        # Always send PWD with a user: Sage rejects a login with no PWD even when the password is blank,
        # and PowerShell can't set an environment variable to an empty string.
        parts.append(f"PWD={env('SAGE50_PASSWORD')}")
    return ";".join(parts) + ";"


def currency() -> str | None:
    return os.environ.get("SAGE50_CURRENCY") or None


def tool_filter() -> frozenset[str] | None:
    raw = os.environ.get("SAGE50_TOOLS", "").strip()
    if not raw or raw.lower() == "all":
        return None
    if raw.lower() == "core":
        return CORE_TOOLS
    return frozenset(t.strip() for t in raw.split(",") if t.strip())
