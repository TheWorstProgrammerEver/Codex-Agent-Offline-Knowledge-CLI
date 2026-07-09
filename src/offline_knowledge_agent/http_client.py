from __future__ import annotations

from dataclasses import dataclass
import urllib.error
import urllib.request

from .errors import OfflineKnowledgeError


@dataclass(frozen=True)
class HttpResponse:
    body: bytes
    status: int
    headers: dict[str, str]


def fetch_url(url: str, timeout: int) -> HttpResponse:
    request = urllib.request.Request(url, headers={"User-Agent": "offline-knowledge-agent/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return HttpResponse(
                body=response.read(),
                status=response.status,
                headers={key.lower(): value for key, value in response.headers.items()},
            )
    except urllib.error.HTTPError as exc:
        raise OfflineKnowledgeError(f"Kiwix returned HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise OfflineKnowledgeError(f"could not reach local Kiwix service at {url}: {exc.reason}") from exc
