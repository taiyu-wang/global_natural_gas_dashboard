from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass
class GieClient:
    api_key: str
    calls_per_minute: int = 55
    timeout_seconds: int = 45
    max_retries: int = 3
    _last_call_at: float = field(default=0.0, init=False)

    def get(self, base_url: str, params: dict[str, Any] | None = None) -> Any:
        params = {key: value for key, value in (params or {}).items() if value not in (None, "")}
        url = base_url
        if params:
            url = f"{base_url}?{urlencode(params)}"

        for attempt in range(self.max_retries + 1):
            self._throttle()
            request = Request(
                url,
                headers={
                    "x-key": self.api_key,
                    "Accept": "application/json",
                    "User-Agent": "curl/8.7.1",
                },
            )
            try:
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    body = response.read().decode("utf-8")
                return json.loads(body)
            except HTTPError as exc:
                if exc.code == 429 or 500 <= exc.code < 600:
                    if attempt < self.max_retries:
                        time.sleep(min(60, 2 ** attempt * 5))
                        continue
                detail = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"GIE API request failed {exc.code}: {url}\n{detail}") from exc
            except (URLError, TimeoutError) as exc:
                if attempt < self.max_retries:
                    time.sleep(min(60, 2 ** attempt * 5))
                    continue
                raise RuntimeError(f"GIE API request failed: {url}") from exc

        raise RuntimeError(f"GIE API request failed after retries: {url}")

    def iter_pages(
        self,
        base_url: str,
        params: dict[str, Any] | None = None,
        page_size: int = 300,
    ) -> list[dict[str, Any]]:
        all_rows: list[dict[str, Any]] = []
        page = 1
        while True:
            page_params = dict(params or {})
            page_params.update({"page": page, "size": min(page_size, 300)})
            payload = self.get(base_url, page_params)
            if not isinstance(payload, dict):
                raise ValueError(f"Expected JSON object from {base_url}")
            data = payload.get("data") or []
            if not isinstance(data, list):
                raise ValueError(f"Expected 'data' array from {base_url}")
            all_rows.extend(data)

            last_page = int(payload.get("last_page") or page)
            if page >= last_page:
                break
            page += 1
        return all_rows

    def _throttle(self) -> None:
        interval = 60 / max(1, self.calls_per_minute)
        elapsed = time.monotonic() - self._last_call_at
        if elapsed < interval:
            time.sleep(interval - elapsed)
        self._last_call_at = time.monotonic()
