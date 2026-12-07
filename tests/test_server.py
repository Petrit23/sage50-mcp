import asyncio
import json
import os
import subprocess
import sys

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from sage50_mcp import config
from sage50_mcp.server import build_server

from .conftest import TODAY, call


def test_every_tool_is_read_only_and_works(server):
    tools = asyncio.run(server.list_tools())
    assert len(tools) == 14
    assert all(t.annotations.read_only_hint for t in tools)
    args = {"find_accounts": {"kind": "customer"}, "get_account": {"kind": "customer", "ref": "ATLANTIC"},
            "get_invoice": {"number": 10500}, "query": {"sql": "SELECT STOCK_CODE FROM STOCK"}}
    for t in tools:
        result = asyncio.run(server.call_tool(t.name, args.get(t.name, {})))
        assert not result.is_error, t.name


def test_query_rejects_writes(server):
    with pytest.raises(ToolError, match="Only SELECT"):
        asyncio.run(server.call_tool("query", {"sql": "DELETE FROM SALES_LEDGER"}))


def test_core_menu(backend, monkeypatch):
    monkeypatch.setenv("SAGE50_TOOLS", "core")
    srv = build_server(backend, today=lambda: TODAY)
    assert {t.name for t in asyncio.run(srv.list_tools())} == set(config.CORE_TOOLS)


def test_cli_demo_entry_point():
    """The real entry point (`python -m sage50_mcp --demo`) over stdio, through an MCP client session."""
    from mcp import Client, StdioServerParameters
    env = {k: v for k, v in os.environ.items() if not k.startswith("SAGE50_")}
    params = StdioServerParameters(command=sys.executable, args=["-m", "sage50_mcp", "--demo"], env=env)

    async def go():
        async with Client(params) as client:
            tools = (await client.list_tools()).tools
            result = await client.call_tool("company_info", {})
            return tools, result

    tools, result = asyncio.run(asyncio.wait_for(go(), 90))
    assert len(tools) == 14
    assert not result.is_error and "Demo Catering Supplies" in result.content[0].text


def test_no_connection_configured_exits_cleanly():
    env = {k: v for k, v in os.environ.items() if not k.startswith("SAGE50_")}
    proc = subprocess.run([sys.executable, "-m", "sage50_mcp"], capture_output=True, text=True, timeout=30, env=env)
    assert proc.returncode == 2 and "SAGE50_DSN" in proc.stderr


def test_connection_string_from_env(monkeypatch):
    monkeypatch.delenv("SAGE50_CONNECTION_STRING", raising=False)
    monkeypatch.setenv("SAGE50_DSN", "SageLine50v33")
    monkeypatch.setenv("SAGE50_USER", "MANAGER")
    monkeypatch.setenv("SAGE50_PASSWORD", "pw")
    assert config.connection_string() == "DSN=SageLine50v33;UID=MANAGER;PWD=pw;"


def test_columns_used_are_documented_by_sage():
    """Every column the demo schema uses is in Sage's own reference or KB articles."""
    import pathlib
    from sage50_mcp.demo import SCHEMA
    official = json.loads((pathlib.Path(__file__).parents[1] / "docs" / "official_columns.json").read_text())
    # Columns documented in KB articles rather than the Report Designer reference:
    kb = {"AUDIT_HEADER.HEADER_NUMBER", "AUDIT_SPLIT.HEADER_NUMBER", "AUDIT_SPLIT.SPLIT_NUMBER",
          "AUDIT_HEADER.DELETED_FLAG", "AUDIT_SPLIT.DELETED_FLAG", "AUDIT_SPLIT.VAT_FLAG_CODE",
          "INVOICE.INVOICE_TYPE_CODE", "INVOICE.POSTED_CODE", "INVOICE_ITEM.INVOICE_NUMBER",
          "SALES_ORDER.ALLOCATE_STATUS_CODE", "SOP_ITEM.ORDER_NUMBER", "POP_ITEM.ORDER_NUMBER", "COMPANY.VAT_CASH"}
    undocumented = [f"{t}.{c}" for t, cols in SCHEMA.items() for c in cols
                    if c not in official.get(t, []) and f"{t}.{c}" not in kb]
    assert not undocumented, undocumented


def test_selftest_on_demo():
    env = {k: v for k, v in os.environ.items() if not k.startswith("SAGE50_")}
    proc = subprocess.run([sys.executable, "-m", "sage50_mcp", "--demo", "selftest"], capture_output=True, text=True,
                          timeout=120, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "All good." in proc.stdout and "FAIL" not in proc.stdout
    assert "Burren" not in proc.stdout and "BURREN" not in proc.stdout  # no business data


def test_blank_password_still_sends_pwd(monkeypatch):
    monkeypatch.delenv("SAGE50_CONNECTION_STRING", raising=False)
    monkeypatch.delenv("SAGE50_PASSWORD", raising=False)
    monkeypatch.setenv("SAGE50_DSN", "SageDemo64")
    monkeypatch.setenv("SAGE50_USER", "MANAGER")
    assert config.connection_string() == "DSN=SageDemo64;UID=MANAGER;PWD=;"


def test_dsn_autodetect(monkeypatch):
    import types
    monkeypatch.delenv("SAGE50_CONNECTION_STRING", raising=False)
    monkeypatch.delenv("SAGE50_DSN", raising=False)
    monkeypatch.setenv("SAGE50_USER", "MANAGER")
    fake = types.SimpleNamespace(dataSources=lambda: {"SageLine50v32": "Sage Line 50 v32", "Excel Files": "Microsoft Excel Driver"})
    monkeypatch.setitem(sys.modules, "pyodbc", fake)
    assert config.connection_string() == "DSN=SageLine50v32;UID=MANAGER;PWD=;"
    fake.dataSources = lambda: {"SageLine50v32": "Sage Line 50 v32", "SageDemo64": "Sage Line 50 v32"}
    with pytest.raises(config.DsnChoiceNeeded, match="more than one"):
        config.connection_string()


def test_unfilled_extension_placeholders_are_blank(monkeypatch):
    monkeypatch.delenv("SAGE50_CONNECTION_STRING", raising=False)
    monkeypatch.setenv("SAGE50_DSN", "SageDemo64")
    monkeypatch.setenv("SAGE50_USER", "MANAGER")
    monkeypatch.setenv("SAGE50_PASSWORD", "${user_config.sage_password}")
    assert config.connection_string() == "DSN=SageDemo64;UID=MANAGER;PWD=;"
    assert config.describe_login() == "data source=SageDemo64, user=MANAGER, password=blank"
