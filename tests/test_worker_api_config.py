"""Check Worker endpoint migration without importing or starting the bot."""

import ast
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "VIVAANXMUSIC/platforms/Youtube.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
CONSTANTS = {"DEFAULT_WORKER_FALLBACK_API_URL", "LEGACY_WORKER_FALLBACK_API_URL"}
NODES = [
    node for node in TREE.body
    if (isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id in CONSTANTS
                for target in node.targets))
    or (isinstance(node, ast.FunctionDef) and node.name == "_worker_api_url_from_env")
]
CONFIG = {"os": os}
exec(compile(ast.Module(body=NODES, type_ignores=[]), str(SOURCE), "exec"), CONFIG)
LINKS = {}
exec(compile(ast.Module(body=[
    node for node in ast.walk(TREE)
    if isinstance(node, ast.FunctionDef)
    and node.name in {"first_media_url", "select_media_links"}
], type_ignores=[]), str(SOURCE), "exec"), LINKS)


class WorkerAPIConfigTests(unittest.TestCase):
    def resolve(self, value=None):
        env = {} if value is None else {"WORKER_FALLBACK_API_URL": value}
        with patch.dict(os.environ, env, clear=True):
            return CONFIG["_worker_api_url_from_env"]()

    def test_unset_uses_dedicated_worker(self):
        self.assertEqual(self.resolve(), CONFIG["DEFAULT_WORKER_FALLBACK_API_URL"])

    def test_old_heroku_config_migrates_after_update(self):
        legacy = CONFIG["LEGACY_WORKER_FALLBACK_API_URL"]
        for value in (legacy, legacy + "/", " " + legacy + "/ "):
            with self.subTest(value=value):
                self.assertEqual(self.resolve(value), self.resolve())

    def test_custom_endpoints_are_preserved(self):
        for value in ("https://custom.example/yt", "https://custom.example/",
                      CONFIG["LEGACY_WORKER_FALLBACK_API_URL"] + "/custom"):
            with self.subTest(value=value):
                self.assertEqual(self.resolve(value), value)

    def test_explicit_disable_is_preserved(self):
        self.assertEqual(self.resolve(""), "")
        self.assertEqual(self.resolve("  "), "")

    def test_deployment_defaults_match_runtime(self):
        app = json.loads((ROOT / "app.json").read_text(encoding="utf-8"))
        self.assertEqual(app["env"]["WORKER_FALLBACK_API_URL"]["value"], self.resolve())
        sample = (ROOT / "sample.env").read_text(encoding="utf-8")
        self.assertIn("WORKER_FALLBACK_API_URL=" + self.resolve() + "\n", sample)

    def test_streaming_and_download_contract_unchanged(self):
        for media_format in ("mp3", "mp4"):
            payload = {"success": True, "streamingUrl": "https://media.example/play",
                       "directLink": "https://media.example/download"}
            streamed = LINKS["select_media_links"](payload, media_format, prefer_stream=True)
            self.assertEqual(streamed["play_url"], payload["streamingUrl"])
            self.assertEqual(streamed["cache_url"], payload["directLink"])
            downloaded = LINKS["select_media_links"](payload, media_format)
            self.assertEqual(downloaded["play_url"], payload["directLink"])


if __name__ == "__main__":
    unittest.main()
