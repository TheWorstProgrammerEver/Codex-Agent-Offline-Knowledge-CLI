from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from offline_knowledge_agent.config import load_config, with_overrides
from offline_knowledge_agent.errors import OfflineKnowledgeError


class ConfigTests(unittest.TestCase):
    def test_loads_canonical_config_from_cwd(self) -> None:
        with tempfile.TemporaryDirectory(prefix="offline-knowledge-config-") as temp_dir:
            root = Path(temp_dir)
            catalog = root / "catalog.json"
            config_path = root / "offline-knowledge-agent.config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "catalog_path": str(catalog),
                        "kiwix_base_url": "http://127.0.0.1:8089/",
                        "service_name": "fixture.service",
                        "default_limit": 2,
                        "default_timeout_seconds": 3,
                        "default_max_chars": 4,
                    }
                ),
                encoding="utf-8",
            )

            config = load_config(None, environ={}, cwd=root)

            self.assertEqual(config.catalog_path, catalog)
            self.assertEqual(config.kiwix_base_url, "http://127.0.0.1:8089")
            self.assertEqual(config.service_name, "fixture.service")
            self.assertEqual(config.default_limit, 2)
            self.assertEqual(config.default_timeout_seconds, 3)
            self.assertEqual(config.default_max_chars, 4)

    def test_cli_overrides_config_values(self) -> None:
        config = load_config(None, environ={}, cwd=Path("/tmp/no-such-config"))
        overridden = with_overrides(
            config,
            catalog_path="/tmp/catalog.json",
            kiwix_base_url="http://127.0.0.1:8090",
            service_name="override.service",
        )

        self.assertEqual(overridden.catalog_path, Path("/tmp/catalog.json"))
        self.assertEqual(overridden.kiwix_base_url, "http://127.0.0.1:8090")
        self.assertEqual(overridden.service_name, "override.service")

    def test_unknown_config_key_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="offline-knowledge-config-") as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(json.dumps({"catalogPath": "/tmp/catalog.json"}), encoding="utf-8")

            with self.assertRaisesRegex(OfflineKnowledgeError, "unknown config key"):
                load_config(path, environ={}, cwd=Path(temp_dir))


if __name__ == "__main__":
    unittest.main()
