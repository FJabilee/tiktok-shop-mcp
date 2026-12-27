"""Unit tests for Affiliate Seller Collaboration & Creator Marketplace MCP tools.

Covers:
- Read-only tools: exact path, HTTP method, query params, JSON body, validation, formatting
- Write-guard enforcement across all write tools: missing env vars, wrong shop name, mismatched shop_id
- dry_run=True default: exact request preview with zero HTTP traffic
- dry_run=False live path: single HMAC-SHA256 signed HTTP request, header-only token, response handling
"""

import asyncio
import json
from urllib.parse import parse_qsl

import httpx
import pytest

from tests.test_product_write import ALLOWED, FAKE_SECRET, FAKE_TOKEN, OTHER, SHOP_IDS, http  # noqa: F401
from tiktok_shop_mcp import server
from tiktok_shop_mcp.client import generate_sign

SAMPLE_PRODUCT_ID = "1729758663834372547"
SAMPLE_TARGET_ID = "7365861555575916210"
SAMPLE_OPEN_ID_1 = "NT9mhwAAAADlvZf3rbzk83aPVTwUg6EhbrJAeqUDf6GwmO_LQy5Azg"
SAMPLE_OPEN_ID_2 = "uACafQAAAABmUU2qon4R0vUYvUVS3QC6CICP2m5A2-wd77j8R9G0yg"
SAMPLE_END_TIME = 1800000000


def _run(coro):
    return json.loads(asyncio.run(coro))


def _allow_writes(monkeypatch, shop_name=ALLOWED, shop_id=None):
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOPS", shop_name)
    monkeypatch.setenv("TIKTOK_SHOP_WRITE_SHOP_IDS", shop_id if shop_id is not None else SHOP_IDS[shop_name])


def _assert_signed_write(request, expected_method, expected_path, expected_body):
    assert request.method == expected_method
    assert request.url.path == expected_path
    assert request.headers.get("x-tts-access-token") == FAKE_TOKEN
    query = dict(parse_qsl(request.url.query.decode()))
    assert "access_token" not in query
    assert query["shop_cipher"] == "fake-cipher"
    raw_body = request.content.decode()
    assert json.loads(raw_body) == expected_body
    expected_sign = generate_sign(expected_path, query, raw_body, FAKE_SECRET)
    assert query["sign"] == expected_sign


def _all_write_invocations():
    """(tool_name, kwargs_without_seller_or_dry_run) for all affiliate write tools."""
    return [
        (
            "create_open_collaboration_tool",
            {"product_id": SAMPLE_PRODUCT_ID, "commission_rate": 1500},
        ),
        (
            "edit_open_collaboration_settings_tool",
            {"auto_add_enable": True, "commission_rate": 1500},
        ),
        (
            "remove_open_collaboration_tool",
            {"product_id": SAMPLE_PRODUCT_ID},
        ),
        (
            "create_target_collaboration_tool",
            {
                "name": "PH Micro Creators Batch 1",
                "end_time": SAMPLE_END_TIME,
                "products": [{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 2000}],
                "creator_user_open_ids": [SAMPLE_OPEN_ID_1, SAMPLE_OPEN_ID_2],
                "seller_contact_info": {"email": "collabs@jabilabs.com"},
            },
        ),
        (
            "remove_target_collaboration_tool",
            {"target_collaboration_id": SAMPLE_TARGET_ID},
        ),
    ]


# ─── Read-only tool tests ───


def test_search_open_collaborations_tool_request_and_response(http):
    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/affiliate_seller/202412/open_collaborations/search"
        query = dict(parse_qsl(request.url.query.decode()))
        assert query["page_size"] == "50"
        assert query["sort_field"] == "product_original_price"
        assert query["sort_order"] == "DESC"
        assert query["page_token"] == "tok_next"
        assert json.loads(request.content.decode()) == {
            "keyword_type": "PRODUCT_ID",
            "keyword": SAMPLE_PRODUCT_ID,
            "top_level_category_id": "600001",
        }
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "open_collaborations": [
                        {"id": "7001", "status": "NORMAL", "current_commission": {"rate": 1500}}
                    ],
                    "total_count": 1,
                    "next_page_token": "tok_2",
                },
            },
        )

    http.handler = handler
    out = _run(
        server.search_open_collaborations_tool(
            seller_name=ALLOWED,
            page_size=50,
            page_token="tok_next",
            keyword_type="PRODUCT_ID",
            keyword=SAMPLE_PRODUCT_ID,
            top_level_category_id="600001",
            sort_field="product_original_price",
            sort_order="DESC",
        )
    )
    assert out["success"] is True
    assert out["seller_name"] == ALLOWED
    assert out["count"] == 1
    assert out["total_count"] == 1
    assert out["next_page_token"] == "tok_2"
    assert out["open_collaborations"][0]["id"] == "7001"
    assert len(http.calls) == 1


