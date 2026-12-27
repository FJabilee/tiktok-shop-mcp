"""Affiliate Seller Collaboration & Creator Marketplace Tools for TikTok Shop.

Wraps official TikTok Shop Open API Affiliate Seller endpoints:

Read-only (scope: seller.affiliate_collaboration.read):
- POST /affiliate_seller/202412/open_collaborations/search
- GET  /affiliate_seller/202409/open_collaboration_settings
- POST /affiliate_seller/202508/target_collaborations/search
- GET  /affiliate_seller/202508/target_collaborations/{target_collaboration_id}

Read-only (scope: seller.creator_marketplace.read):
- POST /affiliate_seller/202608/marketplace_creators/search
- GET  /affiliate_seller/202608/marketplace_creators/{creator_user_id}

Write-guarded (scope: seller.affiliate_collaboration.write; dry_run=True default):
- POST   /affiliate_seller/202412/open_collaborations
- POST   /affiliate_seller/202405/open_collaboration_settings
- DELETE /affiliate_seller/202409/open_collaborations/products/{product_id}
- POST   /affiliate_seller/202508/target_collaborations
- DELETE /affiliate_seller/202409/target_collaborations/{target_collaboration_id}
"""

import logging
import re
from typing import Any, Dict, List, Optional, Union

from .ids import require_numeric_id

logger = logging.getLogger(__name__)

# API versions (verified against live TikTok Shop Open API & Partner Center specs)
OPEN_COLLAB_SEARCH_VERSION = "202412"
OPEN_COLLAB_CREATE_VERSION = "202412"
OPEN_COLLAB_SETTINGS_GET_VERSION = "202409"
OPEN_COLLAB_SETTINGS_EDIT_VERSION = "202405"
OPEN_COLLAB_REMOVE_VERSION = "202409"

TARGET_COLLAB_VERSION = "202508"
TARGET_COLLAB_REMOVE_VERSION = "202409"

MARKETPLACE_CREATORS_VERSION = "202608"

# Full write paths (used with client._write_request)
CREATE_OPEN_COLLAB_PATH = f"/affiliate_seller/{OPEN_COLLAB_CREATE_VERSION}/open_collaborations"
EDIT_OPEN_COLLAB_SETTINGS_PATH = (
    f"/affiliate_seller/{OPEN_COLLAB_SETTINGS_EDIT_VERSION}/open_collaboration_settings"
)
CREATE_TARGET_COLLAB_PATH = f"/affiliate_seller/{TARGET_COLLAB_VERSION}/target_collaborations"


def remove_open_collab_path(product_id: str) -> str:
    return f"/affiliate_seller/{OPEN_COLLAB_REMOVE_VERSION}/open_collaborations/products/{product_id}"


def remove_target_collab_path(target_collaboration_id: str) -> str:
    return f"/affiliate_seller/{TARGET_COLLAB_REMOVE_VERSION}/target_collaborations/{target_collaboration_id}"


# Validation constants
MIN_COMMISSION_RATE = 100  # 1.00%
MAX_COMMISSION_RATE = 8000  # 80.00%
MAX_TARGET_PRODUCTS = 100
MAX_TARGET_CREATORS = 50
MAX_TARGET_NAME_LEN = 30
MAX_TARGET_MESSAGE_LEN = 1000

_OPEN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

_OPEN_SEARCH_KEYWORD_TYPES = ("PRODUCT_ID", "PRODUCT_NAME")
_OPEN_SEARCH_SORT_FIELDS = ("product_original_price",)
_SORT_ORDERS = ("ASC", "DESC")

