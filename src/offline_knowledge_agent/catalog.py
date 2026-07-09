from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import OfflineKnowledgeError


def load_catalog(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise OfflineKnowledgeError(f"catalog not found: {path}")
    if not path.is_file():
        raise OfflineKnowledgeError(f"catalog path is not a file: {path}")

    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OfflineKnowledgeError(f"catalog is not valid JSON: {path}: {exc}") from exc

    if not isinstance(catalog, dict) or not isinstance(catalog.get("archives"), list):
        raise OfflineKnowledgeError(f"catalog has unexpected shape: {path}")
    return catalog


def archive_summary(archive: dict[str, Any]) -> dict[str, Any]:
    lib = library(archive)
    return {
        "filename": archive.get("filename"),
        "title": archive.get("title"),
        "category": archive.get("category"),
        "variant": archive.get("variant"),
        "size_bytes": archive.get("size_bytes"),
        "retrieved_at": archive.get("retrieved_at"),
        "verified_at": archive.get("verified_at"),
        "source_url": archive.get("source_url"),
        "descriptor_url": archive.get("descriptor_url"),
        "catalog_page_url": archive.get("catalog_page_url"),
        "checksum_sha256": checksum_sha256(archive),
        "license": archive.get("license"),
        "provenance": archive.get("provenance"),
        "refresh_policy": archive.get("refresh_policy"),
        "source_issue": archive.get("source_issue"),
        "manifest_path": archive.get("manifest_path"),
        "library": {
            "id": lib.get("id"),
            "name": lib.get("name"),
            "url_path": lib.get("url_path"),
            "date": lib.get("date"),
            "language": lib.get("language"),
            "article_count": lib.get("article_count"),
            "media_count": lib.get("media_count"),
            "tags": lib.get("tags"),
            "full_text_index": has_full_text_index(archive),
        },
    }


def find_archive(catalog: dict[str, Any], query: str) -> dict[str, Any]:
    needle = normalize_identifier(query)
    if not needle:
        raise OfflineKnowledgeError("missing archive identifier; use the catalog command to list archives")

    matches = [archive for archive in catalog["archives"] if needle in archive_identifiers(archive)]
    if not matches:
        examples = [str(archive.get("filename")) for archive in catalog["archives"][:8]]
        suffix = f"; examples: {', '.join(examples)}" if examples else ""
        raise OfflineKnowledgeError(f"archive not found: {query}{suffix}")
    if len(matches) > 1:
        names = ", ".join(str(archive.get("filename")) for archive in matches)
        raise OfflineKnowledgeError(f"archive identifier is ambiguous: {query}; matches: {names}")
    return matches[0]


def content_key(archive: dict[str, Any]) -> str:
    url_path = library(archive).get("url_path")
    if isinstance(url_path, str) and url_path.strip("/"):
        return url_path.strip("/")

    filename = archive.get("filename")
    if isinstance(filename, str) and filename:
        return Path(filename).stem

    raise OfflineKnowledgeError("archive has no usable Kiwix content key")


def has_full_text_index(archive: dict[str, Any]) -> bool:
    tags = library(archive).get("tags")
    if not isinstance(tags, str):
        return False
    return "_ftindex:yes" in {tag.strip() for tag in tags.split(";")}


def checksum_sha256(archive: dict[str, Any]) -> str | None:
    checksum = archive.get("checksum")
    if isinstance(checksum, dict):
        value = checksum.get("sha256")
        if isinstance(value, str):
            return value
    return None


def library(archive: dict[str, Any]) -> dict[str, Any]:
    value = archive.get("library")
    return value if isinstance(value, dict) else {}


def archive_identifiers(archive: dict[str, Any]) -> set[str]:
    filename = archive.get("filename")
    lib = library(archive)
    values = [
        filename,
        Path(filename).stem if isinstance(filename, str) else None,
        archive.get("title"),
        lib.get("id"),
        lib.get("name"),
        lib.get("url_path"),
    ]
    return {item for item in (normalize_identifier(value) for value in values) if item}


def normalize_identifier(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip().strip("/").lower()