def test_search_open_collaborations_validation(http):
    out = _run(server.search_open_collaborations_tool(seller_name=ALLOWED, keyword_type="PRODUCT_ID"))
    assert out["error"] is True
    assert "together" in out["message"]

    out2 = _run(server.search_open_collaborations_tool(seller_name=ALLOWED, page_size=101))
    assert out2["error"] is True
    assert "page_size" in out2["message"]
    assert http.calls == []


def test_get_open_collaboration_settings_tool(http):
    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/affiliate_seller/202409/open_collaboration_settings"
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "open_collaboration_settings": {
                        "auto_add_product": {"enable": True, "commission_rate": 1500}
                    }
                },
            },
        )

    http.handler = handler
    out = _run(server.get_open_collaboration_settings_tool(seller_name=ALLOWED))
    assert out["success"] is True
    assert out["data"]["open_collaboration_settings"]["auto_add_product"]["commission_rate"] == 1500
    assert len(http.calls) == 1


def test_search_target_collaborations_tool_request_and_response(http):
    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/affiliate_seller/202508/target_collaborations/search"
        query = dict(parse_qsl(request.url.query.decode()))
        assert query["page_size"] == "50"
        assert json.loads(request.content.decode()) == {
            "collaboration_status": "ONGOING",
            "creator_accept_status": "ACCEPT",
            "free_sample_setting": "WITH_FREE_SAMPLE",
            "creator_user_open_id": SAMPLE_OPEN_ID_1,
            "collaboration_type": "STANDARD",
            "search_param": {
                "keyword_type": "TARGET_COLLABORATION_NAME",
                "keyword": "PH Micro",
            },
        }
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "target_collaborations": [{"id": SAMPLE_TARGET_ID, "name": "PH Micro"}],
                    "total_count": 1,
                    "next_page_token": "",
                },
            },
        )

    http.handler = handler
    out = _run(
        server.search_target_collaborations_tool(
            seller_name=ALLOWED,
            collaboration_status="ONGOING",
            page_size=50,
            creator_accept_status="ACCEPT",
            free_sample_setting="WITH_FREE_SAMPLE",
            creator_user_open_id=SAMPLE_OPEN_ID_1,
            collaboration_type="STANDARD",
            keyword_type="TARGET_COLLABORATION_NAME",
            keyword="PH Micro",
        )
    )
    assert out["success"] is True
    assert out["count"] == 1
    assert out["next_page_token"] is None
    assert out["target_collaborations"][0]["id"] == SAMPLE_TARGET_ID
    assert len(http.calls) == 1


def test_search_target_collaborations_validation(http):
    out = _run(server.search_target_collaborations_tool(seller_name=ALLOWED, page_size=25))
    assert out["error"] is True
    assert "page_size" in out["message"]

    out2 = _run(
        server.search_target_collaborations_tool(seller_name=ALLOWED, collaboration_status="INVALID")
    )
    assert out2["error"] is True
    assert "collaboration_status" in out2["message"]
    assert http.calls == []


def test_get_target_collaboration_detail_tool_and_traversal_guard(http):
    def handler(request):
        assert request.method == "GET"
        assert request.url.path == f"/affiliate_seller/202508/target_collaborations/{SAMPLE_TARGET_ID}"
        return httpx.Response(
            200,
            json={"code": 0, "data": {"target_collaboration": {"id": SAMPLE_TARGET_ID, "name": "Batch 1"}}},
        )

    http.handler = handler
    out = _run(
        server.get_target_collaboration_detail_tool(
            target_collaboration_id=SAMPLE_TARGET_ID,
            seller_name=ALLOWED,
        )
    )
    assert out["success"] is True
    assert out["data"]["target_collaboration"]["id"] == SAMPLE_TARGET_ID

    bad = _run(
        server.get_target_collaboration_detail_tool(
            target_collaboration_id="123/../orders",
            seller_name=ALLOWED,
        )
    )
    assert bad["error"] is True
    assert len(http.calls) == 1


