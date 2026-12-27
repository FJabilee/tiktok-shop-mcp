"""Customer Service Tools for TikTok Shop (v202309 chat & v202407 performance).

Wraps:
- GET  /customer_service/202407/performance                         (read-only)
- GET  /customer_service/202309/conversations                       (read-only)
- GET  /customer_service/202309/conversations/{conversation_id}/messages (read-only)
- POST /customer_service/202309/conversations/{conversation_id}/messages (gated write)
"""

import json
import logging
import re
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_CONVERSATION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_VALID_SORT_FIELDS = ("create_time", "index")
_VALID_SORT_ORDERS = ("DESC", "ASC")


def _require_conversation_id(value: Any) -> str:
    text = str(value).strip() if value is not None else ""
    if not _CONVERSATION_ID_RE.match(text):
        raise ValueError(
            f"conversation_id must be 1-128 alphanumeric/underscore/hyphen characters, got {value!r}"
        )
    return text


async def get_customer_service_performance(
    client,
    support_date_ge: str,
    support_date_lt: str,
    **kwargs,
) -> Dict[str, Any]:
    """Get shop customer service performance over a custom date range.

    GET /customer_service/202407/performance

    Args:
        support_date_ge: Start date (YYYY-MM-DD, inclusive).
        support_date_lt: End date (YYYY-MM-DD, exclusive).
    """
    params = {
        "support_date_ge": support_date_ge,
        "support_date_lt": support_date_lt,
    }
    response = await client._make_request(
        "GET",
        "customer_service",
        "performance",
        params=params,
        api_version="202407",
    )
    return response.get("data", {})


async def get_conversations(
    client,
    page_size: int = 20,
    page_token: Optional[str] = None,
    locale: str = "en",
) -> Dict[str, Any]:
    """List customer service conversations for the shop (requires Customer Service scope).

    GET /customer_service/202309/conversations
    """
    if not isinstance(page_size, int) or page_size < 1 or page_size > 20:
        raise ValueError("page_size must be an integer between 1 and 20")
    params: Dict[str, str] = {
        "page_size": str(page_size),
    }
    if locale and locale.strip():
        params["locale"] = locale.strip()
    if page_token:
        params["page_token"] = page_token

    response = await client._make_request(
        "GET",
        "customer_service",
        "conversations",
        params=params,
        api_version="202309",
    )
    return response.get("data", {})


async def get_conversation_messages(
    client,
    conversation_id: str,
    page_size: int = 10,
    page_token: Optional[str] = None,
    sort_field: str = "create_time",
    sort_order: str = "DESC",
    need_plaintext: bool = True,
) -> Dict[str, Any]:
    """Read messages inside a customer service conversation (does not mark as read).

    GET /customer_service/202309/conversations/{conversation_id}/messages
    """
    cid = _require_conversation_id(conversation_id)
    if not isinstance(page_size, int) or page_size < 1 or page_size > 10:
        raise ValueError("page_size must be an integer between 1 and 10")
    if sort_field not in _VALID_SORT_FIELDS:
        raise ValueError(f"sort_field must be one of {_VALID_SORT_FIELDS}, got {sort_field!r}")
    if sort_order not in _VALID_SORT_ORDERS:
        raise ValueError(f"sort_order must be one of {_VALID_SORT_ORDERS}, got {sort_order!r}")

    params: Dict[str, str] = {
        "page_size": str(page_size),
        "sort_field": sort_field,
        "sort_order": sort_order,
        "need_plaintext": "true" if need_plaintext else "false",
    }
    if page_token:
        params["page_token"] = page_token

    response = await client._make_request(
        "GET",
        "customer_service",
        f"conversations/{cid}/messages",
        params=params,
        api_version="202309",
    )
    return response.get("data", {})


async def send_conversation_message(
    client,
    conversation_id: str,
    text: str,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Send a TEXT reply in an active customer service conversation.

    POST /customer_service/202309/conversations/{conversation_id}/messages

    Gated write: caller must authorize the shop via require_write_shop().
    Defaults to dry_run=True so the payload can be previewed before sending.
    """
    cid = _require_conversation_id(conversation_id)
    cleaned = text.strip() if isinstance(text, str) else ""
    if not cleaned:
        raise ValueError("text must be a non-empty string")
    if len(cleaned) > 2000:
        raise ValueError("text must be at most 2000 characters")

    path = f"/customer_service/202309/conversations/{cid}/messages"
    body = {
        "type": "TEXT",
        "content": json.dumps({"content": cleaned}, ensure_ascii=False),
    }

    if dry_run:
        return {
            "dry_run": True,
            "sent": False,
            "conversation_id": cid,
            "request": {
                "method": "POST",
                "path": path,
                "content_type": "application/json",
                "body": body,
            },
        }

    response = await client._write_request("POST", path, body=body)
    return {
        "dry_run": False,
        "sent": True,
        "conversation_id": cid,
        "response": response.get("data", {}),
    }