_TARGET_PAGE_SIZES = (20, 50, 100)
_TARGET_STATUSES = ("ONGOING", "EXPIRING", "VALID", "CANCELING", "COMPLETED")
_TARGET_ACCEPT_STATUSES = ("ACCEPT", "ALL")
_TARGET_FREE_SAMPLE_SETTINGS = ("WITH_FREE_SAMPLE", "ALL")
_TARGET_KEYWORD_TYPES = (
    "PRODUCT_ID",
    "PRODUCT_NAME",
    "TARGET_COLLABORATION_ID",
    "TARGET_COLLABORATION_NAME",
)
_TARGET_COLLAB_TYPES = ("STANDARD", "TOP_CREATOR_PROGRAM", "LIVE_AUCTION")
_TARGET_CREATE_COLLAB_TYPES = ("STANDARD", "LIVE_AUCTION")
_TARGET_SAMPLE_CONTENT_TYPES = ("NO_PREFERENCE", "SHOPPABLE_LIVE")
_TARGET_PRODUCT_KEYS = {
    "id",
    "target_commission_rate",
    "shop_ads_commission_rate",
    "tiered_commission_rules",
    "sku_info",
    "starting_bid",
}
_CONTACT_INFO_KEYS = ("email", "phone_number", "whatsapp", "telegram", "line")
_FREE_SAMPLE_RULE_KEYS = {
    "has_free_sample",
    "is_sample_approval_exempt",
    "use_product_sample_setting",
}

_MARKETPLACE_PAGE_SIZES = (12, 20)
_CREATOR_DATA_GROUPS = (
    "BASIC_CREATOR_INFORMATION",
    "CONTENT_PERFORMANCE",
    "FOLLOWER_INFORMATION",
    "COLLABORATION",
    "SALES_AND_GMV",
)
_GMV_RANGES = (
    "GMV_RANGE_0_100",
    "GMV_RANGE_100_1000",
    "GMV_RANGE_1000_10000",
    "GMV_RANGE_10000_AND_ABOVE",
)
_UNITS_SOLD_RANGES = (
    "UNITS_SOLD_RANGE_0_10",
    "UNITS_SOLD_RANGE_10_100",
    "UNITS_SOLD_RANGE_100_1000",
    "UNITS_SOLD_RANGE_1000_AND_ABOVE",
)


# ─── Shared validators ───


def _require_commission_rate(value: Any, name: str = "commission_rate") -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"{name} must be an integer between {MIN_COMMISSION_RATE} (1.00%) and "
            f"{MAX_COMMISSION_RATE} (80.00%) in hundredths of a percent (e.g. 1500 for 15.00%), got {value!r}"
        )
    if value < MIN_COMMISSION_RATE or value > MAX_COMMISSION_RATE:
        raise ValueError(
            f"{name} must be between {MIN_COMMISSION_RATE} (1.00%) and "
            f"{MAX_COMMISSION_RATE} (80.00%) inclusive, got {value}"
        )
    return value


def _require_open_id(value: Any, name: str = "creator_open_id") -> str:
    text = str(value).strip() if value is not None else ""
    if not _OPEN_ID_RE.match(text):
        raise ValueError(
            f"{name} must be 1-128 alphanumeric/underscore/hyphen characters, got {value!r}"
        )
    return text


def _require_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean, got {value!r}")
    return value


def _require_unix_seconds_str(value: Any, name: str = "end_time") -> str:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a Unix timestamp in seconds (int or numeric string), got {value!r}")
    if isinstance(value, int):
        ts = value
    elif isinstance(value, str) and value.strip().isdigit():
        ts = int(value.strip())
    else:
        raise ValueError(f"{name} must be a Unix timestamp in seconds (int or numeric string), got {value!r}")
    if ts <= 0 or ts >= 10**11:
        raise ValueError(
            f"{name} must be a Unix timestamp in seconds (not milliseconds), got {value!r}"
        )
    return str(ts)


# ─── Open Collaboration: Read-only ───