def test_search_creator_marketplace_tool_request_and_response(http):
    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/affiliate_seller/202608/marketplace_creators/search"
        query = dict(parse_qsl(request.url.query.decode()))
        assert query["page_size"] == "20"
        assert query["page_token"] == "p1"
        assert json.loads(request.content.decode()) == {
            "keyword": "desk",
            "search_key": "sk_1",
            "gmv_ranges": ["GMV_RANGE_100_1000"],
            "units_sold_ranges": ["UNITS_SOLD_RANGE_10_100"],
            "follower_demographics": {"count_range": {"count_ge": 1000, "count_le": 50000}},
            "data_groups": ["BASIC_CREATOR_INFORMATION", "SALES_AND_GMV"],
        }
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "creators": [{"creator_open_id": SAMPLE_OPEN_ID_1, "username": "phcreator"}],
                    "next_page_token": "p2",
                    "search_key": "sk_1",
                },
            },
        )

    http.handler = handler
    out = _run(
        server.search_creator_marketplace_tool(
            seller_name=ALLOWED,
            page_size=20,
            page_token="p1",
            keyword="desk",
            search_key="sk_1",
            gmv_ranges=["GMV_RANGE_100_1000"],
            units_sold_ranges=["UNITS_SOLD_RANGE_10_100"],
            follower_demographics={"count_range": {"count_ge": 1000, "count_le": 50000}},
            data_groups=["BASIC_CREATOR_INFORMATION", "SALES_AND_GMV"],
        )
    )
    assert out["success"] is True
    assert out["count"] == 1
    assert out["search_key"] == "sk_1"
    assert out["next_page_token"] == "p2"
    assert out["creators"][0]["creator_open_id"] == SAMPLE_OPEN_ID_1
    assert len(http.calls) == 1


def test_search_creator_marketplace_validation(http):
    out = _run(server.search_creator_marketplace_tool(seller_name=ALLOWED, page_size=15))
    assert out["error"] is True
    assert "page_size" in out["message"]

    out2 = _run(server.search_creator_marketplace_tool(seller_name=ALLOWED, gmv_ranges=["BAD"]))
    assert out2["error"] is True
    assert "gmv_ranges" in out2["message"]
    assert http.calls == []


def test_get_marketplace_creator_performance_tool(http):
    def handler(request):
        assert request.method == "GET"
        assert request.url.path == f"/affiliate_seller/202608/marketplace_creators/{SAMPLE_OPEN_ID_1}"
        query = dict(parse_qsl(request.url.query.decode()))
        assert query["data_groups"] == "BASIC_CREATOR_INFORMATION,SALES_AND_GMV"
        return httpx.Response(
            200,
            json={"code": 0, "data": {"creator": {"username": "phcreator", "follower_count": 4200}}},
        )

    http.handler = handler
    out = _run(
        server.get_marketplace_creator_performance_tool(
            creator_open_id=SAMPLE_OPEN_ID_1,
            data_groups=["BASIC_CREATOR_INFORMATION", "SALES_AND_GMV"],
            seller_name=ALLOWED,
        )
    )
    assert out["success"] is True
    assert out["data"]["creator"]["username"] == "phcreator"

    bad = _run(
        server.get_marketplace_creator_performance_tool(
            creator_open_id="../bad",
            seller_name=ALLOWED,
        )
    )
    assert bad["error"] is True
    assert len(http.calls) == 1


# ─── Write-guard refusal tests (every write tool, all 3 failure modes) ───


@pytest.mark.parametrize("tool_name,kwargs", _all_write_invocations())
def test_write_tools_refused_without_env_vars(tool_name, kwargs, http, monkeypatch):
    monkeypatch.delenv("TIKTOK_SHOP_WRITE_SHOPS", raising=False)
    monkeypatch.delenv("TIKTOK_SHOP_WRITE_SHOP_IDS", raising=False)
    out = _run(getattr(server, tool_name)(seller_name=ALLOWED, **kwargs))
    assert out["error"] is True
    assert out["refused"] is True
    assert out["sent"] is False
    assert http.calls == []


@pytest.mark.parametrize("tool_name,kwargs", _all_write_invocations())
def test_write_tools_refused_for_wrong_shop_name(tool_name, kwargs, http, monkeypatch):
    _allow_writes(monkeypatch, ALLOWED)
    out = _run(getattr(server, tool_name)(seller_name=OTHER, **kwargs))
    assert out["error"] is True
    assert out["refused"] is True
    assert out["sent"] is False
    assert http.calls == []


