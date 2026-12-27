"""Regression tests for MCP stdio cleanliness, region fallback, and 401 scope errors."""

import asyncio
import importlib

import httpx
import pytest

from tiktok_shop_mcp import client as client_mod
from tiktok_shop_mcp.config import ShopCredentials


def test_cli_prints_to_stderr_not_stdout(monkeypatch, capsys):
    main_mod = importlib.import_module("tiktok_shop_mcp.main")
    monkeypatch.setattr(main_mod, "run_server", lambda: None)
    main_mod.cli()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Starting TikTok Shop MCP Server" in captured.err


def test_shop_credentials_region_fallback():
    creds = ShopCredentials(
        {
            "seller_name": "JabiLabs",
            "region": "PH",
            "app_key": "k",
            "app_secret": "s",
            "access_token": "t",
        }
    )
    assert creds.seller_base_region == "PH"


def test_401_missing_scope_does_not_refresh_token(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            401,
            json={
                "code": 105005,
                "message": "Access denied. This app has not been granted any access scope required by this endpoint.",
            },
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        client_mod.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )

    shop = ShopCredentials(
        {
            "seller_name": "JabiLabs",
            "app_key": "k",
            "app_secret": "s",
            "access_token": "tok",
            "refresh_token": "ref",
        }
    )
    api = client_mod.TikTokShopClient(shop)

    async def fail_refresh():
        raise AssertionError("refresh_access_token should not run on 105005")

    monkeypatch.setattr(api, "refresh_access_token", fail_refresh)

    with pytest.raises(Exception) as excinfo:
        asyncio.run(api._make_request("POST", "order", "orders/search", params={"page_size": "5"}))

    assert "105005" in str(excinfo.value)
    assert "Access denied" in str(excinfo.value)
    assert len(calls) == 1
