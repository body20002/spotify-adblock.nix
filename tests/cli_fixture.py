"""Shared fixture and PATH stubs for scripts/update.py CLI tests.

Each fixture is a throwaway repository containing a copy of the updater and a
minimal package file. The external commands are executable stubs earlier on
PATH, so tests observe only the updater's CLI result and the resulting files.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import textwrap


REPO_ROOT = Path(__file__).resolve().parents[1]
UPDATER = REPO_ROOT / "scripts" / "update.py"

UPSTREAM_SHA = "0123456789abcdef0123456789abcdef01234567"
UPSTREAM_VERSION = "1.2.3"

# Nix base32 alphabet, padded/truncated to the 52 characters used by sha256.
NIX_BASE32_ALPHABET = "0123456789abcdfghijklmnpqrsvwxyz"
SOURCE_BASE32 = (NIX_BASE32_ALPHABET * 2)[:52]

SRC_SRI = "sha256-" + base64.b64encode(b"\x0a" * 32).decode()
CARGO_SRI = "sha256-" + base64.b64encode(b"\x0b" * 32).decode()
OLD_SRC_SRI = "sha256-" + base64.b64encode(b"\x0c" * 32).decode()
OLD_CARGO_SRI = "sha256-" + base64.b64encode(b"\x0d" * 32).decode()

CARGO_TOML = textwrap.dedent(
    """\
    [package]
    name = "spotify-adblock"
    version = "%s"
    edition = "2021"
    """
    % UPSTREAM_VERSION
)
CARGO_TOML_B64 = base64.b64encode(CARGO_TOML.encode()).decode()

PACKAGE_TEMPLATE = """\
{
  lib,
  fetchFromGitHub,
  rustPlatform,
}:
rustPlatform.buildRustPackage rec {
  pname = "spotify-adblock";
  version = "%(version)s";

  src = fetchFromGitHub {
    owner = "abba23";
    repo = pname;
    rev = "%(rev)s";
    hash = "%(src_hash)s";
  };

  cargoHash = "%(cargo_hash)s";

  meta = with lib; {
    description = "Adblocker for Spotify";
    homepage = "https://github.com/abba23/spotify-adblock";
  };
}
"""

OLD_REV = "0" * 40
CARGOHASH_PLACEHOLDER = "sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="


def make_package_text(
    *,
    version: str = "0.0.1",
    rev: str = OLD_REV,
    src_hash: str = OLD_SRC_SRI,
    cargo_hash: str = OLD_CARGO_SRI,
) -> str:
    return (
        PACKAGE_TEMPLATE.replace("%(version)s", version)
        .replace("%(rev)s", rev)
        .replace("%(src_hash)s", src_hash)
        .replace("%(cargo_hash)s", cargo_hash)
    )


def _extract(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    return match.group(1) if match else None


def package_version(text: str) -> str | None:
    return _extract(r'^\s*version\s*=\s*"([^"]+)"\s*;', text)


def _src_block(text: str) -> str | None:
    return _extract(r"src\s*=\s*fetchFromGitHub\s*\{(.*?)\}\s*;", text)


def src_rev(text: str) -> str | None:
    block = _src_block(text)
    return _extract(r'^\s*rev\s*=\s*"([^"]+)"\s*;', block) if block else None


def src_hash(text: str) -> str | None:
    block = _src_block(text)
    return _extract(r'^\s*hash\s*=\s*"([^"]+)"\s*;', block) if block else None


def cargo_hash(text: str) -> str | None:
    return _extract(r'^\s*cargoHash\s*=\s*"([^"]+)"\s*;', text)


def _write_executable(path: Path, body: str) -> None:
    path.write_text(
        "#!%s\n%s" % (sys.executable, textwrap.dedent(body)),
        encoding="utf-8",
    )
    path.chmod(0o755)


def _write_stubs(bin_dir: Path) -> None:
    """Create PATH stubs for every external command the updater may call."""

    _write_executable(
        bin_dir / "gh",
        """\
        import os
        import sys

        args = sys.argv[1:]
        with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
            log.write("gh %s\\n" % " ".join(args))

        joined = " ".join(args)
        if "commits/main" in joined:
            if os.environ.get("STUB_GH_MODE") == "invalid_sha":
                print("not-a-40-character-sha")
            else:
                print(os.environ["STUB_SHA"])
        elif "Cargo.toml" in joined:
            print(os.environ["STUB_TOML_B64"])
        else:
            print("unexpected gh arguments: %s" % joined, file=sys.stderr)
            raise SystemExit(2)
        """,
    )

    _write_executable(
        bin_dir / "nix-prefetch-url",
        """\
        import os
        import sys

        args = sys.argv[1:]
        with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
            log.write("nix-prefetch-url %s\\n" % " ".join(args))

        if os.environ.get("STUB_PREFETCH_MODE") == "fail":
            print("error: unable to download source", file=sys.stderr)
            raise SystemExit(1)
        print(os.environ["STUB_SOURCE_BASE32"])
        """,
    )

    _write_executable(
        bin_dir / "nix",
        """\
        import os
        import sys

        args = sys.argv[1:]
        with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
            log.write("nix %s\\n" % " ".join(args))

        mode = os.environ.get("STUB_NIX_MODE", "ok")

        if args[:2] == ["hash", "convert"]:
            print(os.environ["STUB_SRC_SRI"])
            raise SystemExit(0)

        if args[:1] == ["build"]:
            if any("cargoDeps" in arg for arg in args):
                state = os.path.join(
                    os.environ["STUB_STATE_DIR"], "cargo-attempts"
                )
                try:
                    with open(state, encoding="utf-8") as handle:
                        attempts = int(handle.read().strip() or "0")
                except FileNotFoundError:
                    attempts = 0
                attempts += 1
                with open(state, "w", encoding="utf-8") as handle:
                    handle.write(str(attempts))

                if attempts == 1:
                    package_path = os.path.join(
                        os.environ["STUB_REPO_ROOT"],
                        "pkgs",
                        "spotify-adblock",
                        "default.nix",
                    )
                    try:
                        with open(package_path, encoding="utf-8") as handle:
                            package_text = handle.read()
                    except OSError as exc:
                        print(
                            "error: cargoDeps placeholder guard could not read package: %s"
                            % exc,
                            file=sys.stderr,
                        )
                        raise SystemExit(3)
                    expected = 'cargoHash = "%s";' % os.environ[
                        "STUB_CARGOHASH_PLACEHOLDER"
                    ]
                    if expected not in package_text:
                        print(
                            "error: cargoDeps placeholder guard failed: package did not "
                            "contain the placeholder cargoHash",
                            file=sys.stderr,
                        )
                        raise SystemExit(3)

                if mode == "cargo_unrelated":
                    print(
                        "error: builder for '/nix/store/fake.drv' failed with exit code 1",
                        file=sys.stderr,
                    )
                    raise SystemExit(1)
                if mode == "cargo_bad_sri":
                    print(
                        "error: hash mismatch in fixed-output derivation",
                        file=sys.stderr,
                    )
                    print(
                        "  specified: %s" % os.environ["STUB_CARGOHASH_PLACEHOLDER"],
                        file=sys.stderr,
                    )
                    print("  got:       sha256-INVALID", file=sys.stderr)
                    raise SystemExit(1)
                if attempts == 1:
                    print(
                        "error: hash mismatch in fixed-output derivation",
                        file=sys.stderr,
                    )
                    print(
                        "  specified: %s" % os.environ["STUB_CARGOHASH_PLACEHOLDER"],
                        file=sys.stderr,
                    )
                    print(
                        "  got:       %s" % os.environ["STUB_CARGO_SRI"],
                        file=sys.stderr,
                    )
                    raise SystemExit(1)
                raise SystemExit(0)

            if mode == "final_fail":
                print("error: final package build failed", file=sys.stderr)
                raise SystemExit(1)
            raise SystemExit(0)

        print("unexpected nix arguments: %s" % " ".join(args), file=sys.stderr)
        raise SystemExit(2)
        """,
    )


class UpdaterFixture:
    """A temp repository plus stubbed external commands."""

    def __init__(
        self,
        root: Path,
        *,
        package_text: str | None = None,
        rev: str = OLD_REV,
        version: str = "0.0.1",
    ) -> None:
        self.root = root
        self.repo = root / "repo"
        (self.repo / "scripts").mkdir(parents=True)
        (self.repo / "pkgs" / "spotify-adblock").mkdir(parents=True)
        shutil.copy2(UPDATER, self.repo / "scripts" / "update.py")

        self.package_file = self.repo / "pkgs" / "spotify-adblock" / "default.nix"
        text = (
            package_text
            if package_text is not None
            else make_package_text(rev=rev, version=version)
        )
        self.original_bytes = text.encode()
        self.package_file.write_text(text, encoding="utf-8")

        self.bin_dir = root / "bin"
        self.bin_dir.mkdir()
        self.state_dir = root / "state"
        self.state_dir.mkdir()
        self.log_path = root / "stub.log"
        _write_stubs(self.bin_dir)

        python = shutil.which("python3")
        if python is None:
            raise RuntimeError("python3 is required to run the updater")
        self.python = python

        env = os.environ.copy()
        env["PATH"] = str(self.bin_dir) + os.pathsep + env.get("PATH", os.defpath)
        env.update(
            {
                "STUB_LOG": str(self.log_path),
                "STUB_STATE_DIR": str(self.state_dir),
                "STUB_REPO_ROOT": str(self.repo),
                "STUB_SHA": UPSTREAM_SHA,
                "STUB_TOML_B64": CARGO_TOML_B64,
                "STUB_SOURCE_BASE32": SOURCE_BASE32,
                "STUB_SRC_SRI": SRC_SRI,
                "STUB_CARGO_SRI": CARGO_SRI,
                "STUB_CARGOHASH_PLACEHOLDER": CARGOHASH_PLACEHOLDER,
            }
        )
        self.base_env = env

    def run(
        self, *, timeout: int = 60, **env_overrides: str
    ) -> subprocess.CompletedProcess[str]:
        env = dict(self.base_env)
        env.update(env_overrides)
        return subprocess.run(
            [self.python, "scripts/update.py"],
            cwd=self.repo,
            env=env,
            text=True,
            capture_output=True,
            timeout=timeout,
        )

    def text(self) -> str:
        return self.package_file.read_text(encoding="utf-8")

    def is_unchanged(self) -> bool:
        return self.package_file.read_bytes() == self.original_bytes

    def command_log(self) -> str:
        if not self.log_path.exists():
            return ""
        return self.log_path.read_text(encoding="utf-8")

    def build_lines(self) -> list[str]:
        return [
            line
            for line in self.command_log().splitlines()
            if line.startswith("nix build")
        ]

    def final_build_lines(self) -> list[str]:
        return [line for line in self.build_lines() if "cargoDeps" not in line]
