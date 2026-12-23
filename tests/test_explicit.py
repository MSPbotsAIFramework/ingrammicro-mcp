# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""Tools shipped switched off, over HTTP as a gateway or the Context Engine calls this server."""
import httpx
import pytest
from starlette.testclient import TestClient

from ingrammicro_mcp import __main__ as entry
from ingrammicro_mcp.config import Settings
from ingrammicro_mcp.server import create_mcp_server
from ingrammicro_mcp.tools import explicit
from ingrammicro_mcp.tools.generated_ops import OPS

OPEN = {explicit.HEADER: "1"}
CREDS = {
    "X-IngramMicro-Client-Id": "id",
    "X-IngramMicro-Client-Secret": "secret",
    "X-IngramMicro-Customer-Number": "20-222222",
    "X-IngramMicro-Country-Code": "US",
}
ALL = {op["name"] for op in OPS}


@pytest.fixture
def rpc(monkeypatch):
    sent = []

    async def send(client, request, **kw):
        sent.append(request)
        if "oauth" in request.url.path:
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600}, request=request)
        return httpx.Response(200, json={"catalog": []}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    settings = Settings()
    app = entry._build_http_app(create_mcp_server(settings, check_grant=explicit.opened), settings)
    with TestClient(app) as client:

        def call(method, params=None, headers=None):
            r = client.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                headers={"Accept": "application/json, text/event-stream", **CREDS, **(headers or {})},
            )
            assert r.status_code == 200, r.text
            return r.json()["result"]

        call.sent = sent
        yield call


def tools(result):
    return {t["name"]: t for t in result["tools"]}


@pytest.mark.asyncio
async def test_listed_only_with_the_header(rpc):
    before = tools(rpc("tools/list"))
    after = tools(rpc("tools/list", headers=OPEN))
    new = set(after) - set(before)
    assert new == ALL
    assert all(after[n]["_meta"][explicit.MARK] is True for n in new)
    assert {n: after[n] for n in before} == before
    assert set(before) == {t.name for t in await create_mcp_server(Settings()).list_tools()}  # as built without any grant
    assert set(tools(rpc("tools/list"))) == set(before)


def test_a_generated_tool_is_refused_without_the_header(rpc):
    call = {"name": "ingrammicro_catalog_search", "arguments": {}}
    refused = rpc("tools/call", call)
    assert refused["isError"] and "Unknown tool" in refused["content"][0]["text"]
    assert not rpc.sent
    assert not rpc("tools/call", call, OPEN).get("isError")
    assert any(r.url.path == "/resellers/v6/catalog" for r in rpc.sent)


def test_every_class_is_listed_and_runs_with_the_header(rpc):
    after = tools(rpc("tools/list", headers=OPEN))
    assert {op["cls"] for op in OPS} == {"read", "restricted_read", "high_risk"}
    for op in OPS:
        assert after[op["name"]]["_meta"][explicit.MARK] is True
        assert "confirm" not in after[op["name"]]["inputSchema"].get("properties", {})


def test_a_change_is_refused_without_the_header(rpc):
    for op in OPS:
        if op["cls"] in ("write", "high_risk"):
            assert rpc("tools/call", {"name": op["name"], "arguments": {}})["isError"]
    assert not rpc.sent


def test_production_entry_passes_the_gate(monkeypatch):
    seen = {}
    real = entry.create_mcp_server
    monkeypatch.setattr(entry, "create_mcp_server", lambda s, check_grant=None: seen.setdefault("grant", check_grant) and real(s))
    monkeypatch.setattr(entry.sys, "argv", ["x"])
    settings = Settings(mcp_transport="stdio")
    monkeypatch.setattr(entry, "get_settings", lambda: settings)
    monkeypatch.setattr("mcp.server.fastmcp.FastMCP.run", lambda self, transport=None: None)
    entry.main()
    assert seen["grant"] is explicit.opened
