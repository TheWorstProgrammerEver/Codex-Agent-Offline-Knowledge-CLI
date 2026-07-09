from __future__ import annotations

from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
from typing import Any, Mapping

from .errors import OfflineKnowledgeError


CANONICAL_CONFIG_FILENAME = "offline-knowledge-agent.config.json"
CONFIG_ENV_VAR = "OFFLINE_KNOWLEDGE_AGENT_CONFIG"
DEFAULT_KIWIX_BASE_URL = "http://127.0.0.1:8080"
DEFAULT_SOURCE_ISSUE = (
    "https://linear.app/ryan-hayward/issue/RYA-71/"
    "expose-agent-friendly-offline-catalog-and-retrieval-interface"
)

_CONFIG_KEYS = {
    "catalog_path",
    "kiwix_base_url",
    "service_name",
    "default_limit",
    "default_timeout_seconds",
    "default_max_chars",
    "source_issue",
}


@dataclass(frozen=True)
class AgentConfig:
    catalog_path: Path | None = None
    kiwix_base_url: str = DEFAULT_KIWIX_BASE_URL
    service_name: str | None = None
    default_limit: int = 10
    default_timeout_seconds: int = 30
    default_max_chars: int = 4000
    source_issue: str = DEFAULT_SOURCE_ISSUE
    config_path: Path | None = None


def load_config(
    explicit_path: str | Path | None,
    *,
    environ: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> AgentConfig:
    env = environ if environ is not None else os.environ
    base_cwd = cwd if cwd is not None else Path.cwd()
    path, require_existing = _select_config_path(explicit_path, env, base_cwd)

    if path is None:
        return AgentConfig()
    if not path.exists():
        if require_existing:
            raise OfflineKnowledgeError(f"config file not found: {path}")
        return AgentConfig()
    if not path.is_file():
        raise OfflineKnowledgeError(f"config path is not a file: {path}")

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OfflineKnowledgeError(f"config file is not valid JSON: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise OfflineKnowledgeError(f"config file must contain a JSON object: {path}")

    unknown = sorted(set(data) - _CONFIG_KEYS)
    if unknown:
        raise OfflineKnowledgeError(f"unknown config key(s) in {path}: {', '.join(unknown)}")

    return _config_from_mapping(data, path)


def with_overrides(
    config: AgentConfig,
    *,
    catalog_path: str | Path | None = None,
    kiwix_base_url: str | None = None,
    service_name: str | None = None,
    source_issue: str | None = None,
) -> AgentConfig:
    changes: dict[str, Any] = {}
    if catalog_path:
        changes["catalog_path"] = Path(catalog_path)
    if kiwix_base_url:
        changes["kiwix_base_url"] = normalize_base_url(kiwix_base_url)
    if service_name:
        changes["service_name"] = service_name
    if source_issue:
        changes["source_issue"] = source_issue
    return replace(config, **changes)


def require_catalog_path(config: AgentConfig) -> Path:
    if config.catalog_path is None:
        raise OfflineKnowledgeError(
            "missing catalog path; pass --catalog or create "
            f"{CANONICAL_CONFIG_FILENAME} with catalog_path"
        )
    return config.catalog_path


def normalize_base_url(value: str) -> str:
    stripped = value.strip().rstrip("/")
    if not stripped:
        raise OfflineKnowledgeError("kiwix_base_url cannot be empty")
    if "://" not in stripped:
        raise OfflineKnowledgeError("kiwix_base_url must include http:// or https://")
    return stripped


def positive_int(value: int, key: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise OfflineKnowledgeError(f"{key} must be an integer")
    if value < 1:
        raise OfflineKnowledgeError(f"{key} must be at least 1")
    return value


def nonnegative_int(value: int, key: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise OfflineKnowledgeError(f"{key} must be an integer")
    if value < 0:
        raise OfflineKnowledgeError(f"{key} must be at least 0")
    return value


def _select_config_path(
    explicit_path: str | Path | None,
    env: Mapping[str, str],
    cwd: Path,
) -> tuple[Path | None, bool]:
    if explicit_path:
        return Path(explicit_path), True
    env_path = env.get(CONFIG_ENV_VAR)
    if env_path:
        return Path(env_path), True
    return cwd / CANONICAL_CONFIG_FILENAME, False


def _config_from_mapping(data: Mapping[str, Any], path: Path) -> AgentConfig:
    catalog_path = data.get("catalog_path")
    if catalog_path is not None and not isinstance(catalog_path, str):
        raise OfflineKnowledgeError("catalog_path must be a string")

    kiwix_base_url = data.get("kiwix_base_url", DEFAULT_KIWIX_BASE_URL)
    if not isinstance(kiwix_base_url, str):
        raise OfflineKnowledgeError("kiwix_base_url must be a string")

    service_name = data.get("service_name")
    if service_name is not None and not isinstance(service_name, str):
        raise OfflineKnowledgeError("service_name must be a string")

    source_issue = data.get("source_issue", DEFAULT_SOURCE_ISSUE)
    if not isinstance(source_issue, str):
        raise OfflineKnowledgeError("source_issue must be a string")

    return AgentConfig(
        catalog_path=Path(catalog_path) if catalog_path else None,
        kiwix_base_url=normalize_base_url(kiwix_base_url),
        service_name=service_name,
        default_limit=positive_int(data.get("default_limit", 10), "default_limit"),
        default_timeout_seconds=positive_int(
            data.get("default_timeout_seconds", 30),
            "default_timeout_seconds",
        ),
        default_max_chars=nonnegative_int(data.get("default_max_chars", 4000), "default_max_chars"),
        source_issue=source_issue,
        config_path=path,
    )
