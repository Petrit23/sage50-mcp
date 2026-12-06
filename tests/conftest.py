import asyncio
import datetime as dt
import json

import pytest

from sage50_mcp.demo import DemoBackend
from sage50_mcp.server import build_server
from sage50_mcp.service import Service

TODAY = dt.date(2026, 12, 6)


@pytest.fixture(scope="session")
def backend():
    return DemoBackend(TODAY)


@pytest.fixture()
def svc(backend):
    return Service(backend, today=lambda: TODAY)


@pytest.fixture()
def server(backend, monkeypatch):
    monkeypatch.delenv("SAGE50_TOOLS", raising=False)
    return build_server(backend, today=lambda: TODAY)


def call(server, name, args=None):
    result = asyncio.run(server.call_tool(name, args or {}))
    return json.loads(result.content[0].text)