async def search_open_collaborations(
    client,
    page_size: int = 20,
    page_token: Optional[str] = None,
    keyword_type: Optional[str] = None,
    keyword: Optional[str] = None,
    top_level_category_id: Optional[str] = None,
    sort_field: Optional[str] = None,
    sort_order: Optional[str] = None,
) -> Dict[str, Any]:
    """Search the shop's open collaborations (product details, commission, showcase/content counts).

    POST /affiliate_seller/202412/open_collaborations/search
    """
    if isinstance(page_size, bool) or not isinstance(page_size, int) or page_size < 1 or page_size > 100:
        raise ValueError("page_size must be an integer between 1 and 100")

    params: Dict[str, str] = {"page_size": str(page_size)}
    if page_token:
        params["page_token"] = page_token
    if sort_field is not None:
        if sort_field not in _OPEN_SEARCH_SORT_FIELDS:
            raise ValueError(
                f"sort_field must be one of {_OPEN_SEARCH_SORT_FIELDS}, got {sort_field!r}"
            )
        params["sort_field"] = sort_field
    if sort_order is not None:
        if sort_order not in _SORT_ORDERS:
            raise ValueError(f"sort_order must be one of {_SORT_ORDERS}, got {sort_order!r}")
        params["sort_order"] = sort_order

    if (keyword_type is None) != (keyword is None):
        raise ValueError("keyword_type and keyword must be supplied together")

    body: Dict[str, Any] = {}
    if keyword_type is not None and keyword is not None:
        if keyword_type not in _OPEN_SEARCH_KEYWORD_TYPES:
            raise ValueError(
                f"keyword_type must be one of {_OPEN_SEARCH_KEYWORD_TYPES}, got {keyword_type!r}"
            )
        kw = str(keyword).strip()
        if not kw:
            raise ValueError("keyword must be a non-empty string when keyword_type is provided")
        body["keyword_type"] = keyword_type
        body["keyword"] = kw
    if top_level_category_id is not None:
        body["top_level_category_id"] = require_numeric_id(
            top_level_category_id, "top_level_category_id"
        )

    response = await client._make_request(
        "POST",
        "affiliate_seller",
        "open_collaborations/search",
        params=params,
        body=body or None,
        api_version=OPEN_COLLAB_SEARCH_VERSION,
    )
    data = response.get("data") or {}
    return {
        "open_collaborations": data.get("open_collaborations") or [],
        "total_count": data.get("total_count", 0),
        "next_page_token": data.get("next_page_token") or None,
    }


async def get_open_collaboration_settings(client) -> Dict[str, Any]:
    """Get the shop's open collaboration settings (including auto_add_product).

    GET /affiliate_seller/202409/open_collaboration_settings
    """
    response = await client._make_request(
        "GET",
        "affiliate_seller",
        "open_collaboration_settings",
        api_version=OPEN_COLLAB_SETTINGS_GET_VERSION,
    )
    return response.get("data") or {}


# ─── Open Collaboration: Write-guarded ───


