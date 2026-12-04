"""Authenticated GitHub App integration; no GitHub credential reaches a browser."""
from __future__ import annotations

import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings
from app.db import get_db
from app.models import GitHubConnection

router = APIRouter(prefix="/api/plugins/github", tags=["integrations"])
logger = logging.getLogger("aritioz.integrations.github")
STATE_COOKIE = "aritioz_github_oauth_state"
STATE_AUDIENCE = "aritioz-github-oauth"
STATE_TTL_SECONDS = 10 * 60
API = "https://api.github.com"


def _missing_settings(s: Settings) -> list[str]:
    values = {
        "GITHUB_APP_ID": s.github_app_id,
        "GITHUB_APP_SLUG": s.github_app_slug,
        "GITHUB_CLIENT_ID": s.github_client_id,
        "GITHUB_CLIENT_SECRET": s.github_client_secret,
        "GITHUB_PRIVATE_KEY_PATH": s.github_private_key_path,
        "GITHUB_REDIRECT_URI": s.github_redirect_uri,
        "GITHUB_TOKEN_ENCRYPTION_KEY": s.github_token_encryption_key,
        "JWT_SECRET": s.jwt_secret,
    }
    return [name for name, value in values.items() if not value]


def _configured(s: Settings) -> bool:
    return not _missing_settings(s)


def _require_config(s: Settings) -> None:
    missing = _missing_settings(s)
    if missing:
        raise HTTPException(503, "GitHub integration is not configured. Missing: " + ", ".join(missing))


