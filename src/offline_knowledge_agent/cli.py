from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import TextIO

from .config import (
    CANONICAL_CONFIG_FILENAME,
    CONFIG_ENV_VAR,
    AgentConfig,
    load_config,
    nonnegative_int,
    positive_int,
    with_overrides,
)
from .errors import OfflineKnowledgeError
from .retrieval import (
    article_payload,
    catalog_payload,
    context,
    search_payload,
    suggest_payload,
)


def main(argv: list[str] | None = None) -> int:
    return run(argv if argv is not None else sys.argv[1:], stdout=sys.stdout, stderr=sys.stderr)


def run(
    argv: list[str],
    *,
    stdout: TextIO,
    stderr: TextIO,
    environ: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = AgentConfig()

    try:
        config = resolve_config(args, environ=environ, cwd=cwd)
        payload = args.func(args, config)
        write_json(payload, stdout)
        return 0
    except (OfflineKnowledgeError, OSError, ValueError) as exc:
        write_json({"ok": False, "context": context(config), "error": str(exc)}, stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Agent-friendly JSON catalog, search, and article retrieval for a local Kiwix reservoir.",
    )
    parser.add_argument(
        "--config",
        help=(
            f"JSON config path. Defaults to ${CONFIG_ENV_VAR}, then ./{CANONICAL_CONFIG_FILENAME} "
            "when present."
        ),
    )
    parser.add_argument("--catalog", help="aggregate catalog JSON path; overrides catalog_path in config")
    parser.add_argument("--kiwix-base-url", help="Kiwix base URL; overrides kiwix_base_url in config")
    parser.add_argument("--service-name", help="service name for provenance; overrides service_name in config")
    parser.add_argument("--source-issue", help="source issue URL for interface provenance; overrides source_issue in config")

    subparsers = parser.add_subparsers(dest="command", required=True)

    catalog_parser = subparsers.add_parser("catalog", help="emit archive catalog metadata as JSON")
    catalog_parser.add_argument("--archive", help="show one archive by filename, title, library ID, name, or URL path")
    catalog_parser.add_argument("--full", action="store_true", help="include the raw aggregate catalog")
    catalog_parser.set_defaults(func=command_catalog)

    suggest_parser = subparsers.add_parser("suggest", help="call Kiwix suggestion JSON for one archive")
    suggest_parser.add_argument("--archive", required=True, help="archive filename, title, library ID, name, or URL path")
    suggest_parser.add_argument("--term", required=True, help="title prefix or term")
    suggest_parser.add_argument("--limit", type=parse_positive_int, help="max suggestions; overrides default_limit")
    suggest_parser.add_argument("--timeout", type=parse_positive_int, help="HTTP timeout seconds")
    suggest_parser.set_defaults(func=command_suggest)

    search_parser = subparsers.add_parser("search", help="parse Kiwix search results into JSON for one archive")
    search_parser.add_argument("--archive", required=True, help="archive filename, title, library ID, name, or URL path")
    search_parser.add_argument("--query", required=True, help="search query")
    search_parser.add_argument("--limit", type=parse_positive_int, help="max results; overrides default_limit")
    search_parser.add_argument("--timeout", type=parse_positive_int, help="HTTP timeout seconds")
    search_parser.set_defaults(func=command_search)

    article_parser = subparsers.add_parser("article", help="retrieve a Kiwix article and extract text as JSON")
    article_parser.add_argument("--archive", required=True, help="archive filename, title, library ID, name, or URL path")
    target = article_parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--path", help="article path inside the archive, such as Raspberry_Pi")
    target.add_argument("--url-path", help="full Kiwix URL path, such as /wikipedia_en_all_maxi_2026-02/Raspberry_Pi")
    target.add_argument("--title", help="article title; spaces are converted to underscores")
    article_parser.add_argument("--max-chars", type=parse_nonnegative_int, help="maximum extracted text characters")
    article_parser.add_argument("--timeout", type=parse_positive_int, help="HTTP timeout seconds")
    article_parser.set_defaults(func=command_article)

    return parser


def resolve_config(args: argparse.Namespace, *, environ: dict[str, str] | None, cwd: Path | None) -> AgentConfig:
    config = load_config(args.config, environ=environ or os.environ, cwd=cwd)
    return with_overrides(
        config,
        catalog_path=args.catalog,
        kiwix_base_url=args.kiwix_base_url,
        service_name=args.service_name,
        source_issue=args.source_issue,
    )


def command_catalog(args: argparse.Namespace, config: AgentConfig) -> dict:
    return catalog_payload(config, archive_query=args.archive, include_raw=args.full)


def command_suggest(args: argparse.Namespace, config: AgentConfig) -> dict:
    return suggest_payload(
        config,
        archive_query=args.archive,
        term=args.term,
        limit=args.limit if args.limit is not None else config.default_limit,
        timeout=args.timeout if args.timeout is not None else config.default_timeout_seconds,
    )


def command_search(args: argparse.Namespace, config: AgentConfig) -> dict:
    return search_payload(
        config,
        archive_query=args.archive,
        query=args.query,
        limit=args.limit if args.limit is not None else config.default_limit,
        timeout=args.timeout if args.timeout is not None else config.default_timeout_seconds,
    )


def command_article(args: argparse.Namespace, config: AgentConfig) -> dict:
    return article_payload(
        config,
        archive_query=args.archive,
        path=args.path,
        url_path=args.url_path,
        title=args.title,
        max_chars=args.max_chars if args.max_chars is not None else config.default_max_chars,
        timeout=args.timeout if args.timeout is not None else config.default_timeout_seconds,
    )


def write_json(payload: dict, stream: TextIO) -> None:
    json.dump(payload, stream, indent=2, sort_keys=True)
    stream.write("\n")


def parse_positive_int(value: str) -> int:
    try:
        return positive_int(int(value), "value")
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    except OfflineKnowledgeError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def parse_nonnegative_int(value: str) -> int:
    try:
        return nonnegative_int(int(value), "value")
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    except OfflineKnowledgeError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
