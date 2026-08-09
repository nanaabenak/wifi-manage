"""Minimal Ruijie Cloud HTTP client for lab scripts."""

from __future__ import annotations

from typing import Any

import httpx

from .config import Config
from .sanitize import redact_url, sanitize


FIXED_OAUTH_TOKEN = "d63dss0a81e4415a889ac5b78fsc904a"


class RuijieClient:
    def __init__(self, cfg: Config, timeout: float = 30.0):
        self.cfg = cfg
        self.access_token: str | None = None
        self._client = httpx.Client(timeout=timeout, follow_redirects=True)

    def close(self) -> None:
        self._client.close()

    def _url(self, path: str) -> str:
        if path.startswith("http"):
            return path
        return f"{self.cfg.cloud_url}{path}"

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        use_token: bool = True,
    ) -> dict[str, Any]:
        params = dict(params or {})
        if use_token:
            if not self.access_token:
                raise RuntimeError("access_token not set; authenticate first")
            params.setdefault("access_token", self.access_token)
            if self.cfg.tenant_id and "tenantId" not in params:
                # Optional; included only when env provides it.
                params["tenantId"] = self.cfg.tenant_id

        url = self._url(path)
        try:
            resp = self._client.request(
                method,
                url,
                params=params,
                json=json_body,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
            body: Any
            try:
                body = resp.json()
            except Exception:
                body = {"_non_json": True, "_text_preview": (resp.text or "")[:500]}
            return {
                "http_status": resp.status_code,
                "url": redact_url(str(resp.request.url)),
                "method": method.upper(),
                "request_params": sanitize(
                    {k: v for k, v in params.items() if k != "access_token"}
                ),
                "request_body": sanitize(json_body),
                "response": sanitize(body),
            }
        except httpx.HTTPError as exc:
            return {
                "http_status": None,
                "url": redact_url(url),
                "method": method.upper(),
                "request_params": sanitize(
                    {k: v for k, v in params.items() if k != "access_token"}
                ),
                "request_body": sanitize(json_body),
                "response": {"_error": type(exc).__name__, "_message": str(exc)},
            }

    def authenticate(self) -> dict[str, Any]:
        result = self.request(
            "POST",
            f"/service/api/oauth20/client/access_token",
            params={"token": FIXED_OAUTH_TOKEN},
            json_body={"appid": self.cfg.appid, "secret": self.cfg.secret},
            use_token=False,
        )
        body = result.get("response") or {}
        # Response is sanitized; need real token from raw call for subsequent use.
        # Re-parse from a dedicated internal fetch that does not log secret fields.
        raw = self._client.post(
            self._url("/service/api/oauth20/client/access_token"),
            params={"token": FIXED_OAUTH_TOKEN},
            json={"appid": self.cfg.appid, "secret": self.cfg.secret},
            headers={"Content-Type": "application/json"},
        )
        try:
            raw_json = raw.json()
        except Exception:
            raw_json = {}
        token = raw_json.get("accessToken") or raw_json.get("access_token")
        if isinstance(token, str) and token:
            self.access_token = token
        # Overwrite response with sanitized version (hide token)
        result["http_status"] = raw.status_code
        result["response"] = sanitize(raw_json)
        result["_authenticated"] = bool(self.access_token)
        return result
