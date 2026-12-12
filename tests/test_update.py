"""Behavioral tests for scripts/update.py.

The tests drive the updater as a command-line program inside a throwaway
fixture repository. External programs (gh, nix, nix-prefetch-url) are stubbed
on PATH, so the assertions describe observable CLI behavior and the resulting
package file, not the updater's internal functions.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from cli_fixture import (
    CARGO_SRI,
    OLD_CARGO_SRI,
    OLD_REV,
    SOURCE_BASE32,
    SRC_SRI,
    UPSTREAM_SHA,
    UPSTREAM_VERSION,
    UpdaterFixture,
    cargo_hash,
    package_version,
    src_hash,
    src_rev,
)


class UpdateSuccessTest(unittest.TestCase):
    def test_update_success_rewrites_package_and_verifies_build(self) -> None:
        with tempfile.TemporaryDirectory(prefix="spotify-adblock-update-") as tmp:
            fixture = UpdaterFixture(Path(tmp))
            original = fixture.text()
            self.assertEqual("0.0.1", package_version(original))
            self.assertEqual(OLD_REV, src_rev(original))
            self.assertEqual(OLD_CARGO_SRI, cargo_hash(original))
            self.assertNotEqual(OLD_CARGO_SRI, CARGO_SRI)
            self.assertTrue(fixture.is_unchanged())

            result = fixture.run()

            diagnostics = "stdout:\n%s\nstderr:\n%s" % (result.stdout, result.stderr)
            self.assertEqual(0, result.returncode, diagnostics)

            updated = fixture.text()
            self.assertEqual(UPSTREAM_VERSION, package_version(updated), diagnostics)
            self.assertEqual(UPSTREAM_SHA, src_rev(updated), diagnostics)
            self.assertEqual(SRC_SRI, src_hash(updated), diagnostics)
            self.assertEqual(CARGO_SRI, cargo_hash(updated), diagnostics)
            self.assertIn('owner = "abba23";', updated)
            self.assertIn('pname = "spotify-adblock";', updated)
            self.assertIn(
                'homepage = "https://github.com/abba23/spotify-adblock";', updated
            )

            log = fixture.command_log()
            self.assertIn("gh api repos/abba23/spotify-adblock/commits/main", log)
            self.assertIn(
                "gh api repos/abba23/spotify-adblock/contents/Cargo.toml", log
            )
            self.assertIn("ref=%s" % UPSTREAM_SHA, log)
            self.assertIn(
                "nix-prefetch-url --unpack "
                "https://github.com/abba23/spotify-adblock/archive/%s.tar.gz"
                % UPSTREAM_SHA,
                log,
            )
            self.assertIn("nix hash convert", log)
            self.assertIn("--hash-algo sha256", log)
            self.assertIn("--to sri", log)
            self.assertIn(SOURCE_BASE32, log)
            self.assertIn("cargoDeps", log)
            self.assertTrue(
                fixture.final_build_lines(),
                "expected a final full nix build, log was:\n%s" % log,
            )


if __name__ == "__main__":
    unittest.main()
