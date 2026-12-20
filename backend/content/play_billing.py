"""Google Play abonelik doğrulama — istemci isPremium bayrağına güvenilmez."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from typing import Any

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

ALLOWED_SUBSCRIPTION_IDS = frozenset(
    {
        "kpss_premium_monthly",
        "kpss_premium_yearly",
    }
)

_PUBLISHER_SCOPE = "https://www.googleapis.com/auth/androidpublisher"
_SUB_V2 = (
    "https://androidpublisher.googleapis.com/androidpublisher/v3/"
    "applications/{package}/purchases/subscriptionsv2/tokens/{token}"
)
_SUB_V1 = (
    "https://androidpublisher.googleapis.com/androidpublisher/v3/"
    "applications/{package}/purchases/subscriptions/{product}/tokens/{token}"
)

_ACTIVE_STATES = frozenset(
    {
        "SUBSCRIPTION_STATE_ACTIVE",
        "SUBSCRIPTION_STATE_IN_GRACE_PERIOD",
        "SUBSCRIPTION_STATE_CANCELED",
    }
)


class PlayBillingError(Exception):
    def __init__(self, message: str, *, status: int = 400, code: str = ""):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code or "play_billing"


@dataclass(frozen=True)
class PlaySubscription:
    product_id: str
    expires_at: datetime | None
    state: str = ""


def android_package_name() -> str:
    return (
        getattr(settings, "ANDROID_PACKAGE_NAME", "") or "com.hedefkamu.hedef_kamu"
    ).strip()


def allow_unverified_sync() -> bool:
    return bool(getattr(settings, "PLAY_BILLING_ALLOW_UNVERIFIED", False))


def play_service_account_path() -> Path:
    raw = (getattr(settings, "PLAY_SERVICE_ACCOUNT_FILE", "") or "").strip()
    if raw:
        return Path(raw)
    fallback = (getattr(settings, "FIREBASE_CREDENTIALS", "") or "").strip()
    return Path(fallback) if fallback else Path()


def play_publisher_configured() -> bool:
    path = play_service_account_path()
    return path.is_file()


def _load_service_account() -> dict[str, Any]:
    path = play_service_account_path()
    if not path.is_file():
        raise PlayBillingError(
            "Play Developer API servis hesabı yok.",
            status=503,
            code="play_not_configured",
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PlayBillingError(
            "Play servis hesabı okunamadı.",
            status=503,
            code="play_not_configured",
        ) from exc
    if not isinstance(data, dict) or not data.get("private_key"):
        raise PlayBillingError(
            "Play servis hesabı geçersiz.",
            status=503,
            code="play_not_configured",
        )
    return data


def _access_token() -> str:
    info = _load_service_account()
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
    except ImportError as exc:
        raise PlayBillingError(
            "Play doğrulama için google-auth gerekli "
            "(`pip install google-auth` veya firebase-admin).",
            status=503,
            code="play_not_configured",
        ) from exc
    creds = service_account.Credentials.from_service_account_info(
        info,
        scopes=[_PUBLISHER_SCOPE],
    )
    creds.refresh(Request())
    token = (creds.token or "").strip()
    if not token:
        raise PlayBillingError(
            "Play API erişim jetonu alınamadı.",
            status=503,
            code="play_auth_failed",
        )
    return token


def _http_get_json(url: str, bearer: str) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {bearer}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:  # noqa: BLE001
            body = ""
        if exc.code in {400, 404}:
            raise PlayBillingError(
                "Play aboneliği bulunamadı veya jeton geçersiz.",
                status=403,
                code="play_token_invalid",
            ) from exc
        logger.warning("Play API HTTP %s: %s", exc.code, body)
        raise PlayBillingError(
            "Play Developer API yanıt vermedi.",
            status=502,
            code="play_api_error",
        ) from exc
    except urllib.error.URLError as exc:
        raise PlayBillingError(
            "Play Developer API'ye ulaşılamadı.",
            status=502,
            code="play_api_error",
        ) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PlayBillingError(
            "Play API yanıtı okunamadı.",
            status=502,
            code="play_api_error",
        ) from exc
    if not isinstance(data, dict):
        raise PlayBillingError(
            "Play API yanıtı beklenmeyen.",
            status=502,
            code="play_api_error",
        )
    return data


def _parse_expiry(raw: Any) -> datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)) or (isinstance(raw, str) and raw.isdigit()):
        millis = int(raw)
        if millis > 10_000_000_000:
            millis = millis // 1000
        return datetime.fromtimestamp(millis, tz=dt_timezone.utc)
    parsed = parse_datetime(str(raw).strip())
    if parsed is None:
        return None
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, dt_timezone.utc)
    return parsed


def _from_subscriptionsv2(data: dict[str, Any]) -> PlaySubscription:
    state = str(data.get("subscriptionState") or "").strip()
    items = data.get("lineItems") or []
    product_id = ""
    expires_at = None
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("productId") or "").strip()
            if pid in ALLOWED_SUBSCRIPTION_IDS:
                product_id = pid
                expires_at = _parse_expiry(item.get("expiryTime"))
                break
            if pid and not product_id:
                product_id = pid
                expires_at = _parse_expiry(item.get("expiryTime"))
    if state and state not in _ACTIVE_STATES:
        raise PlayBillingError(
            "Play abonliği aktif değil.",
            status=403,
            code="play_not_entitled",
        )
    if product_id not in ALLOWED_SUBSCRIPTION_IDS:
        raise PlayBillingError(
            "Bu Play ürünü Premium değil.",
            status=403,
            code="play_product_unknown",
        )
    if expires_at is not None and expires_at <= timezone.now():
        raise PlayBillingError(
            "Play abonliği süresi dolmuş.",
            status=403,
            code="play_expired",
        )
    return PlaySubscription(
        product_id=product_id, expires_at=expires_at, state=state
    )


def _from_subscriptions_v1(data: dict[str, Any], product_id: str) -> PlaySubscription:
    expiry = _parse_expiry(data.get("expiryTimeMillis"))
    payment = int(data.get("paymentState") or 0)
    # 0=pending 1=received 2=free trial 3=deferred
    if payment not in {1, 2} and expiry is not None and expiry <= timezone.now():
        raise PlayBillingError(
            "Play abonliği aktif değil.",
            status=403,
            code="play_not_entitled",
        )
    if expiry is not None and expiry <= timezone.now():
        raise PlayBillingError(
            "Play abonliği süresi dolmuş.",
            status=403,
            code="play_expired",
        )
    if product_id not in ALLOWED_SUBSCRIPTION_IDS:
        raise PlayBillingError(
            "Bu Play ürünü Premium değil.",
            status=403,
            code="play_product_unknown",
        )
    return PlaySubscription(product_id=product_id, expires_at=expiry, state="v1")


def verify_play_subscription(
    purchase_token: str,
    product_id: str = "",
    *,
    fetcher=None,
) -> PlaySubscription:
    token = (purchase_token or "").strip()
    if not token:
        raise PlayBillingError(
            "purchaseToken gerekli.",
            status=400,
            code="purchase_token_required",
        )
    pid = (product_id or "").strip()
    package = urllib.parse.quote(android_package_name(), safe="")
    quoted_token = urllib.parse.quote(token, safe="")
    get_json = fetcher or (
        lambda url: _http_get_json(url, _access_token())
    )

    v2_url = _SUB_V2.format(package=package, token=quoted_token)
    try:
        data = get_json(v2_url)
        return _from_subscriptionsv2(data)
    except PlayBillingError as exc:
        if exc.code != "play_token_invalid" or pid not in ALLOWED_SUBSCRIPTION_IDS:
            raise
    v1_url = _SUB_V1.format(
        package=package,
        product=urllib.parse.quote(pid, safe=""),
        token=quoted_token,
    )
    data = get_json(v1_url)
    return _from_subscriptions_v1(data, pid)


def _parse_client_bool(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return int(raw) == 1
    if isinstance(raw, str):
        return raw.strip().lower() in {"1", "true", "yes"}
    return False


def _parse_client_expiry(raw: Any) -> datetime | None:
    if not raw:
        return None
    parsed = parse_datetime(str(raw).strip())
    if parsed is None:
        raise PlayBillingError("expiresAt geçersiz ISO8601.", status=400, code="bad_expiry")
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, dt_timezone.utc)
    return parsed


def _has_panel_grant(user) -> bool:
    return bool((getattr(user, "premium_grant_note", "") or "").strip())


def apply_play_premium_sync(
    user,
    *,
    wants_premium: bool,
    product_id: str = "",
    purchase_token: str = "",
    client_expires_at: Any = None,
    verify=None,
) -> None:
    """Play senkronu — panel grant (premium_grant_note) silinmez."""
    token = (purchase_token or "").strip()
    pid = (product_id or "").strip()
    verify_fn = verify or verify_play_subscription

    if not wants_premium:
        if _has_panel_grant(user):
            return
        user.is_premium = False
        user.premium_expires_at = None
        user.premium_product_id = ""
        user.save(
            update_fields=[
                "is_premium",
                "premium_expires_at",
                "premium_product_id",
                "updated_at",
            ]
        )
        return

    if token:
        sub = verify_fn(token, pid)
        user.is_premium = True
        user.premium_product_id = sub.product_id
        user.premium_expires_at = sub.expires_at
        user.save(
            update_fields=[
                "is_premium",
                "premium_expires_at",
                "premium_product_id",
                "updated_at",
            ]
        )
        return

    if _has_panel_grant(user) and user.premium_active:
        return

    if allow_unverified_sync():
        expiry = _parse_client_expiry(client_expires_at)
        if pid and pid not in ALLOWED_SUBSCRIPTION_IDS:
            raise PlayBillingError(
                "Bu Play ürünü Premium değil.",
                status=400,
                code="play_product_unknown",
            )
        user.is_premium = True
        user.premium_product_id = pid
        user.premium_expires_at = expiry
        user.save(
            update_fields=[
                "is_premium",
                "premium_expires_at",
                "premium_product_id",
                "updated_at",
            ]
        )
        return

    if not play_publisher_configured():
        raise PlayBillingError(
            "Sunucu Play doğrulaması yapılandırılmamış.",
            status=503,
            code="play_not_configured",
        )
    raise PlayBillingError(
        "purchaseToken gerekli.",
        status=400,
        code="purchase_token_required",
    )


def parse_sync_payload(data: dict[str, Any]) -> tuple[bool, str, str, Any]:
    raw_premium = data.get("isPremium")
    if raw_premium is None:
        raw_premium = data.get("is_premium")
    wants = _parse_client_bool(raw_premium)
    product_id = str(
        data.get("productId") or data.get("product_id") or ""
    ).strip()[:64]
    token = str(
        data.get("purchaseToken") or data.get("purchase_token") or ""
    ).strip()
    expires_raw = data.get("expiresAt")
    if expires_raw is None:
        expires_raw = data.get("expires_at")
    return wants, product_id, token, expires_raw