async def create_open_collaboration(
    client,
    product_id: str,
    commission_rate: int,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Create or update an open collaboration for one product.

    POST /affiliate_seller/202412/open_collaborations

    If an editable open collaboration already exists for `product_id`, TikTok Shop
    updates its commission rate. `commission_rate` is in hundredths of a percent
    (100..8000; e.g. 1500 = 15.00%).
    """
    pid = require_numeric_id(product_id, "product_id")
    rate = _require_commission_rate(commission_rate, "commission_rate")

    body = {
        "product_id": pid,
        "commission_rate": rate,
    }
    request = {
        "method": "POST",
        "path": CREATE_OPEN_COLLAB_PATH,
        "content_type": "application/json",
        "body": body,
    }
    commission_percent = f"{rate / 100:.2f}%"
    if dry_run:
        return {
            "dry_run": True,
            "sent": False,
            "commission_percent": commission_percent,
            "request": request,
        }

    response = await client._write_request("POST", CREATE_OPEN_COLLAB_PATH, body=body)
    return {
        "dry_run": False,
        "sent": True,
        "commission_percent": commission_percent,
        "request": request,
        "response": response.get("data") or {},
        "request_id": response.get("request_id"),
    }


async def edit_open_collaboration_settings(
    client,
    auto_add_enable: bool,
    commission_rate: int,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Edit shop-wide open collaboration auto-add settings.

    POST /affiliate_seller/202405/open_collaboration_settings

    When `auto_add_enable` is True, enrolls existing non-affiliate products and
    auto-enrolls all future products at `commission_rate` (100..8000, hundredths
    of a percent). TikTok Shop requires a valid `commission_rate` even when
    `auto_add_enable` is False.
    """
    enable = _require_bool(auto_add_enable, "auto_add_enable")
    rate = _require_commission_rate(commission_rate, "commission_rate")

    body = {
        "auto_add_product": {
            "enable": enable,
            "commission_rate": rate,
        }
    }
    request = {
        "method": "POST",
        "path": EDIT_OPEN_COLLAB_SETTINGS_PATH,
        "content_type": "application/json",
        "body": body,
    }
    commission_percent = f"{rate / 100:.2f}%"
    if dry_run:
        return {
            "dry_run": True,
            "sent": False,
            "commission_percent": commission_percent,
            "request": request,
        }

    response = await client._write_request("POST", EDIT_OPEN_COLLAB_SETTINGS_PATH, body=body)
    return {
        "dry_run": False,
        "sent": True,
        "commission_percent": commission_percent,
        "request": request,
        "response": response.get("data") or {},
        "request_id": response.get("request_id"),
    }


async def remove_open_collaboration(
    client,
    product_id: str,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Remove a product's NORMAL-status open collaboration.

    DELETE /affiliate_seller/202409/open_collaborations/products/{product_id}

    Termination takes effect at the returned `terminated_effective_time` (typically
    00:00 the next day in the shop's time zone).
    """
    pid = require_numeric_id(product_id, "product_id")
    path = remove_open_collab_path(pid)
    request = {
        "method": "DELETE",
        "path": path,
        "content_type": "application/json",
        "body": {},
    }
    if dry_run:
        return {
            "dry_run": True,
            "sent": False,
            "product_id": pid,
            "request": request,
        }

    response = await client._write_request("DELETE", path, body={})
    return {
        "dry_run": False,
        "sent": True,
        "product_id": pid,
        "request": request,
        "response": response.get("data") or {},
        "request_id": response.get("request_id"),
    }


# ─── Target Collaboration: Read-only ───


async def search_target_collaborations(
    client,
    collaboration_status: str = "VALID",
    page_size: int = 20,
    page_token: Optional[str] = None,
    creator_accept_status: Optional[str] = None,
    free_sample_setting: Optional[str] = None,
    creator_user_open_id: Optional[str] = None,
    collaboration_type: Optional[str] = None,
    keyword_type: Optional[str] = None,
    keyword: Optional[str] = None,
) -> Dict[str, Any]:
    """Search existing target collaborations for the shop.

    POST /affiliate_seller/202508/target_collaborations/search
    """
    if isinstance(page_size, bool) or page_size not in _TARGET_PAGE_SIZES:
        raise ValueError(f"page_size must be one of {_TARGET_PAGE_SIZES}, got {page_size!r}")
    if collaboration_status not in _TARGET_STATUSES:
        raise ValueError(
            f"collaboration_status must be one of {_TARGET_STATUSES}, got {collaboration_status!r}"
        )

    params: Dict[str, str] = {"page_size": str(page_size)}
    if page_token:
        params["page_token"] = page_token

    body: Dict[str, Any] = {"collaboration_status": collaboration_status}

    if creator_accept_status is not None:
        if creator_accept_status not in _TARGET_ACCEPT_STATUSES:
            raise ValueError(
                f"creator_accept_status must be one of {_TARGET_ACCEPT_STATUSES}, got {creator_accept_status!r}"
            )
        body["creator_accept_status"] = creator_accept_status

    if free_sample_setting is not None:
        if free_sample_setting not in _TARGET_FREE_SAMPLE_SETTINGS:
            raise ValueError(
                f"free_sample_setting must be one of {_TARGET_FREE_SAMPLE_SETTINGS}, got {free_sample_setting!r}"
            )
        body["free_sample_setting"] = free_sample_setting

    if creator_user_open_id is not None:
        body["creator_user_open_id"] = _require_open_id(
            creator_user_open_id, "creator_user_open_id"
        )

    if collaboration_type is not None:
        if collaboration_type not in _TARGET_COLLAB_TYPES:
            raise ValueError(
                f"collaboration_type must be one of {_TARGET_COLLAB_TYPES}, got {collaboration_type!r}"
            )
        body["collaboration_type"] = collaboration_type

    if (keyword_type is None) != (keyword is None):
        raise ValueError("keyword_type and keyword must be supplied together")
    if keyword_type is not None and keyword is not None:
        if keyword_type not in _TARGET_KEYWORD_TYPES:
            raise ValueError(
                f"keyword_type must be one of {_TARGET_KEYWORD_TYPES}, got {keyword_type!r}"
            )
        kw = str(keyword).strip()
        if not kw:
            raise ValueError("keyword must be a non-empty string when keyword_type is provided")
        body["search_param"] = {"keyword_type": keyword_type, "keyword": kw}

    response = await client._make_request(
        "POST",
        "affiliate_seller",
        "target_collaborations/search",
        params=params,
        body=body,
        api_version=TARGET_COLLAB_VERSION,
    )
    data = response.get("data") or {}
    return {
        "target_collaborations": data.get("target_collaborations") or [],
        "total_count": data.get("total_count"),
        "next_page_token": data.get("next_page_token") or None,
    }


async def get_target_collaboration_detail(
    client,
    target_collaboration_id: str,
) -> Dict[str, Any]:
    """Get details for a specific target collaboration.

    GET /affiliate_seller/202508/target_collaborations/{target_collaboration_id}
    """
    tcid = require_numeric_id(target_collaboration_id, "target_collaboration_id")
    response = await client._make_request(
        "GET",
        "affiliate_seller",
        f"target_collaborations/{tcid}",
        api_version=TARGET_COLLAB_VERSION,
    )
    return response.get("data") or {}


# ─── Target Collaboration: Write-guarded ───


def _validate_target_products(
    products: List[Dict[str, Any]],
    collaboration_type: str,
) -> List[Dict[str, Any]]:
    if not isinstance(products, list) or not products:
        raise ValueError("products must be a non-empty list of product objects")
    if len(products) > MAX_TARGET_PRODUCTS:
        raise ValueError(
            f"products supports at most {MAX_TARGET_PRODUCTS} items per request, got {len(products)}"
        )

    cleaned: List[Dict[str, Any]] = []
    seen_ids = set()
    for idx, item in enumerate(products):
        if not isinstance(item, dict):
            raise ValueError(f"products[{idx}] must be a JSON object")
        unknown = sorted(set(item.keys()) - _TARGET_PRODUCT_KEYS)
        if unknown:
            raise ValueError(
                f"products[{idx}] contains unsupported keys {unknown}; "
                f"expected keys from {sorted(_TARGET_PRODUCT_KEYS)} "
                f"(use 'id' and 'target_commission_rate')"
            )
        pid = require_numeric_id(item.get("id"), f"products[{idx}].id")
        if pid in seen_ids:
            raise ValueError(f"Duplicate product id in products: {pid}")
        seen_ids.add(pid)

        entry: Dict[str, Any] = {"id": pid}
        if "target_commission_rate" in item and item["target_commission_rate"] is not None:
            entry["target_commission_rate"] = _require_commission_rate(
                item["target_commission_rate"], f"products[{idx}].target_commission_rate"
            )
        elif collaboration_type == "STANDARD":
            raise ValueError(
                f"products[{idx}].target_commission_rate is required for STANDARD target collaborations"
            )

        if "shop_ads_commission_rate" in item and item["shop_ads_commission_rate"] is not None:
            entry["shop_ads_commission_rate"] = _require_commission_rate(
                item["shop_ads_commission_rate"], f"products[{idx}].shop_ads_commission_rate"
            )

        for extra in ("tiered_commission_rules", "sku_info", "starting_bid"):
            if extra in item and item[extra] is not None:
                entry[extra] = item[extra]

        cleaned.append(entry)
    return cleaned


def _validate_seller_contact_info(contact: Any) -> Dict[str, str]:
    if not isinstance(contact, dict) or not contact:
        raise ValueError(
            f"seller_contact_info must be a non-empty object with at least one of {_CONTACT_INFO_KEYS}"
        )
    unknown = sorted(set(contact.keys()) - set(_CONTACT_INFO_KEYS))
    if unknown:
        raise ValueError(
            f"seller_contact_info has unknown keys {unknown}; allowed: {list(_CONTACT_INFO_KEYS)}"
        )
    cleaned: Dict[str, str] = {}
    for key, val in contact.items():
        if val is None:
            continue
        text = str(val).strip()
        if text:
            cleaned[key] = text
    if not cleaned:
        raise ValueError(
            f"seller_contact_info must provide at least one non-empty value from {_CONTACT_INFO_KEYS}"
        )
    return cleaned


def _validate_free_sample_rule(rule: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if rule is None:
        return {"has_free_sample": False, "is_sample_approval_exempt": False}
    if not isinstance(rule, dict):
        raise ValueError("free_sample_rule must be a JSON object")
    unknown = sorted(set(rule.keys()) - _FREE_SAMPLE_RULE_KEYS)
    if unknown:
        raise ValueError(
            f"free_sample_rule has unknown keys {unknown}; allowed: {sorted(_FREE_SAMPLE_RULE_KEYS)}"
        )
    has_sample = _require_bool(rule.get("has_free_sample"), "free_sample_rule.has_free_sample")
    exempt = _require_bool(
        rule.get("is_sample_approval_exempt"), "free_sample_rule.is_sample_approval_exempt"
    )
    if not has_sample and exempt:
        raise ValueError(
            "free_sample_rule.is_sample_approval_exempt must be false when has_free_sample is false"
        )
    cleaned: Dict[str, Any] = {
        "has_free_sample": has_sample,
        "is_sample_approval_exempt": exempt,
    }
    if "use_product_sample_setting" in rule and rule["use_product_sample_setting"] is not None:
        cleaned["use_product_sample_setting"] = _require_bool(
            rule["use_product_sample_setting"], "free_sample_rule.use_product_sample_setting"
        )
    return cleaned


async def create_target_collaboration(
    client,
    name: str,
    end_time: Union[str, int],
    products: List[Dict[str, Any]],
    creator_user_open_ids: List[str],
    seller_contact_info: Dict[str, str],
    free_sample_rule: Optional[Dict[str, Any]] = None,
    message: Optional[str] = None,
    sample_fulfillment_content_type: Optional[str] = None,
    collaboration_type: str = "STANDARD",
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Create a private target collaboration inviting up to 50 creators to up to 100 products.

    POST /affiliate_seller/202508/target_collaborations

    Even with API code 0, non-empty `invalid_open_id_list`, `invalid_product_id_list`,
    or `target_collaboration_conflicts` means no collaboration was created.
    """
    cleaned_name = name.strip() if isinstance(name, str) else ""
    if not cleaned_name:
        raise ValueError("name must be a non-empty string (max 30 characters)")
    if len(cleaned_name) > MAX_TARGET_NAME_LEN:
        raise ValueError(
            f"name must be at most {MAX_TARGET_NAME_LEN} characters, got {len(cleaned_name)}"
        )

    if collaboration_type not in _TARGET_CREATE_COLLAB_TYPES:
        raise ValueError(
            f"collaboration_type must be one of {_TARGET_CREATE_COLLAB_TYPES}, got {collaboration_type!r}"
        )

    end_time_str = _require_unix_seconds_str(end_time, "end_time")
    cleaned_products = _validate_target_products(products, collaboration_type)

    if not isinstance(creator_user_open_ids, list) or not creator_user_open_ids:
        raise ValueError("creator_user_open_ids must be a non-empty list of creator open IDs")
    if len(creator_user_open_ids) > MAX_TARGET_CREATORS:
        raise ValueError(
            f"creator_user_open_ids supports at most {MAX_TARGET_CREATORS} creators per request, "
            f"got {len(creator_user_open_ids)}"
        )
    cleaned_creators: List[str] = []
    seen_creators = set()
    for idx, cid in enumerate(creator_user_open_ids):
        oid = _require_open_id(cid, f"creator_user_open_ids[{idx}]")
        if oid in seen_creators:
            raise ValueError(f"Duplicate creator_user_open_id: {oid}")
        seen_creators.add(oid)
        cleaned_creators.append(oid)

    cleaned_contact = _validate_seller_contact_info(seller_contact_info)
    cleaned_sample_rule = _validate_free_sample_rule(free_sample_rule)

    body: Dict[str, Any] = {
        "name": cleaned_name,
        "end_time": end_time_str,
        "products": cleaned_products,
        "creator_user_open_ids": cleaned_creators,
        "seller_contact_info": cleaned_contact,
        "free_sample_rule": cleaned_sample_rule,
        "collaboration_type": collaboration_type,
    }

    if message is not None:
        if not isinstance(message, str):
            raise ValueError("message must be a string")
        cleaned_msg = message.strip()
        if len(cleaned_msg) > MAX_TARGET_MESSAGE_LEN:
            raise ValueError(
                f"message must be at most {MAX_TARGET_MESSAGE_LEN} characters, got {len(cleaned_msg)}"
            )
        if cleaned_msg:
            body["message"] = cleaned_msg

    if sample_fulfillment_content_type is not None:
        if sample_fulfillment_content_type not in _TARGET_SAMPLE_CONTENT_TYPES:
            raise ValueError(
                f"sample_fulfillment_content_type must be one of {_TARGET_SAMPLE_CONTENT_TYPES}, "
                f"got {sample_fulfillment_content_type!r}"
            )
        body["sample_fulfillment_content_type"] = sample_fulfillment_content_type

    request = {
        "method": "POST",
        "path": CREATE_TARGET_COLLAB_PATH,
        "content_type": "application/json",
        "body": body,
    }
    if dry_run:
        return {
            "dry_run": True,
            "sent": False,
            "product_count": len(cleaned_products),
            "creator_count": len(cleaned_creators),
            "request": request,
        }

    response = await client._write_request("POST", CREATE_TARGET_COLLAB_PATH, body=body)
    data = response.get("data") or {}
    invalid_creators = data.get("invalid_open_id_list") or []
    invalid_products = data.get("invalid_product_id_list") or []
    conflicts = data.get("target_collaboration_conflicts") or []
    has_issues = bool(invalid_creators or invalid_products or conflicts)
    collab_id = (data.get("target_collaboration") or {}).get("id")
    return {
        "dry_run": False,
        "sent": True,
        "created": bool(collab_id and not has_issues),
        "has_issues": has_issues,
        "target_collaboration_id": collab_id,
        "request": request,
        "response": data,
        "request_id": response.get("request_id"),
    }


async def remove_target_collaboration(
    client,
    target_collaboration_id: str,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Remove/cancel a target collaboration from the shop.

    DELETE /affiliate_seller/202409/target_collaborations/{target_collaboration_id}
    """
    tcid = require_numeric_id(target_collaboration_id, "target_collaboration_id")
    path = remove_target_collab_path(tcid)
    request = {
        "method": "DELETE",
        "path": path,
        "content_type": "application/json",
        "body": {},
    }
    if dry_run:
        return {
            "dry_run": True,
            "sent": False,
            "target_collaboration_id": tcid,
            "request": request,
        }

    response = await client._write_request("DELETE", path, body={})
    return {
        "dry_run": False,
        "sent": True,
        "target_collaboration_id": tcid,
        "request": request,
        "response": response.get("data") or {},
        "request_id": response.get("request_id"),
    }


# ─── Creator Marketplace: Read-only ───


async def search_creator_marketplace(
    client,
    page_size: int = 12,
    page_token: Optional[str] = None,
    keyword: Optional[str] = None,
    search_key: Optional[str] = None,
    gmv_ranges: Optional[List[str]] = None,
    units_sold_ranges: Optional[List[str]] = None,
    follower_demographics: Optional[Dict[str, Any]] = None,
    category: Optional[List[Dict[str, Any]]] = None,
    content_performance: Optional[Dict[str, Any]] = None,
    affiliate_data: Optional[Dict[str, Any]] = None,
    advanced_filters: Optional[Dict[str, Any]] = None,
    data_groups: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Search creators in the TikTok Shop Creator Marketplace (trailing 30-day metrics).

    POST /affiliate_seller/202608/marketplace_creators/search
    """
    if isinstance(page_size, bool) or page_size not in _MARKETPLACE_PAGE_SIZES:
        raise ValueError(
            f"page_size must be one of {_MARKETPLACE_PAGE_SIZES}, got {page_size!r}"
        )

    params: Dict[str, str] = {"page_size": str(page_size)}
    if page_token:
        params["page_token"] = page_token

    body: Dict[str, Any] = {}
    if keyword is not None:
        kw = str(keyword).strip()
        if kw:
            body["keyword"] = kw
    if search_key:
        body["search_key"] = search_key

    if gmv_ranges is not None:
        if not isinstance(gmv_ranges, list):
            raise ValueError("gmv_ranges must be a list of GMV range strings")
        bad = [r for r in gmv_ranges if r not in _GMV_RANGES]
        if bad:
            raise ValueError(f"Invalid gmv_ranges {bad}; allowed: {list(_GMV_RANGES)}")
        if gmv_ranges:
            body["gmv_ranges"] = gmv_ranges

    if units_sold_ranges is not None:
        if not isinstance(units_sold_ranges, list):
            raise ValueError("units_sold_ranges must be a list of units-sold range strings")
        bad = [r for r in units_sold_ranges if r not in _UNITS_SOLD_RANGES]
        if bad:
            raise ValueError(
                f"Invalid units_sold_ranges {bad}; allowed: {list(_UNITS_SOLD_RANGES)}"
            )
        if units_sold_ranges:
            body["units_sold_ranges"] = units_sold_ranges

    if follower_demographics is not None:
        if not isinstance(follower_demographics, dict):
            raise ValueError("follower_demographics must be a JSON object")
        body["follower_demographics"] = follower_demographics

    if category is not None:
        if not isinstance(category, list):
            raise ValueError("category must be a list of category filter objects")
        if category:
            body["category"] = category

    if content_performance is not None:
        if not isinstance(content_performance, dict):
            raise ValueError("content_performance must be a JSON object")
        body["content_performance"] = content_performance

    if affiliate_data is not None:
        if not isinstance(affiliate_data, dict):
            raise ValueError("affiliate_data must be a JSON object")
        body["affiliate_data"] = affiliate_data

    if advanced_filters is not None:
        if not isinstance(advanced_filters, dict):
            raise ValueError("advanced_filters must be a JSON object")
        body["advanced_filters"] = advanced_filters

    if data_groups is not None:
        if not isinstance(data_groups, list):
            raise ValueError("data_groups must be a list of creator data group strings")
        bad = [g for g in data_groups if g not in _CREATOR_DATA_GROUPS]
        if bad:
            raise ValueError(
                f"Invalid data_groups {bad}; allowed: {list(_CREATOR_DATA_GROUPS)}"
            )
        if data_groups:
            body["data_groups"] = data_groups

    response = await client._make_request(
        "POST",
        "affiliate_seller",
        "marketplace_creators/search",
        params=params,
        body=body or None,
        api_version=MARKETPLACE_CREATORS_VERSION,
    )
    data = response.get("data") or {}
    return {
        "creators": data.get("creators") or [],
        "next_page_token": data.get("next_page_token") or None,
        "search_key": data.get("search_key") or None,
    }


async def get_marketplace_creator_performance(
    client,
    creator_open_id: str,
    data_groups: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Get marketplace profile and performance metrics for a creator by Open ID.

    GET /affiliate_seller/202608/marketplace_creators/{creator_user_id}
    """
    oid = _require_open_id(creator_open_id, "creator_open_id")

    params: Optional[Dict[str, str]] = None
    if data_groups is not None:
        if not isinstance(data_groups, list):
            raise ValueError("data_groups must be a list of creator data group strings")
        bad = [g for g in data_groups if g not in _CREATOR_DATA_GROUPS]
        if bad:
            raise ValueError(
                f"Invalid data_groups {bad}; allowed: {list(_CREATOR_DATA_GROUPS)}"
            )
        if data_groups:
            params = {"data_groups": ",".join(data_groups)}

    response = await client._make_request(
        "GET",
        "affiliate_seller",
        f"marketplace_creators/{oid}",
        params=params,
        api_version=MARKETPLACE_CREATORS_VERSION,
    )
    return response.get("data") or {}
