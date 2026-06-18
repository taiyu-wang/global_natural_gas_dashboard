from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


@dataclass
class EiaClient:
    api_key: str
    base_url: str = "https://api.eia.gov/v2"
    calls_per_minute: int = 55
    timeout_seconds: int = 45
    max_retries: int = 3
    _last_call_at: float = field(default=0.0, init=False)

    def get(self, route: str, params: list[tuple[str, Any]] | None = None) -> dict[str, Any]:
        clean_route = route.strip("/")
        query = [("api_key", self.api_key)]
        query.extend((key, value) for key, value in (params or []) if value not in (None, ""))
        url = f"{self.base_url.rstrip('/')}/{clean_route}"
        if query:
            url = f"{url}?{urlencode(query)}"

        for attempt in range(self.max_retries + 1):
            self._throttle()
            request = Request(url, headers={"Accept": "application/json", "User-Agent": "europe-gas-pipeline/0.1"})
            try:
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    body = response.read().decode("utf-8")
                payload = json.loads(body)
                if not isinstance(payload, dict):
                    raise RuntimeError(f"EIA API returned a non-object response: {_redact_api_key(url)}")
                return payload
            except HTTPError as exc:
                if exc.code == 429 or 500 <= exc.code < 600:
                    if attempt < self.max_retries:
                        time.sleep(min(60, 2 ** attempt * 5))
                        continue
                detail = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"EIA API request failed {exc.code}: {_redact_api_key(url)}\n{detail}") from exc
            except (URLError, TimeoutError) as exc:
                if attempt < self.max_retries:
                    time.sleep(min(60, 2 ** attempt * 5))
                    continue
                raise RuntimeError(f"EIA API request failed: {_redact_api_key(url)}") from exc

        raise RuntimeError(f"EIA API request failed after retries: {_redact_api_key(url)}")

    def metadata(self, route: str = "") -> dict[str, Any]:
        payload = self.get(route)
        response = payload.get("response")
        if not isinstance(response, dict):
            raise ValueError(f"Expected EIA metadata response object for route {route!r}")
        return response

    def facet(self, route: str, facet_id: str) -> list[dict[str, Any]]:
        payload = self.get(f"{route.strip('/')}/facet/{facet_id}")
        response = payload.get("response")
        if not isinstance(response, dict):
            raise ValueError(f"Expected EIA facet response object for route {route!r}/{facet_id}")
        facets = response.get("facets") or []
        if not isinstance(facets, list):
            raise ValueError(f"Expected EIA facet array for route {route!r}/{facet_id}")
        return [item for item in facets if isinstance(item, dict)]

    def iter_data(
        self,
        route: str,
        params: list[tuple[str, Any]] | None = None,
        page_size: int = 5000,
    ) -> list[dict[str, Any]]:
        all_rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            page_params = list(params or [])
            page_params.extend([("offset", offset), ("length", min(page_size, 5000))])
            payload = self.get(f"{route.strip('/')}/data", page_params)
            response = payload.get("response")
            if not isinstance(response, dict):
                raise ValueError(f"Expected EIA data response object for route {route!r}")
            data = response.get("data") or []
            if not isinstance(data, list):
                raise ValueError(f"Expected EIA data array for route {route!r}")
            all_rows.extend(item for item in data if isinstance(item, dict))

            total = int(response.get("total") or len(all_rows))
            offset += len(data)
            if offset >= total or not data:
                break
        return all_rows

    def _throttle(self) -> None:
        interval = 60 / max(1, self.calls_per_minute)
        elapsed = time.monotonic() - self._last_call_at
        if elapsed < interval:
            time.sleep(interval - elapsed)
        self._last_call_at = time.monotonic()


def _redact_api_key(url: str) -> str:
    parts = urlsplit(url)
    query = [
        (key, "REDACTED" if key == "api_key" else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
