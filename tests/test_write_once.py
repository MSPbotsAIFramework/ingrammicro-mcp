"""A change is sent once: no retry, no redirect; an unclear outcome says it may have run, and is never retryable."""
import json

import httpx
import pytest

from ingrammicro_mcp.api_client import GeneratedClient, IngramMicroClient, IngramMicroError
from ingrammicro_mcp.cloud_api_client import CloudMarketplaceClient
from ingrammicro_mcp.tools import orders, quotes, returns, cloud
from ingrammicro_mcp import _http

BASE = "https://api.example"


def _client():
    return IngramMicroClient("id", "sec", "123", "US", "s", BASE)


@pytest.fixture
def net(monkeypatch):
    """Route both shared pools to one handler; records every request that is not the login."""
    box = {"handler": None, "sent": []}

    async def send(client, request, **kw):
        await request.aread()
        if request.url.path.endswith("/oauth20/token"):
            return httpx.Response(200, json={"access_token": "tok"}, request=request)
        box["sent"].append((request, client.follow_redirects))
        return box["handler"](request)

    async def nosleep(*a, **k):
        return None

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr("asyncio.sleep", nosleep)
    monkeypatch.setattr(_http, "_http_client", None)
    monkeypatch.setattr(_http, "_write_client", None)
    return box


CHANGES = [
    ("POST", lambda c: c.write("POST", "/resellers/v6/orders", {"a": 1})),
    ("PUT", lambda c: c.put("/resellers/v6/orders/20-1", {"actionCode": "x"}, {"a": 1})),
    ("DELETE", lambda c: c.delete("/resellers/v6/orders/20-1")),
    ("POST", lambda c: GeneratedClient(c).request("POST", "/resellers/v6/returns/create", json_body={"list": []})),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", CHANGES)
@pytest.mark.parametrize("status", [500, 502, 503, 504, 408])
async def test_5xx_is_sent_once_and_unknown(net, method, call, status):
    net["handler"] = lambda r: httpx.Response(status, json={"message": "x"})
    with pytest.raises(IngramMicroError) as e:
        await call(_client())
    assert len(net["sent"]) == 1
    env = json.loads(e.value.to_envelope())["error"]
    assert "may already have been carried out" in env["message"] and env["retryable"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", CHANGES)
async def test_network_error_is_unknown_and_not_retried(net, method, call):
    n = []

    def boom(r):
        n.append(1)
        raise httpx.ReadTimeout("t", request=r)

    net["handler"] = boom
    with pytest.raises(IngramMicroError) as e:
        await call(_client())
    assert len(n) == 1
    env = json.loads(e.value.to_envelope())["error"]
    assert "may already have been carried out" in env["message"] and env["retryable"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", CHANGES)
async def test_redirect_not_followed_and_unknown(net, method, call):
    net["handler"] = lambda r: httpx.Response(302, headers={"Location": BASE + "/elsewhere"})
    with pytest.raises(IngramMicroError) as e:
        await call(_client())
    assert len(net["sent"]) == 1 and net["sent"][0][1] is False
    assert "may already have been carried out" in json.loads(e.value.to_envelope())["error"]["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", CHANGES)
@pytest.mark.parametrize("resp", [
    httpx.Response(200, content=b"<html>ok</html>"),
    httpx.Response(200, content=b""),
])
async def test_200_without_json_is_unknown(net, method, call, resp):
    net["handler"] = lambda r: resp
    with pytest.raises(IngramMicroError) as e:
        await call(_client())
    env = json.loads(e.value.to_envelope())["error"]
    assert "may already have been carried out" in env["message"] and env["retryable"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", CHANGES)
async def test_429_not_run_and_retryable_but_not_retried(net, method, call):
    net["handler"] = lambda r: httpx.Response(429, json={"message": "slow"})
    with pytest.raises(IngramMicroError) as e:
        await call(_client())
    assert len(net["sent"]) == 1
    env = json.loads(e.value.to_envelope())["error"]
    assert "Nothing was changed" in env["message"] and env["retryable"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("method,call", CHANGES)
async def test_4xx_shows_the_vendor_reason(net, method, call):
    net["handler"] = lambda r: httpx.Response(422, json={"message": "customerOrderNumber already exists"})
    with pytest.raises(IngramMicroError) as e:
        await call(_client())
    env = json.loads(e.value.to_envelope())["error"]
    assert env["message"] == "customerOrderNumber already exists" and env["retryable"] is False


@pytest.mark.asyncio
async def test_json_answer_and_204_are_success(net):
    net["handler"] = lambda r: httpx.Response(202, json={"confirmationNumber": "c1"})
    assert await _client().delete("/resellers/v6/orders/1") == {"confirmationNumber": "c1"}
    net["handler"] = lambda r: httpx.Response(204)
    assert await _client().delete("/resellers/v6/orders/1") is None


@pytest.mark.asyncio
async def test_reads_sent_as_post_are_still_retried(net):
    calls = []

    def h(r):
        calls.append(1)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, json={"ok": 1})

    net["handler"] = h
    out = await GeneratedClient(_client()).request("POST", "/resellers/v6/freightestimate", json_body={}, read_only=True)
    assert out == {"ok": 1} and len(calls) == 3


@pytest.mark.asyncio
async def test_cloud_change_order_sent_once(net):
    net["handler"] = lambda r: httpx.Response(503, text="down")
    c = CloudMarketplaceClient("k", "cust", "https://cloud.example")
    with pytest.raises(IngramMicroError) as e:
        await c.create_change_order("sub-1", [{"mpn": "m", "quantity": 1}])
    assert len(net["sent"]) == 1
    assert "may already have been carried out" in json.loads(e.value.to_envelope())["error"]["message"]
    net["sent"].clear()
    net["handler"] = lambda r: httpx.Response(200, content=b"not json")
    with pytest.raises(IngramMicroError) as e:
        await c.create_change_order("sub-1", [{"mpn": "m", "quantity": 1}])
    assert "may already have been carried out" in e.value.to_envelope()


@pytest.mark.asyncio
async def test_old_tools_report_unknown_outcome(net):
    from mcp.server.fastmcp import FastMCP

    net["handler"] = lambda r: httpx.Response(500, json={"message": "boom"})
    mcp = FastMCP("t")
    orders.register(mcp, _client)
    quotes.register(mcp, _client)
    returns.register(mcp, _client)
    cases = {
        "ingrammicro_create_order": {"customer_order_number": "p", "lines": [{"ingramPartNumber": "1", "quantity": 1}]},
        "ingrammicro_modify_order": {"order_number": "20-1", "action_code": "x"},
        "ingrammicro_cancel_order": {"order_number": "20-1"},
    }
    for name, args in cases.items():
        net["sent"].clear()
        res = await mcp.call_tool(name, args)
        text = res[0][0].text if isinstance(res, tuple) else res[0].text
        err = json.loads(text)["error"]
        assert "may already have been carried out" in err["message"] and err["retryable"] is False, name
        assert len(net["sent"]) == 1, name


@pytest.mark.asyncio
async def test_login_secret_is_not_logged(net, caplog):
    import logging

    from ingrammicro_mcp.config import Settings
    from ingrammicro_mcp.server import create_mcp_server

    create_mcp_server(Settings())
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING
