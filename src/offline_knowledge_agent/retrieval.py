from __future__ import annotations

import datetime as dt
import json
from typing import Any
import urllib.parse

from .catalog import archive_summary, content_key, find_archive, has_full_text_index, load_catalog
from .config import AgentConfig, require_catalog_path
from .errors import OfflineKnowledgeError
from .html_extract import extract_article, html_fragment_text, parse_search_results
from .http_client import fetch_url


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def local_url(config: AgentConfig, path: str) -> str:
    return urllib.parse.urljoin(f"{config.kiwix_base_url.rstrip('/')}/", path.lstrip("/"))


def interface_metadata(config: AgentConfig) -> dict[str, Any]:
    return {
        "name": "offline-knowledge-agent",
        "schema_version": "1.0",
        "source_issue": config.source_issue,
        "network_scope": "local catalog file plus configured Kiwix HTTP routes",
        "kiwix_service": config.service_name,
        "kiwix_base_url": config.kiwix_base_url,
    }


def context(config: AgentConfig, catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "requested_at": utc_now(),
        "catalog_path": str(config.catalog_path) if config.catalog_path else None,
        "interface": interface_metadata(config),
    }
    if catalog is not None:
        payload["catalog_generated_at"] = catalog.get("generated_at")
        payload["archive_count"] = len(catalog.get("archives", []))
    return payload


def catalog_payload(config: AgentConfig, *, archive_query: str | None, include_raw: bool) -> dict[str, Any]:
    catalog = load_catalog(require_catalog_path(config))
    payload = {
        "ok": True,
        "context": context(config, catalog),
        "catalog": {
            "path": str(require_catalog_path(config)),
            "schema_version": catalog.get("schema_version"),
            "generated_at": catalog.get("generated_at"),
            "source_issue": catalog.get("source_issue"),
            "counts": catalog.get("counts"),
            "service": catalog.get("service"),
            "disk": catalog.get("disk"),
            "agent_interface": catalog.get("agent_interface"),
        },
    }
    if archive_query:
        payload["archive"] = archive_summary(find_archive(catalog, archive_query))
    elif include_raw:
        payload["raw_catalog"] = catalog
    else:
        payload["archives"] = [archive_summary(archive) for archive in catalog["archives"]]
    return payload


