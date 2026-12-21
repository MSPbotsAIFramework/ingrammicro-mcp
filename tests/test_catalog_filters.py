"""Public Resellers v6 catalog filtering via the existing product projection."""

from unittest.mock import AsyncMock

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from ingrammicro_mcp.tools.catalog import register


@pytest.mark.asyncio
async def test_wire_fields_and_unchanged_legacy_request():
    app = FastMCP()
    client = AsyncMock()
    client.get.return_value = {"catalog": [{"vendorPartNumber": "synthetic-product"}]}
    register(app, lambda: client)
    tool = "ingrammicro_search_products"
    result = await app.call_tool(tool, {"group_name": " Annual Plan ", "plan_id": "00002", "page_number": 3})
    assert "synthetic-product" in str(result)
    assert client.get.await_args.args == ("/resellers/v6/catalog",)
    params = client.get.await_args.kwargs["params"]
    assert {k: v for k, v in params.items() if v is not None} == {
        "groupName": "Annual Plan", "planID": "00002", "pageNumber": 3,
    }
    await app.call_tool(tool, {})
    assert "planID" not in client.get.await_args.kwargs["params"]
    assert "groupName" not in client.get.await_args.kwargs["params"]


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [
    {"group_name": "  "}, {"plan_id": ""}, {"plan_id": 12}, {"plan_id": "p" * 129}
])
async def test_invalid_filters_rejected_locally(args):
    app = FastMCP()
    client = AsyncMock()
    register(app, lambda: client)
    with pytest.raises(ToolError):
        await app.call_tool("ingrammicro_search_products", args)
    client.get.assert_not_called()
