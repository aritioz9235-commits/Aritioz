from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings
from app.db import get_db
from app.models import InstagramConnection

router = APIRouter(prefix="/api/integrations/instagram", tags=["integrations"])
logger = logging.getLogger("aritioz.integrations.instagram")
OAUTH_STATE_COOKIE = "aritioz_instagram_oauth_state"
OAUTH_STATE_AUDIENCE = "aritioz-instagram-oauth"
OAUTH_STATE_TTL_SECONDS = 10 * 60
META_PERMISSIONS = ("instagram_basic", "pages_show_list", "pages_read_engagement", "business_management")


def _configured(settings: Settings) -> bool:
    return bool(settings.instagram_app_id and settings.instagram_app_secret and settings.instagram_redirect_uri and settings.instagram_token_encryption_key and settings.jwt_secret)


def _require_config(settings: Settings) -> None:
    if not _configured(settings):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Instagram integration is not configured")


def _cipher(settings: Settings) -> Fernet:
    _require_config(settings)
    try:
        return Fernet(settings.instagram_token_encryption_key.encode("ascii"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="Instagram token encryption is not configured correctly") from exc


def _state_for(user: AuthenticatedUser, settings: Settings) -> str:
    now = int(time.time())
    return jwt.encode({"sub": str(user.auth_user_id), "aud": OAUTH_STATE_AUDIENCE, "nonce": secrets.token_urlsafe(24), "iat": now, "exp": now + OAUTH_STATE_TTL_SECONDS}, settings.jwt_secret, algorithm="HS256")


def _verify_state(state: str, request: Request, user: AuthenticatedUser) -> None:
    settings: Settings = request.app.state.settings
    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE, "")
    if not cookie_state or not hmac.compare_digest(state, cookie_state):
        raise HTTPException(status_code=400, detail="Invalid Instagram OAuth state")
    try:
        claims = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"], audience=OAUTH_STATE_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=400, detail="Invalid or expired Instagram OAuth state") from exc
    if claims.get("sub") != str(user.auth_user_id):
        raise HTTPException(status_code=403, detail="Instagram OAuth state does not match the signed-in user")


def _callback_redirect(result: str) -> RedirectResponse:
    response = RedirectResponse(url=f"/dashboard?instagram={result}", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/api/integrations/instagram")
    return response


async def _meta_profile(code: str, settings: Settings) -> tuple[dict[str, object], str, datetime | None]:
    base_url = f"https://graph.facebook.com/{settings.instagram_api_version}"
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            exchange = await client.get(f"{base_url}/oauth/access_token", params={"client_id": settings.instagram_app_id, "client_secret": settings.instagram_app_secret, "redirect_uri": settings.instagram_redirect_uri, "code": code})
            exchange.raise_for_status()
            token_data = exchange.json()
            short_token = token_data.get("access_token")
            if not isinstance(short_token, str) or not short_token:
                raise ValueError("Meta did not return an access token")
            long_lived = await client.get(f"{base_url}/oauth/access_token", params={"grant_type": "fb_exchange_token", "client_id": settings.instagram_app_id, "client_secret": settings.instagram_app_secret, "fb_exchange_token": short_token})
            long_lived.raise_for_status()
            token_data = long_lived.json()
            access_token = token_data.get("access_token")
            if not isinstance(access_token, str) or not access_token:
                raise ValueError("Meta did not return a long-lived access token")
            pages = await client.get(f"{base_url}/me/accounts", params={"fields": "instagram_business_account{id,username,profile_picture_url}", "access_token": access_token})
            pages.raise_for_status()
            accounts = pages.json().get("data", [])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Meta OAuth profile request failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Instagram authorization could not be completed") from exc
    for page in accounts if isinstance(accounts, list) else []:
        account = page.get("instagram_business_account") if isinstance(page, dict) else None
        if isinstance(account, dict) and isinstance(account.get("id"), str) and isinstance(account.get("username"), str):
            expires_in = token_data.get("expires_in")
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in) if isinstance(expires_in, int) else None
            return account, access_token, expires_at
    raise HTTPException(status_code=422, detail="No Instagram Professional account is connected to the authorized Meta account")


def _public(connection: InstagramConnection) -> dict[str, object]:
    expired = bool(connection.token_expires_at and connection.token_expires_at <= datetime.now(timezone.utc))
    return {"connected": connection.status == "connected" and not expired, "status": "expired" if expired else connection.status, "username": connection.username, "profile_picture_url": connection.profile_picture_url, "connected_at": connection.created_at.isoformat() if connection.created_at else None, "token_expires_at": connection.token_expires_at.isoformat() if connection.token_expires_at else None}


