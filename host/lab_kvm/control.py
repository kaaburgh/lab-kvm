"""Explicit, certificate-verified HTTPS control; never retry mutations."""
from __future__ import annotations
import http.client
import json
from pathlib import Path
import re
import ssl
from urllib.parse import urlsplit
from .trace import operation


class ControlError(RuntimeError):
    pass


def connection(url: str, ca: Path, token_file: Path, timeout: float, max_timeout: float = 30):
    u = urlsplit(url)
    if (u.scheme != "https" or not u.hostname or u.username or u.password or
            u.path not in ("", "/") or u.query or u.fragment):
        raise ControlError("Expected an explicit https://host[:port] endpoint")
    if not 0 < timeout <= max_timeout:
        raise ControlError(f"Timeout must be in (0,{max_timeout}] seconds")
    if token_file.stat().st_mode & 0o077:
        raise ControlError("Token file must not be readable by group or others (chmod 600)")
    token = token_file.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", token):
        raise ControlError("Expected a 64-digit lowercase hex token")
    context = ssl.create_default_context(cafile=str(ca))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    con = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=context)
    return con, token


@operation("control")
def request(url: str, ca: Path, token_file: Path, path: str,
            body: dict | None = None, timeout: float = 5) -> dict:
    if path not in ("/v1/status", "/v1/arm", "/v1/key", "/v1/disarm", "/v1/storage/export"):
        raise ControlError("Unknown API path")
    con, token = connection(url, ca, token_file, timeout)
    method = "GET" if path == "/v1/status" else "POST"
    data = None if body is None else json.dumps(body, separators=(",", ":")).encode("ascii")
    try:
        con.request(method, path, body=data, headers={"Authorization": "Bearer " + token,
                    "Content-Type": "application/json", "Connection": "close"})
        res = con.getresponse()
        raw = res.read(4097)
        if len(raw) > 4096:
            raise ControlError("Oversized API response; mutation outcome may be uncertain")
        if res.status not in (200, 202):
            raise ControlError(f"Device returned HTTP {res.status}; do not blindly retry mutations")
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ControlError("Invalid API response")
        return obj
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise ControlError("HTTPS request failed; if this was a mutation, query status before any new input") from exc
    finally:
        con.close()