def _cipher(s: Settings) -> Fernet:
    _require_config(s)
    try:
        return Fernet(s.github_token_encryption_key.encode("ascii"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "GitHub token encryption is not configured correctly") from exc


def _state(user: AuthenticatedUser, s: Settings) -> str:
    now = int(time.time())
    return jwt.encode({"sub": str(user.auth_user_id), "aud": STATE_AUDIENCE, "nonce": secrets.token_urlsafe(24), "iat": now, "exp": now + STATE_TTL_SECONDS}, s.jwt_secret, algorithm="HS256")


def _verify_state(value: str, request: Request, user: AuthenticatedUser) -> None:
    cookie = request.cookies.get(STATE_COOKIE, "")
    if not cookie or not hmac.compare_digest(value, cookie):
        raise HTTPException(400, "Invalid GitHub OAuth state")
    try:
        claims = jwt.decode(value, request.app.state.settings.jwt_secret, algorithms=["HS256"], audience=STATE_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise HTTPException(400, "Invalid or expired GitHub OAuth state") from exc
    if claims.get("sub") != str(user.auth_user_id):
        raise HTTPException(403, "GitHub OAuth state does not match the signed-in user")


def _redirect(result: str) -> RedirectResponse:
    response = RedirectResponse(f"/dashboard?github={result}", status_code=303)
    response.delete_cookie(STATE_COOKIE, path="/api/plugins/github")
    return response


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str): return None
    try: return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError: return None


async def _oauth_profile(code: str, s: Settings) -> tuple[dict, dict]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            token_response = await client.post("https://github.com/login/oauth/access_token", data={"client_id": s.github_client_id, "client_secret": s.github_client_secret, "code": code, "redirect_uri": s.github_redirect_uri}, headers=headers)
            token_response.raise_for_status(); tokens = token_response.json()
            token = tokens.get("access_token")
            if not isinstance(token, str) or not token: raise ValueError("missing access token")
            profile_response = await client.get(f"{API}/user", headers={**headers, "Authorization": f"Bearer {token}"})
            profile_response.raise_for_status(); profile = profile_response.json()
            if not isinstance(profile.get("id"), int) or not isinstance(profile.get("login"), str): raise ValueError("missing profile")
            installs = await client.get(f"{API}/user/installations", headers={**headers, "Authorization": f"Bearer {token}"})
            installation_id = None
            if installs.is_success:
                entries = installs.json().get("installations", [])
                if isinstance(entries, list) and entries and isinstance(entries[0], dict): installation_id = str(entries[0].get("id"))
            tokens["installation_id"] = installation_id
            return profile, tokens
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.warning("GitHub OAuth exchange failed: error_type=%s", type(exc).__name__)
        raise HTTPException(502, "GitHub authorization could not be completed") from exc


def _public(c: GitHubConnection) -> dict[str, object]:
    expired = bool(c.token_expires_at and c.token_expires_at <= datetime.now(timezone.utc))
    return {"connected": c.status == "connected" and not expired, "status": "expired" if expired else c.status, "username": c.username, "avatar_url": c.avatar_url, "installation_id": c.installation_id, "connected_at": c.created_at.isoformat() if c.created_at else None, "token_expires_at": c.token_expires_at.isoformat() if c.token_expires_at else None, "installation_required": not bool(c.installation_id)}


async def _connection(user: AuthenticatedUser, db: AsyncSession) -> GitHubConnection:
    value = (await db.execute(select(GitHubConnection).where(GitHubConnection.user_id == user.id))).scalar_one_or_none()
    if not value or value.status != "connected": raise HTTPException(409, "Connect GitHub before using this feature")
    return value


async def _refresh_if_needed(c: GitHubConnection, s: Settings, db: AsyncSession) -> str:
    cipher = _cipher(s)
    try: token = cipher.decrypt(c.encrypted_access_token.encode()).decode()
    except (InvalidToken, UnicodeDecodeError) as exc: raise HTTPException(409, "GitHub connection must be re-authorized") from exc
    if not c.token_expires_at or c.token_expires_at > datetime.now(timezone.utc) + timedelta(seconds=60): return token
    if not c.encrypted_refresh_token: c.status = "expired"; await db.commit(); raise HTTPException(409, "GitHub authorization expired; reconnect GitHub")
    try:
        refresh = cipher.decrypt(c.encrypted_refresh_token.encode()).decode()
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post("https://github.com/login/oauth/access_token", data={"client_id": s.github_client_id, "client_secret": s.github_client_secret, "grant_type": "refresh_token", "refresh_token": refresh}, headers={"Accept": "application/json"})
            response.raise_for_status(); payload = response.json()
        token = payload["access_token"]; c.encrypted_access_token = cipher.encrypt(token.encode()).decode(); c.encrypted_refresh_token = cipher.encrypt(payload["refresh_token"].encode()).decode() if payload.get("refresh_token") else None
        c.token_expires_at = _parse_time(payload.get("expires_at")); c.refresh_token_expires_at = _parse_time(payload.get("refresh_token_expires_at")); await db.commit(); return token
    except (httpx.HTTPError, KeyError, InvalidToken, UnicodeDecodeError):
        c.status = "expired"; await db.commit(); raise HTTPException(409, "GitHub authorization expired; reconnect GitHub")


async def _installation_token(c: GitHubConnection, s: Settings, db: AsyncSession) -> str:
    """Mint a short-lived App installation token when the user installed it."""
    if not c.installation_id:
        return await _refresh_if_needed(c, s, db)
    try:
        private_key = Path(s.github_private_key_path).read_text(encoding="utf-8")
        now = int(time.time())
        app_jwt = jwt.encode({"iat": now - 60, "exp": now + 540, "iss": s.github_app_id}, private_key, algorithm="RS256")
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(f"{API}/app/installations/{c.installation_id}/access_tokens", headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {app_jwt}", "X-GitHub-Api-Version": "2022-11-28"})
            response.raise_for_status()
        token = response.json().get("token")
        if not isinstance(token, str) or not token: raise ValueError("missing installation token")
        return token
    except (OSError, ValueError, jwt.PyJWTError, httpx.HTTPError) as exc:
        logger.warning("GitHub installation token failed: error_type=%s", type(exc).__name__)
        raise HTTPException(502, "GitHub App installation could not be authorized") from exc


async def _github(c: GitHubConnection, s: Settings, db: AsyncSession, path: str, params: dict[str, str] | None = None):
    token = await _installation_token(c, s, db)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(f"{API}{path}", params=params, headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc: raise HTTPException(502, "GitHub is temporarily unavailable") from exc
    if response.status_code in (401, 403): raise HTTPException(403, "GitHub denied this request; check the App installation permissions")
    if response.status_code == 404: raise HTTPException(404, "Repository or resource not found")
    if response.status_code == 429 or response.headers.get("x-ratelimit-remaining") == "0": raise HTTPException(429, "GitHub API rate limit reached; try again later")
    if not response.is_success: raise HTTPException(502, "GitHub request failed")
    return response.json()


@router.get("/connect")
async def connect(request: Request, user: AuthenticatedUser = Depends(get_current_user)):
    s: Settings = request.app.state.settings; _require_config(s); value = _state(user, s)
    response = RedirectResponse("https://github.com/login/oauth/authorize?" + urlencode({"client_id": s.github_client_id, "redirect_uri": s.github_redirect_uri, "state": value, "scope": "read:user repo"}), 302)
    response.set_cookie(STATE_COOKIE, value, max_age=STATE_TTL_SECONDS, httponly=True, secure=s.auth_cookie_secure, samesite="lax", path="/api/plugins/github")
    return response


@router.get("/callback")
async def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None, installation_id: str | None = None, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if error or not state: return _redirect("cancelled")
    try:
        _verify_state(state, request, user); s: Settings = request.app.state.settings; _require_config(s)
        # GitHub App setup URLs return here with installation_id (rather than
        # OAuth's authorization code). Bind only to this verified user/state.
        if installation_id and not code:
            existing = await _connection(user, db)
            existing.installation_id = installation_id
            await db.commit()
            return _redirect("installed")
        if not code: return _redirect("cancelled")
        profile, tokens = await _oauth_profile(code, s); github_id = str(profile["id"])
        conflict = (await db.execute(select(GitHubConnection).where(GitHubConnection.github_user_id == github_id, GitHubConnection.user_id != user.id))).scalar_one_or_none()
        if conflict: raise HTTPException(409, "This GitHub account is already connected to another Aritioz user")
        values = {"github_user_id": github_id, "username": profile["login"], "avatar_url": profile.get("avatar_url"), "installation_id": installation_id or tokens.get("installation_id"), "encrypted_access_token": _cipher(s).encrypt(tokens["access_token"].encode()).decode(), "encrypted_refresh_token": _cipher(s).encrypt(tokens["refresh_token"].encode()).decode() if tokens.get("refresh_token") else None, "token_expires_at": _parse_time(tokens.get("expires_at")), "refresh_token_expires_at": _parse_time(tokens.get("refresh_token_expires_at")), "status": "connected"}
        existing = (await db.execute(select(GitHubConnection).where(GitHubConnection.user_id == user.id))).scalar_one_or_none()
        if existing:
            for key, value in values.items(): setattr(existing, key, value)
        else: db.add(GitHubConnection(user_id=user.id, **values))
        await db.commit()
        # A GitHub App installation grants the least-privilege repository
        # permissions selected by the owner. The setup URL returns to this
        # callback and is protected by the same signed state cookie.
        if not values["installation_id"] and s.github_app_slug:
            return RedirectResponse("https://github.com/apps/" + s.github_app_slug + "/installations/new?" + urlencode({"state": state}), status_code=303)
        return _redirect("connected")
    except HTTPException as exc:
        logger.warning("GitHub OAuth callback rejected: status=%s", exc.status_code); return _redirect("error")


@router.get("/status")
async def connection_status(request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    settings: Settings = request.app.state.settings
    missing = _missing_settings(settings)
    if missing:
        return JSONResponse(status_code=503, content={"connected": False, "error": "GitHub integration is not configured. Missing: " + ", ".join(missing)})
    c = (await db.execute(select(GitHubConnection).where(GitHubConnection.user_id == user.id))).scalar_one_or_none()
    return {"connected": False, "status": "disconnected"} if not c else _public(c)


@router.post("/disconnect")
async def disconnect(user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    c = (await db.execute(select(GitHubConnection).where(GitHubConnection.user_id == user.id))).scalar_one_or_none()
    if c: await db.delete(c); await db.commit()
    return {"connected": False, "status": "disconnected"}


@router.get("/repositories")
async def repositories(request: Request, q: str = "", user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    connection = await _connection(user, db)
    # Installation tokens represent the app, not a GitHub user. GitHub exposes
    # only the repositories granted to that installation at this endpoint.
    if connection.installation_id:
        payload = await _github(connection, request.app.state.settings, db, "/installation/repositories", {"per_page": "100"})
        rows = payload.get("repositories", []) if isinstance(payload, dict) else []
    else:
        rows = await _github(connection, request.app.state.settings, db, "/user/repos", {"per_page": "100", "sort": "updated", "affiliation": "owner,collaborator,organization_member"})
    return [item for item in rows if not q or q.lower() in str(item.get("full_name", "")).lower()]


@router.get("/repositories/{owner}/{repo}")
async def repository(owner: str, repo: str, request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)): return await _github(await _connection(user, db), request.app.state.settings, db, f"/repos/{owner}/{repo}")
@router.get("/repositories/{owner}/{repo}/branches")
async def branches(owner: str, repo: str, request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)): return await _github(await _connection(user, db), request.app.state.settings, db, f"/repos/{owner}/{repo}/branches")
@router.get("/repositories/{owner}/{repo}/commits")
async def commits(owner: str, repo: str, request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)): return await _github(await _connection(user, db), request.app.state.settings, db, f"/repos/{owner}/{repo}/commits", {"per_page": "50"})
@router.get("/repositories/{owner}/{repo}/contents")
async def contents(owner: str, repo: str, request: Request, path: str = "", user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)): return await _github(await _connection(user, db), request.app.state.settings, db, f"/repos/{owner}/{repo}/contents/{path.lstrip('/')}")
@router.get("/repositories/{owner}/{repo}/pulls")
async def pulls(owner: str, repo: str, request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)): return await _github(await _connection(user, db), request.app.state.settings, db, f"/repos/{owner}/{repo}/pulls", {"state": "open"})
@router.get("/repositories/{owner}/{repo}/issues")
async def issues(owner: str, repo: str, request: Request, user: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)): return await _github(await _connection(user, db), request.app.state.settings, db, f"/repos/{owner}/{repo}/issues", {"state": "open"})