@router.get("/connect")
async def connect(request: Request, response: Response, user: AuthenticatedUser = Depends(get_current_user)):
    settings: Settings = request.app.state.settings
    _require_config(settings)
    state = _state_for(user, settings)
    response = RedirectResponse(url="https://www.facebook.com/" + settings.instagram_api_version + "/dialog/oauth?" + urlencode({"client_id": settings.instagram_app_id, "redirect_uri": settings.instagram_redirect_uri, "state": state, "response_type": "code", "scope": ",".join(META_PERMISSIONS)}), status_code=status.HTTP_302_FOUND)
    response.set_cookie(OAUTH_STATE_COOKIE, state, max_age=OAUTH_STATE_TTL_SECONDS, httponly=True, secure=settings.auth_cookie_secure, samesite="lax", path="/api/integrations/instagram")
    return response


@router.get("/callback")
async def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if error or not code or not state:
        return _callback_redirect("cancelled")
    try:
        _verify_state(state, request, user)
        settings: Settings = request.app.state.settings
        _require_config(settings)
        profile, access_token, expires_at = await _meta_profile(code, settings)
        account_id, username = profile["id"], profile["username"]
        existing = (await db.execute(select(InstagramConnection).where(InstagramConnection.user_id == user.id))).scalar_one_or_none()
        conflict = (await db.execute(select(InstagramConnection).where(InstagramConnection.instagram_account_id == account_id, InstagramConnection.user_id != user.id))).scalar_one_or_none()
        if conflict:
            raise HTTPException(status_code=409, detail="This Instagram account is already connected to another Aritioz user")
        values = {"instagram_account_id": account_id, "username": username, "profile_picture_url": profile.get("profile_picture_url"), "encrypted_access_token": _cipher(settings).encrypt(access_token.encode()).decode(), "token_expires_at": expires_at, "granted_permissions": list(META_PERMISSIONS), "status": "connected"}
        if existing:
            for field, value in values.items(): setattr(existing, field, value)
        else:
            db.add(InstagramConnection(user_id=user.id, **values))
        await db.commit()
        return _callback_redirect("connected")
    except HTTPException as exc:
        logger.warning("Instagram OAuth callback rejected: status=%s", exc.status_code)
        return _callback_redirect("error")


@router.get("/status")
async def connection_status(request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    settings: Settings = request.app.state.settings
    if not _configured(settings):
        return JSONResponse(status_code=503, content={"connected": False, "error": "Instagram integration is not configured"})
    connection = (await db.execute(select(InstagramConnection).where(InstagramConnection.user_id == user.id))).scalar_one_or_none()
    return {"connected": False, "status": "disconnected"} if connection is None else _public(connection)


@router.post("/disconnect")
async def disconnect(request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    connection = (await db.execute(select(InstagramConnection).where(InstagramConnection.user_id == user.id))).scalar_one_or_none()
    if connection is None:
        return {"connected": False, "status": "disconnected"}
    settings: Settings = request.app.state.settings
    if _configured(settings):
        try:
            token = _cipher(settings).decrypt(connection.encrypted_access_token.encode()).decode()
            async with httpx.AsyncClient(timeout=10) as client:
                await client.delete(f"https://graph.facebook.com/{settings.instagram_api_version}/me/permissions", params={"access_token": token})
        except (httpx.HTTPError, InvalidToken, UnicodeDecodeError):
            logger.warning("Meta authorization revocation could not be confirmed: user_id=%s", user.id)
    await db.delete(connection)
    await db.commit()
    return {"connected": False, "status": "disconnected"}


@router.get("/webhook")
async def verify_webhook(request: Request, mode: str = Query(alias="hub.mode"), challenge: str = Query(alias="hub.challenge"), verify_token: str = Query(alias="hub.verify_token")):
    settings: Settings = request.app.state.settings
    if not settings.instagram_webhook_verify_token or not hmac.compare_digest(verify_token, settings.instagram_webhook_verify_token) or mode != "subscribe":
        raise HTTPException(status_code=403, detail="Webhook verification failed")
    return Response(content=challenge, media_type="text/plain")


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def receive_webhook(request: Request):
    settings: Settings = request.app.state.settings
    signature = request.headers.get("x-hub-signature-256", "")
    body = await request.body()
    expected = "sha256=" + hmac.new(settings.instagram_app_secret.encode(), body, hashlib.sha256).hexdigest()
    if not settings.instagram_app_secret or not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=403, detail="Webhook signature verification failed")
    # Webhook events are verified before acknowledgement. Account-specific jobs
    # are intentionally not scheduled here until a worker is configured.
    return {"received": True}
