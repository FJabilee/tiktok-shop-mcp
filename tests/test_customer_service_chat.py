"""Unit tests for TikTok Shop Customer Service chat tools (v202309)."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tiktok_shop_mcp.tools.get_customer_service import (
    get_conversation_messages,
    get_conversations,
    send_conversation_message,
)


@pytest.mark.asyncio
async def test_get_conversations_calls_v202309_endpoint():
    client = SimpleNamespace(_make_request=AsyncMock(return_value={"code": 0, "data": {"conversations": []}}))

    data = await get_conversations(client, page_size=15, page_token="tok_1", locale="en")

    assert data == {"conversations": []}
    client._make_request.assert_awaited_once_with(
        "GET",
        "customer_service",
        "conversations",
        params={"page_size": "15", "locale": "en", "page_token": "tok_1"},
        api_version="202309",
    )


@pytest.mark.asyncio
async def test_get_conversation_messages_validates_id_and_uses_path_param():
    client = SimpleNamespace(_make_request=AsyncMock(return_value={"code": 0, "data": {"messages": []}}))

    data = await get_conversation_messages(client, "conv_12345", page_size=10, sort_order="ASC")
    assert data == {"messages": []}
    client._make_request.assert_awaited_once_with(
        "GET",
        "customer_service",
        "conversations/conv_12345/messages",
        params={
            "page_size": "10",
            "sort_field": "create_time",
            "sort_order": "ASC",
            "need_plaintext": "true",
        },
        api_version="202309",
    )

    with pytest.raises(ValueError, match="conversation_id"):
        await get_conversation_messages(client, "123/../orders")


@pytest.mark.asyncio
async def test_send_conversation_message_dry_run_and_live_json_body():
    client = SimpleNamespace(_write_request=AsyncMock(return_value={"code": 0, "data": {"message_id": "m_1"}}))

    preview = await send_conversation_message(client, "conv_99", "Got your name: SOFIA!", dry_run=True)
    assert preview["dry_run"] is True
    assert preview["sent"] is False
    assert preview["request"]["method"] == "POST"
    assert preview["request"]["path"] == "/customer_service/202309/conversations/conv_99/messages"
    assert preview["request"]["body"]["type"] == "TEXT"
    assert json.loads(preview["request"]["body"]["content"]) == {"content": "Got your name: SOFIA!"}
    client._write_request.assert_not_called()

    sent = await send_conversation_message(client, "conv_99", "Got your name: SOFIA!", dry_run=False)
    assert sent["dry_run"] is False
    assert sent["sent"] is True
    assert sent["response"] == {"message_id": "m_1"}
    client._write_request.assert_awaited_once_with(
        "POST",
        "/customer_service/202309/conversations/conv_99/messages",
        body={
            "type": "TEXT",
            "content": json.dumps({"content": "Got your name: SOFIA!"}, ensure_ascii=False),
        },
    )


@pytest.mark.asyncio
async def test_send_conversation_message_rejects_empty_and_traversal():
    client = SimpleNamespace(_write_request=AsyncMock())

    with pytest.raises(ValueError, match="text"):
        await send_conversation_message(client, "conv_99", "   ", dry_run=True)

    with pytest.raises(ValueError, match="conversation_id"):
        await send_conversation_message(client, "../bad", "hi", dry_run=True)

    client._write_request.assert_not_called()


@pytest.mark.asyncio
async def test_send_conversation_message_tool_enforces_write_guard(monkeypatch):
    from tiktok_shop_mcp import server

    monkeypatch.delenv("TIKTOK_SHOP_WRITE_SHOPS", raising=False)
    monkeypatch.delenv("TIKTOK_SHOP_WRITE_SHOP_IDS", raising=False)

    raw = await server.send_conversation_message_tool(
        seller_name="JabiLabs",
        conversation_id="conv_99",
        text="Test",
        dry_run=False,
    )
    payload = json.loads(raw)
    assert payload["error"] is True
    assert payload["refused"] is True
    assert payload["sent"] is False