def suggest_payload(config: AgentConfig, *, archive_query: str, term: str, limit: int, timeout: int) -> dict[str, Any]:
    if not term.strip():
        raise OfflineKnowledgeError("missing search term")

    catalog = load_catalog(require_catalog_path(config))
    archive = find_archive(catalog, archive_query)
    params = urllib.parse.urlencode({"content": content_key(archive), "term": term})
    url = f"{config.kiwix_base_url}/suggest?{params}"
    response = fetch_url(url, timeout)

    try:
        suggestions = json.loads(response.body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise OfflineKnowledgeError("Kiwix suggestion route returned invalid JSON") from exc
    if not isinstance(suggestions, list):
        raise OfflineKnowledgeError("Kiwix suggestion route returned unexpected JSON")

    parsed = []
    for rank, item in enumerate(suggestions[:limit], start=1):
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        url_path = f"/{content_key(archive)}/{path}" if isinstance(path, str) and path else None
        parsed.append(
            {
                "rank": rank,
                "title": item.get("value"),
                "kind": item.get("kind"),
                "article_path": path,
                "url_path": url_path,
                "local_url": local_url(config, url_path) if url_path else None,
                "label_text": html_fragment_text(str(item.get("label", ""))),
            }
        )

    return {
        "ok": True,
        "context": context(config, catalog),
        "archive": archive_summary(archive),
        "retrieval": {
            "mode": "kiwix_suggest_json",
            "url": url,
            "http_status": response.status,
            "term": term,
            "limit": limit,
        },
        "suggestions": parsed,
    }


def search_payload(config: AgentConfig, *, archive_query: str, query: str, limit: int, timeout: int) -> dict[str, Any]:
    if not query.strip():
        raise OfflineKnowledgeError("missing search term")

    catalog = load_catalog(require_catalog_path(config))
    archive = find_archive(catalog, archive_query)
    params = urllib.parse.urlencode({"content": content_key(archive), "pattern": query})
    url = f"{config.kiwix_base_url}/search?{params}"
    response = fetch_url(url, timeout)
    raw_results, result_window = parse_search_results(response.body)
    prefix = f"/{content_key(archive)}/"
    results = []

    for rank, item in enumerate(raw_results[:limit], start=1):
        href = str(item["url_path"])
        path = href.removeprefix(prefix).lstrip("/")
        results.append(
            {
                "rank": rank,
                "title": item.get("title"),
                "url_path": href,
                "article_path": urllib.parse.unquote(path),
                "local_url": local_url(config, href),
                "snippet": item.get("snippet"),
                "book_title": item.get("book_title"),
                "word_count": item.get("word_count"),
            }
        )

    warnings = []
    if not has_full_text_index(archive):
        warnings.append(
            "archive metadata does not advertise _ftindex:yes; "
            "Kiwix search may be title-oriented or incomplete"
        )

    return {
        "ok": True,
        "context": context(config, catalog),
        "archive": archive_summary(archive),
        "retrieval": {
            "mode": "kiwix_search_html_parsed_to_json",
            "url": url,
            "http_status": response.status,
            "query": query,
            "limit": limit,
            "limitations": [
                "Kiwix /search returns HTML; this command parses the result list into JSON.",
                "Search quality depends on whether the ZIM archive includes a full-text index.",
                "Only the first Kiwix result page is parsed before the local limit is applied.",
            ],
            "warnings": warnings,
        },
        "result_window": result_window,
        "results": results,
    }


def article_payload(
    config: AgentConfig,
    *,
    archive_query: str,
    path: str | None,
    url_path: str | None,
    title: str | None,
    max_chars: int,
    timeout: int,
) -> dict[str, Any]:
    catalog = load_catalog(require_catalog_path(config))
    archive = find_archive(catalog, archive_query)
    article_path = normalize_article_path(archive, path=path, url_path=url_path, title=title)
    encoded_path = urllib.parse.quote(article_path, safe="/:@!$&'()*+,;=-._~%")
    route = f"/{content_key(archive)}/{encoded_path}"
    url = local_url(config, route)
    response = fetch_url(url, timeout)
    extracted = extract_article(response.body)

    text = extracted.text
    truncated = False
    if text is not None and len(text) > max_chars:
        text = text[:max_chars]
        truncated = True

    return {
        "ok": True,
        "context": context(config, catalog),
        "archive": archive_summary(archive),
        "retrieval": {
            "mode": "kiwix_article_html_text_extract",
            "url": url,
            "http_status": response.status,
            "content_type": response.headers.get("content-type"),
            "bytes": len(response.body),
            "text_truncated": truncated,
            "max_chars": max_chars,
            "limitations": [
                "Article text is extracted from Kiwix-served HTML with scripts, styles, forms, and toolbar elements skipped.",
                "Use article.local_url for exact rendered HTML, media, tables, and page-specific license details.",
            ],
        },
        "article": {
            "path": article_path,
            "url_path": route,
            "local_url": url,
            "html_title": extracted.title,
            "canonical_url": extracted.canonical_url,
            "text": text,
        },
    }


def normalize_article_path(
    archive: dict[str, Any],
    *,
    path: str | None,
    url_path: str | None,
    title: str | None,
) -> str:
    if title:
        return title.strip().replace(" ", "_")
    value = path or url_path
    if not value:
        raise OfflineKnowledgeError("missing article path")

    parsed = urllib.parse.urlparse(value)
    raw_path = parsed.path if parsed.scheme else value
    prefix = f"/{content_key(archive)}/"
    if raw_path.startswith(prefix):
        raw_path = raw_path[len(prefix) :]
    normalized = urllib.parse.unquote(raw_path.lstrip("/"))
    if not normalized:
        raise OfflineKnowledgeError("missing article path")
    return normalized
