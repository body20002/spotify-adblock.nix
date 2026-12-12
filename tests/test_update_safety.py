"""Safety-contract tests for scripts/update.py.

These tests use the same CLI seam as the success slice: a fixture repository,
PATH stubs for external commands, and assertions on exit status, package-file
bytes, and the recorded command log. No network is used here.
"""

from __future__ import annotations

import base64
from pathlib import Path
import subprocess
import tempfile
import unittest

from cli_fixture import (
    OLD_REV,
    UPSTREAM_SHA,
    UPSTREAM_VERSION,
    UpdaterFixture,
    make_package_text,
)


class UpdateSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="spotify-adblock-safety-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def fixture(
        self,
        *,
        package_text: str | None = None,
        rev: str = OLD_REV,
        version: str = "0.0.1",
    ) -> UpdaterFixture:
        return UpdaterFixture(
            self.root,
            package_text=package_text,
            rev=rev,
            version=version,
        )

    def assert_failure_unchanged(
        self,
        result: subprocess.CompletedProcess[str],
        fixture: UpdaterFixture,
    ) -> None:
        diagnostics = "stdout:\n%s\nstderr:\n%s\ncommands:\n%s" % (
            result.stdout,
            result.stderr,
            fixture.command_log(),
        )
        self.assertNotEqual(0, result.returncode, diagnostics)
        self.assertTrue(
            fixture.is_unchanged(),
            "package file changed on failure\n" + diagnostics,
        )

    def test_unchanged_upstream_sha_is_noop_without_prefetch_or_build(self) -> None:
        fixture = self.fixture(rev=UPSTREAM_SHA, version=UPSTREAM_VERSION)
        result = fixture.run()

        diagnostics = "stdout:\n%s\nstderr:\n%s" % (result.stdout, result.stderr)
        self.assertEqual(0, result.returncode, diagnostics)
        self.assertTrue(fixture.is_unchanged())

        log = fixture.command_log()
        self.assertIn("gh api repos/abba23/spotify-adblock/commits/main", log)
        self.assertNotIn("contents/Cargo.toml", log)
        self.assertNotIn("nix-prefetch-url", log)
        self.assertEqual([], fixture.build_lines(), log)

    def test_invalid_upstream_sha_fails_without_touching_package(self) -> None:
        fixture = self.fixture()
        result = fixture.run(STUB_GH_MODE="invalid_sha")

        self.assert_failure_unchanged(result, fixture)
        log = fixture.command_log()
        self.assertNotIn("contents/Cargo.toml", log)
        self.assertNotIn("nix-prefetch-url", log)
        self.assertEqual([], fixture.build_lines(), log)

    def test_invalid_upstream_version_fails_without_touching_package(self) -> None:
        invalid_toml = b'[package]\nname = "spotify-adblock"\nversion = "1.2"\n'
        invalid_toml_b64 = base64.b64encode(invalid_toml).decode()

        fixture = self.fixture()
        result = fixture.run(STUB_TOML_B64=invalid_toml_b64)

        self.assert_failure_unchanged(result, fixture)
        log = fixture.command_log()
        self.assertIn("contents/Cargo.toml", log)
        self.assertNotIn("nix-prefetch-url", log)
        self.assertEqual([], fixture.build_lines(), log)

    def test_prefetch_failure_preserves_original_file(self) -> None:
        fixture = self.fixture()
        result = fixture.run(STUB_PREFETCH_MODE="fail")

        self.assert_failure_unchanged(result, fixture)
        log = fixture.command_log()
        self.assertIn("nix-prefetch-url", log)
        self.assertEqual([], fixture.build_lines(), log)

    def test_unrelated_cargo_failure_is_not_mistaken_for_hash_mismatch(self) -> None:
        fixture = self.fixture()
        result = fixture.run(STUB_NIX_MODE="cargo_unrelated")

        self.assert_failure_unchanged(result, fixture)
        log = fixture.command_log()
        self.assertIn("cargoDeps", log)
        self.assertEqual([], fixture.final_build_lines(), log)

    def test_invalid_discovered_cargo_hash_rolls_back_original(self) -> None:
        fixture = self.fixture()
        result = fixture.run(STUB_NIX_MODE="cargo_bad_sri")

        self.assert_failure_unchanged(result, fixture)
        log = fixture.command_log()
        self.assertIn("cargoDeps", log)
        self.assertEqual([], fixture.final_build_lines(), log)

    def test_final_build_failure_rolls_back_original(self) -> None:
        fixture = self.fixture()
        result = fixture.run(STUB_NIX_MODE="final_fail")

        self.assert_failure_unchanged(result, fixture)
        log = fixture.command_log()
        self.assertTrue(
            fixture.final_build_lines(),
            "expected the final build to run before rolling back, log was:\n%s" % log,
        )

    def test_duplicate_version_field_fails_without_rewriting_package(self) -> None:
        duplicate = make_package_text().replace(
            '  version = "0.0.1";\n',
            '  version = "0.0.1";\n  version = "0.0.2";\n',
            1,
        )
        self.assertIn('  version = "0.0.2";', duplicate)

        fixture = self.fixture(package_text=duplicate)
        result = fixture.run()

        self.assert_failure_unchanged(result, fixture)
        self.assertEqual([], fixture.build_lines(), fixture.command_log())


if __name__ == "__main__":
    unittest.main()