@pytest.mark.parametrize("tool_name,kwargs", _all_write_invocations())
def test_write_tools_refused_for_mismatched_shop_id(tool_name, kwargs, http, monkeypatch):
    _allow_writes(monkeypatch, ALLOWED, shop_id="9999999999999999999")
    out = _run(getattr(server, tool_name)(seller_name=ALLOWED, **kwargs))
    assert out["error"] is True
    assert out["refused"] is True
    assert out["sent"] is False
    assert "shop_id" in out["message"]
    assert http.calls == []


# ─── dry_run=True (default) tests: exact request preview, zero HTTP calls ───


def test_create_open_collaboration_dry_run(http, monkeypatch):
    _allow_writes(monkeypatch)
    out = _run(
        server.create_open_collaboration_tool(
            seller_name=ALLOWED,
            product_id=SAMPLE_PRODUCT_ID,
            commission_rate=1500,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is True
    assert out["sent"] is False
    assert out["commission_percent"] == "15.00%"
    assert out["request"] == {
        "method": "POST",
        "path": "/affiliate_seller/202412/open_collaborations",
        "content_type": "application/json",
        "body": {"product_id": SAMPLE_PRODUCT_ID, "commission_rate": 1500},
    }
    assert http.calls == []


def test_edit_open_collaboration_settings_dry_run(http, monkeypatch):
    _allow_writes(monkeypatch)
    out = _run(
        server.edit_open_collaboration_settings_tool(
            seller_name=ALLOWED,
            auto_add_enable=True,
            commission_rate=1500,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is True
    assert out["sent"] is False
    assert out["commission_percent"] == "15.00%"
    assert out["request"] == {
        "method": "POST",
        "path": "/affiliate_seller/202405/open_collaboration_settings",
        "content_type": "application/json",
        "body": {"auto_add_product": {"enable": True, "commission_rate": 1500}},
    }
    assert http.calls == []


def test_remove_open_collaboration_dry_run(http, monkeypatch):
    _allow_writes(monkeypatch)
    out = _run(
        server.remove_open_collaboration_tool(
            seller_name=ALLOWED,
            product_id=SAMPLE_PRODUCT_ID,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is True
    assert out["sent"] is False
    assert out["request"] == {
        "method": "DELETE",
        "path": f"/affiliate_seller/202409/open_collaborations/products/{SAMPLE_PRODUCT_ID}",
        "content_type": "application/json",
        "body": {},
    }
    assert http.calls == []


def test_create_target_collaboration_dry_run(http, monkeypatch):
    _allow_writes(monkeypatch)
    out = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="PH Micro Creators Batch 1",
            end_time=SAMPLE_END_TIME,
            products=[
                {
                    "id": SAMPLE_PRODUCT_ID,
                    "target_commission_rate": 2000,
                    "shop_ads_commission_rate": 1500,
                }
            ],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1, SAMPLE_OPEN_ID_2],
            seller_contact_info={"email": "collabs@jabilabs.com"},
            message="Hi! Would love to partner on our custom acrylic desk nameplates.",
            sample_fulfillment_content_type="NO_PREFERENCE",
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is True
    assert out["sent"] is False
    assert out["product_count"] == 1
    assert out["creator_count"] == 2
    assert out["request"] == {
        "method": "POST",
        "path": "/affiliate_seller/202508/target_collaborations",
        "content_type": "application/json",
        "body": {
            "name": "PH Micro Creators Batch 1",
            "end_time": str(SAMPLE_END_TIME),
            "products": [
                {
                    "id": SAMPLE_PRODUCT_ID,
                    "target_commission_rate": 2000,
                    "shop_ads_commission_rate": 1500,
                }
            ],
            "creator_user_open_ids": [SAMPLE_OPEN_ID_1, SAMPLE_OPEN_ID_2],
            "seller_contact_info": {"email": "collabs@jabilabs.com"},
            "free_sample_rule": {
                "has_free_sample": False,
                "is_sample_approval_exempt": False,
            },
            "collaboration_type": "STANDARD",
            "message": "Hi! Would love to partner on our custom acrylic desk nameplates.",
            "sample_fulfillment_content_type": "NO_PREFERENCE",
        },
    }
    assert http.calls == []


def test_remove_target_collaboration_dry_run(http, monkeypatch):
    _allow_writes(monkeypatch)
    out = _run(
        server.remove_target_collaboration_tool(
            seller_name=ALLOWED,
            target_collaboration_id=SAMPLE_TARGET_ID,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is True
    assert out["sent"] is False
    assert out["request"] == {
        "method": "DELETE",
        "path": f"/affiliate_seller/202409/target_collaborations/{SAMPLE_TARGET_ID}",
        "content_type": "application/json",
        "body": {},
    }
    assert http.calls == []


# ─── dry_run=False live send tests: exact signed request sent ONCE ───


def test_create_open_collaboration_live_sends_signed_once(http, monkeypatch):
    _allow_writes(monkeypatch)

    def handler(request):
        _assert_signed_write(
            request,
            "POST",
            "/affiliate_seller/202412/open_collaborations",
            {"product_id": SAMPLE_PRODUCT_ID, "commission_rate": 1500},
        )
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "open_collaboration": {
                        "id": "7365861555575916210",
                        "product_id": SAMPLE_PRODUCT_ID,
                        "effective_time": 1798350000,
                    }
                },
                "request_id": "req_open_1",
            },
        )

    http.handler = handler
    out = _run(
        server.create_open_collaboration_tool(
            seller_name=ALLOWED,
            product_id=SAMPLE_PRODUCT_ID,
            commission_rate=1500,
            dry_run=False,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is False
    assert out["sent"] is True
    assert out["request_id"] == "req_open_1"
    assert out["response"]["open_collaboration"]["product_id"] == SAMPLE_PRODUCT_ID
    assert len(http.calls) == 1


def test_edit_open_collaboration_settings_live_sends_signed_once(http, monkeypatch):
    _allow_writes(monkeypatch)

    def handler(request):
        _assert_signed_write(
            request,
            "POST",
            "/affiliate_seller/202405/open_collaboration_settings",
            {"auto_add_product": {"enable": False, "commission_rate": 1500}},
        )
        return httpx.Response(200, json={"code": 0, "data": {}, "request_id": "req_set_1"})

    http.handler = handler
    out = _run(
        server.edit_open_collaboration_settings_tool(
            seller_name=ALLOWED,
            auto_add_enable=False,
            commission_rate=1500,
            dry_run=False,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is False
    assert out["sent"] is True
    assert out["request_id"] == "req_set_1"
    assert len(http.calls) == 1


def test_remove_open_collaboration_live_sends_signed_delete_once(http, monkeypatch):
    _allow_writes(monkeypatch)
    expected_path = f"/affiliate_seller/202409/open_collaborations/products/{SAMPLE_PRODUCT_ID}"

    def handler(request):
        _assert_signed_write(request, "DELETE", expected_path, {})
        return httpx.Response(
            200,
            json={"code": 0, "data": {"terminated_effective_time": 1798416000}, "request_id": "req_rem_1"},
        )

    http.handler = handler
    out = _run(
        server.remove_open_collaboration_tool(
            seller_name=ALLOWED,
            product_id=SAMPLE_PRODUCT_ID,
            dry_run=False,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is False
    assert out["sent"] is True
    assert out["response"]["terminated_effective_time"] == 1798416000
    assert len(http.calls) == 1


def test_create_target_collaboration_live_clean_and_conflict_reporting(http, monkeypatch):
    _allow_writes(monkeypatch)
    expected_body = {
        "name": "PH Creators Wave 1",
        "end_time": str(SAMPLE_END_TIME),
        "products": [{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 2000}],
        "creator_user_open_ids": [SAMPLE_OPEN_ID_1],
        "seller_contact_info": {"email": "collabs@jabilabs.com"},
        "free_sample_rule": {
            "has_free_sample": True,
            "is_sample_approval_exempt": False,
            "use_product_sample_setting": True,
        },
        "collaboration_type": "STANDARD",
    }

    def handler_ok(request):
        _assert_signed_write(
            request,
            "POST",
            "/affiliate_seller/202508/target_collaborations",
            expected_body,
        )
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "target_collaboration": {"id": SAMPLE_TARGET_ID},
                    "target_collaboration_conflicts": [],
                    "invalid_open_id_list": [],
                    "invalid_product_id_list": [],
                    "create_time": 1798350000000,
                },
                "request_id": "req_tc_ok",
            },
        )

    http.handler = handler_ok
    out = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="PH Creators Wave 1",
            end_time=str(SAMPLE_END_TIME),
            products=[{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 2000}],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1],
            seller_contact_info={"email": "collabs@jabilabs.com"},
            free_sample_rule={
                "has_free_sample": True,
                "is_sample_approval_exempt": False,
                "use_product_sample_setting": True,
            },
            dry_run=False,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is False
    assert out["sent"] is True
    assert out["created"] is True
    assert out["has_issues"] is False
    assert out["target_collaboration_id"] == SAMPLE_TARGET_ID
    assert len(http.calls) == 1

    # Now simulate API code 0 with a conflict (per official docs, nothing was created).
    def handler_conflict(request):
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "target_collaboration": {},
                    "target_collaboration_conflicts": [
                        {"creator_user_open_id": SAMPLE_OPEN_ID_1, "product_id": SAMPLE_PRODUCT_ID}
                    ],
                },
                "request_id": "req_tc_conflict",
            },
        )

    http.handler = handler_conflict
    out2 = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="PH Creators Wave 1",
            end_time=SAMPLE_END_TIME,
            products=[{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 2000}],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1],
            seller_contact_info={"email": "collabs@jabilabs.com"},
            dry_run=False,
        )
    )
    assert out2["success"] is True
    assert out2["sent"] is True
    assert out2["created"] is False
    assert out2["has_issues"] is True
    assert len(http.calls) == 2


