"""Tests for delete_products_tool: write gate, dry-run preview, DELETE signing, and read-back."""

import asyncio
import json

import httpx

from tests.test_product_write import ALLOWED, OTHER, SHOP_IDS, http  # noqa: F401
from tiktok_shop_mcp import server


def _run(coro):
    return json.loads(asyncio.run(coro))


def test_delete_products_refused_without_write_guard(http, monkeypatch):
    monkeypatch.delenv("TIKTOK_SHOP_WRITE_SHOPS", raising=False)
    monkeypatch.delenv("TIKTOK_SHOP_WRITE_SHOP_IDS", raising=False)
    out = _run(
        server.delete_products_tool(
            seller_name=ALLOWED,
            product_ids=["1729758663834372547"],
        )
    )
    assert out["error"] is True
    assert out["refused"] is True
    assert out["sent"] is False
    assert http.calls == []


def test_delete_products_refused_for_other_shop(http, monkeypatch):
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOPS", ALLOWED)
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOP_IDS", SHOP_IDS[ALLOWED])
    out = _run(
        server.delete_products_tool(
            seller_name=OTHER,
            product_ids=["1729758663834372547"],
        )
    )
    assert out["error"] is True
    assert out["refused"] is True
    assert http.calls == []


def test_delete_products_dry_run_builds_delete_request(http, monkeypatch):
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOPS", ALLOWED)
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOP_IDS", SHOP_IDS[ALLOWED])
    out = _run(
        server.delete_products_tool(
            seller_name=ALLOWED,
            product_ids=["1729758663834372547"],
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is True
    assert out["sent"] is False
    assert out["request"] == {
        "method": "DELETE",
        "path": "/product/202309/products",
        "content_type": "application/json",
        "body": {"product_ids": ["1729758663834372547"]},
    }
    assert http.calls == []


def test_delete_products_live_sends_delete_and_reads_back(http, monkeypatch):
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOPS", ALLOWED)
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOP_IDS", SHOP_IDS[ALLOWED])

    def handler(request):
        if request.method == "DELETE" and request.url.path == "/product/202309/products":
            assert json.loads(request.content.decode()) == {
                "product_ids": ["1729758663834372547"]
            }
            return httpx.Response(200, json={"code": 0, "data": {"errors": []}, "request_id": "del1"})
        if request.method == "GET" and request.url.path.endswith("/1729758663834372547"):
            return httpx.Response(200, json={"code": 0, "data": {"id": "1729758663834372547", "status": "DELETED"}})
        return httpx.Response(404, json={"code": 1, "message": "unexpected"})

    http.handler = handler
    out = _run(
        server.delete_products_tool(
            seller_name=ALLOWED,
            product_ids=["1729758663834372547"],
            dry_run=False,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is False
    assert out["sent"] is True
    assert out["all_ok"] is True
    assert out["read_back"] == [
        {"product_id": "1729758663834372547", "status": "DELETED", "error": None}
    ]
    assert len(http.calls) == 2
    assert http.calls[0].method == "DELETE"
