# Codex Agent Offline Knowledge CLI

Agent-friendly JSON catalog, search, suggestion, and article retrieval for a
local Kiwix/offline knowledge reservoir.

This CLI preserves the human Kiwix browser UI. It does not run a daemon or bind
a new port. It reads a generated aggregate catalog file and calls the configured
local Kiwix HTTP routes, then returns structured JSON with source archive,
checksum, freshness, and retrieval provenance.

Source issue: [RYA-71 - Expose agent-friendly offline catalog and retrieval interface](https://linear.app/ryan-hayward/issue/RYA-71/expose-agent-friendly-offline-catalog-and-retrieval-interface)

## Install

Requires Python 3.11 or newer and has no runtime package dependencies.

```bash
python3 -m pip install .
offline-knowledge-agent --help
```

From an uninstalled checkout:

```bash
PYTHONPATH=src python3 -m offline_knowledge_agent --help
```

## Configuration

The canonical local config filename is:

```text
offline-knowledge-agent.config.json
```

That file is intentionally ignored by git. Commit
`offline-knowledge-agent.config.example.json` is the template. The CLI loads
configuration in this order:

1. `--config <path>` when provided.
2. `$OFFLINE_KNOWLEDGE_AGENT_CONFIG` when set.
3. `./offline-knowledge-agent.config.json` when present.
4. CLI flags alone when no config file exists.

CLI flags override config file values.

Example:

```json
{
  "catalog_path": "/srv/offline-knowledge/catalog/offline-knowledge.json",
  "kiwix_base_url": "http://127.0.0.1:8080",
  "service_name": "kiwix-offline-knowledge.service",
  "default_limit": 10,
  "default_timeout_seconds": 30,
  "default_max_chars": 4000,
  "source_issue": "https://linear.app/ryan-hayward/issue/RYA-71/expose-agent-friendly-offline-catalog-and-retrieval-interface"
}
```

## Parameters

Config keys:

- `catalog_path`: path to the generated aggregate catalog JSON. Required unless
  `--catalog` is passed.
- `kiwix_base_url`: base URL for Kiwix routes, usually a local or LAN-safe URL.
  Default: `http://127.0.0.1:8080`.
- `service_name`: optional systemd service name recorded in output provenance.
- `default_limit`: default result count for `suggest` and `search`.
- `default_timeout_seconds`: default HTTP timeout for Kiwix route calls.
- `default_max_chars`: default extracted article text character limit.
- `source_issue`: source issue URL recorded in interface provenance.

Global CLI flags:

- `--config <path>`: explicit JSON config path.
- `--catalog <path>`: aggregate catalog path; overrides `catalog_path`.
- `--kiwix-base-url <url>`: Kiwix base URL; overrides `kiwix_base_url`.
- `--service-name <name>`: service name for provenance.
- `--source-issue <url>`: source issue URL for provenance.

Command flags:

- `catalog --archive <archive>`: inspect one archive by filename, filename stem,
  title, library ID, library name, or URL path.
- `catalog --full`: include the raw aggregate catalog.
- `suggest --archive <archive> --term <term> [--limit N] [--timeout N]`: call
  Kiwix `/suggest` JSON and add archive provenance.
- `search --archive <archive> --query <query> [--limit N] [--timeout N]`: call
  Kiwix `/search`, parse the result list, and add archive provenance.
- `article --archive <archive> (--path <path> | --url-path <path> | --title <title>) [--max-chars N] [--timeout N]`:
  retrieve Kiwix-served HTML and return extracted text plus the exact local URL.

## Example Calls

List archives:

```bash
offline-knowledge-agent catalog
```

Use flags instead of config:

```bash
offline-knowledge-agent \
  --catalog /srv/offline-knowledge/catalog/offline-knowledge.json \
  --kiwix-base-url http://127.0.0.1:8080 \
  catalog
```

Inspect one archive:

```bash
offline-knowledge-agent catalog --archive wikipedia_en_all_maxi_2026-02.zim
```

Get suggestions:

```bash
offline-knowledge-agent suggest \
  --archive wikipedia_en_all_maxi_2026-02.zim \
  --term Raspberry \
  --limit 5
```

Search:

```bash
offline-knowledge-agent search \
  --archive wikipedia_en_all_maxi_2026-02.zim \
  --query "Raspberry Pi" \
  --limit 5
```

Retrieve an article:

```bash
offline-knowledge-agent article \
  --archive wikipedia_en_all_maxi_2026-02.zim \
  --path Raspberry_Pi \
  --max-chars 2000
```

Failure output is JSON and exits non-zero for expected agent/operator mistakes,
such as a missing archive or an empty search term.

## Output Shape

Every successful response includes:

- `ok: true`
- `context`: request time, catalog generation time, archive count, configured
  Kiwix base URL, service name, and source issue.
- `archive` or `archives`: source archive metadata from the aggregate catalog,
  including filename, title, source URLs, checksum, retrieval and verification
  timestamps, license/provenance, refresh policy, library identity, and full
  text index flag.
- `retrieval`: command-specific route, HTTP status, query/term/path, and known
  limitations.

Article output also includes `article.local_url`, which should be used when an
agent or human needs exact rendered HTML, media, tables, or page-specific
license details.

## Retrieval Layer Choice

This tool intentionally uses the lowest-complexity retrieval layer:

- aggregate catalog JSON for inventory and provenance;
- Kiwix `/suggest` for structured title suggestions;
- Kiwix `/search` for search, parsed into JSON;
- Kiwix article routes for HTML retrieval and text extraction.

No external internet access is required for basic catalog, search, suggestion,
or article retrieval after the local corpus and Kiwix service are present.

Alternatives considered:

- Kiwix OPDS is useful for served inventory, but it does not contain the local
  manifest checksum, source URL, retrieval date, verification date, and refresh
  policy fields.
- `kiwix-search` is fast but returns titles only, without article paths,
  snippets, or local provenance.
- `python-libzim` can support direct ZIM reads and richer custom retrieval, but
  it adds a runtime dependency and is unnecessary for this JSON wrapper.
- A small HTTP shim or MCP server may be useful later if remote tools need a
  network API or MCP-native discovery. This CLI avoids another local service to
  bind, monitor, and document.

Known limitations:

- Kiwix `/search` returns HTML. This CLI parses the result list into JSON, so
  search output depends on Kiwix search page structure.
- Search quality varies by archive. Archives tagged `_ftindex:yes` advertise a
  full-text index; archives without it may behave more like title search.
- Article text extraction is a convenience view over served HTML. It skips
  scripts, styles, forms, SVGs, and Kiwix toolbar elements, but it is not a full
  semantic article parser.

## Validation

Run unit tests:

```bash
python3 -m unittest discover -s tests
```

Run examples against a local reservoir:

```bash
offline-knowledge-agent --catalog /srv/offline-knowledge/catalog/offline-knowledge.json catalog
offline-knowledge-agent --catalog /srv/offline-knowledge/catalog/offline-knowledge.json catalog --archive missing.zim
offline-knowledge-agent --catalog /srv/offline-knowledge/catalog/offline-knowledge.json search --archive wikipedia_en_all_maxi_2026-02.zim --query "Raspberry Pi" --limit 1
offline-knowledge-agent --catalog /srv/offline-knowledge/catalog/offline-knowledge.json search --archive wikipedia_en_all_maxi_2026-02.zim --query ""
offline-knowledge-agent --catalog /srv/offline-knowledge/catalog/offline-knowledge.json article --archive wikipedia_en_all_maxi_2026-02.zim --path Raspberry_Pi --max-chars 200
```