def test_remove_target_collaboration_live_sends_signed_delete_once(http, monkeypatch):
    _allow_writes(monkeypatch)
    expected_path = f"/affiliate_seller/202409/target_collaborations/{SAMPLE_TARGET_ID}"

    def handler(request):
        _assert_signed_write(request, "DELETE", expected_path, {})
        return httpx.Response(200, json={"code": 0, "data": {}, "request_id": "req_rem_tc"})

    http.handler = handler
    out = _run(
        server.remove_target_collaboration_tool(
            seller_name=ALLOWED,
            target_collaboration_id=SAMPLE_TARGET_ID,
            dry_run=False,
        )
    )
    assert out["success"] is True
    assert out["dry_run"] is False
    assert out["sent"] is True
    assert out["request_id"] == "req_rem_tc"
    assert len(http.calls) == 1


# ─── Input validation edge cases on write tools ───


def test_write_validation_rejects_bad_rates_ids_and_rules(http, monkeypatch):
    _allow_writes(monkeypatch)

    # Commission rate bounds and types
    for bad_rate in (50, 8001, True, 15.0):
        out = _run(
            server.create_open_collaboration_tool(
                seller_name=ALLOWED,
                product_id=SAMPLE_PRODUCT_ID,
                commission_rate=bad_rate,
            )
        )
        assert out["error"] is True
        assert "commission_rate" in out["message"]

    # Path traversal rejected
    out_trav = _run(
        server.remove_open_collaboration_tool(
            seller_name=ALLOWED,
            product_id="123/../other",
        )
    )
    assert out_trav["error"] is True

    # Name > 30 chars
    out_name = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="x" * 31,
            end_time=SAMPLE_END_TIME,
            products=[{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 1500}],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1],
            seller_contact_info={"email": "a@b.com"},
        )
    )
    assert out_name["error"] is True
    assert "30" in out_name["message"]

    # Wrong product field name ('product_id' instead of 'id')
    out_keys = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="Valid Name",
            end_time=SAMPLE_END_TIME,
            products=[{"product_id": SAMPLE_PRODUCT_ID, "commission_rate": 1500}],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1],
            seller_contact_info={"email": "a@b.com"},
        )
    )
    assert out_keys["error"] is True
    assert "target_commission_rate" in out_keys["message"]

    # Milliseconds rejected for end_time
    out_ms = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="Valid Name",
            end_time=1800000000000,
            products=[{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 1500}],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1],
            seller_contact_info={"email": "a@b.com"},
        )
    )
    assert out_ms["error"] is True
    assert "seconds" in out_ms["message"]

    # Invalid free_sample_rule combination
    out_sample = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="Valid Name",
            end_time=SAMPLE_END_TIME,
            products=[{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 1500}],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1],
            seller_contact_info={"email": "a@b.com"},
            free_sample_rule={"has_free_sample": False, "is_sample_approval_exempt": True},
        )
    )
    assert out_sample["error"] is True
    assert "is_sample_approval_exempt" in out_sample["message"]

    # Duplicate creator open IDs
    out_dup = _run(
        server.create_target_collaboration_tool(
            seller_name=ALLOWED,
            name="Valid Name",
            end_time=SAMPLE_END_TIME,
            products=[{"id": SAMPLE_PRODUCT_ID, "target_commission_rate": 1500}],
            creator_user_open_ids=[SAMPLE_OPEN_ID_1, SAMPLE_OPEN_ID_1],
            seller_contact_info={"email": "a@b.com"},
        )
    )
    assert out_dup["error"] is True
    assert "Duplicate" in out_dup["message"]

    assert http.calls == []
