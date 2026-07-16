from __future__ import annotations

import base64
import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: Any


class HttpClient:
    def __init__(self, timeout: float = 12.0, verify_tls: bool = True) -> None:
        self.timeout = timeout
        self.context = None if verify_tls else ssl._create_unverified_context()

    def request(
        self,
        method: str,
        url: str,
        *,
        body: Any = None,
        headers: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
    ) -> HttpResponse:
        data = None
        request_headers = {
            "Accept": "application/json",
            "User-Agent": "lolrunes-cli/0.1 (+https://github.com/local/lolrunes-cli)",
        }
        if headers:
            request_headers.update(headers)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        if auth:
            token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode("utf-8")).decode("ascii")
            request_headers["Authorization"] = f"Basic {token}"

        req = urllib.request.Request(url, data=data, headers=request_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.context) as resp:
                return HttpResponse(resp.status, self._decode(resp.read()))
        except urllib.error.HTTPError as exc:
            return HttpResponse(exc.code, self._decode(exc.read()))

    @staticmethod
    def _decode(raw: bytes) -> Any:
        if not raw:
            return None
        text = raw.decode("utf-8", errors="replace")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
