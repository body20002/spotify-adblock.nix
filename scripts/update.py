#!/usr/bin/env python3
"""Update the packaged upstream revision."""

from __future__ import annotations

import base64
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_FILE = ROOT / "pkgs" / "spotify-adblock" / "default.nix"
UPSTREAM = "abba23/spotify-adblock"
CARGO_HASH_PLACEHOLDER = "sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
VERSION_RE = re.compile(
    r"^[0-9]+\.[0-9]+\.[0-9]+"
    r"(?:-[0-9A-Za-z.-]+)?"
    r"(?:\+[0-9A-Za-z.-]+)?$"
)
SRI_RE = re.compile(r"^sha256-[A-Za-z0-9+/]{43}=$")
BASE32_RE = re.compile(r"^[0-9abcdfghijklmnpqrsvwxyz]{52}$")

VERSION_PATTERN = r'^([ \t]*version[ \t]*=[ \t]*")[^"]*(")'
REV_PATTERN = r'^([ \t]*rev[ \t]*=[ \t]*")[^"]*(")'
SRC_HASH_PATTERN = r'^([ \t]*hash[ \t]*=[ \t]*")[^"]*(")'
CARGO_HASH_PATTERN = r'^([ \t]*cargoHash[ \t]*=[ \t]*")[^"]*(")'

REV_EXTRACT = r'^[ \t]*rev[ \t]*=[ \t]*"([^"]+)"[ \t]*;'


class UpdateError(RuntimeError):
    """A recoverable updater failure."""


def fail(message: str) -> None:
    raise UpdateError(message)


def invoke(args: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        fail(f"could not run {args[0]}: {exc}")


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    result = invoke(args)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        suffix = f": {detail}" if detail else ""
        fail(
            f"{' '.join(args)} exited with status {result.returncode}{suffix}"
        )
    return result


def extract_once(text: str, pattern: str, field: str) -> str:
    matches = re.findall(pattern, text, flags=re.MULTILINE)
    if len(matches) != 1:
        fail(f"expected exactly one {field} assignment, found {len(matches)}")
    return matches[0]


def replace_once(text: str, pattern: str, value: str, field: str) -> str:
    updated, count = re.subn(
        pattern,
        lambda match: match.group(1) + value + match.group(2),
        text,
        flags=re.MULTILINE,
    )
    if count != 1:
        fail(f"expected exactly one {field} assignment, found {count}")
    return updated


def upstream_sha() -> str:
    result = run(
        [
            "gh",
            "api",
            f"repos/{UPSTREAM}/commits/main",
            "--jq",
            ".sha",
        ]
    )
    sha = result.stdout.strip()
    if not SHA_RE.fullmatch(sha):
        fail(f"upstream commit is not a 40-character SHA: {sha!r}")
    return sha


def upstream_version(sha: str) -> str:
    result = run(
        [
            "gh",
            "api",
            f"repos/{UPSTREAM}/contents/Cargo.toml?ref={sha}",
            "--jq",
            ".content",
        ]
    )
    encoded = "".join(result.stdout.split())
    try:
        cargo_toml = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        fail(f"could not decode Cargo.toml from GitHub: {exc}")

    try:
        cargo = tomllib.loads(cargo_toml.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        fail(f"could not parse Cargo.toml from GitHub: {exc}")

    package = cargo.get("package")
    version = package.get("version") if isinstance(package, dict) else None
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        fail(f"upstream Cargo.toml has an unsafe version: {version!r}")
    return version


def source_sri(sha: str) -> str:
    prefetch = run(
        [
            "nix-prefetch-url",
            "--unpack",
            f"https://github.com/{UPSTREAM}/archive/{sha}.tar.gz",
        ]
    )
    hashes = [
        line.strip()
        for line in prefetch.stdout.splitlines()
        if BASE32_RE.fullmatch(line.strip())
    ]
    if not hashes:
        fail("nix-prefetch-url did not return a sha256 base32 hash")
    base32 = hashes[-1]

    converted = run(
        ["nix", "hash", "convert", "--hash-algo", "sha256", "--to", "sri", base32]
    )
    lines = [line.strip() for line in converted.stdout.splitlines() if line.strip()]
    sri = lines[-1] if lines else ""
    if not SRI_RE.fullmatch(sri):
        fail(f"nix hash convert returned an invalid SRI hash: {sri!r}")
    return sri


def cargo_sri(result: subprocess.CompletedProcess[str]) -> str:
    output = (result.stderr or "") + "\n" + (result.stdout or "")
    if "hash mismatch" not in output.lower():
        fail(
            "cargoDeps build failed without the expected cargoHash mismatch"
        )

    specified = re.findall(r"specified:\s*['\"]?(sha256-[A-Za-z0-9+/=]+)", output)
    got = re.findall(r"got:\s*['\"]?(sha256-[A-Za-z0-9+/=]+)", output)
    if len(specified) != 1 or len(got) != 1:
        fail("cargoDeps build did not report one unambiguous cargoHash mismatch")
    if specified[0] != CARGO_HASH_PLACEHOLDER:
        fail("cargoDeps build reported a mismatch for an unexpected hash")
    if not SRI_RE.fullmatch(got[0]) or got[0] == CARGO_HASH_PLACEHOLDER:
        fail(f"cargoDeps build reported an invalid SRI hash: {got[0]!r}")
    return got[0]


def update() -> None:
    original = PACKAGE_FILE.read_text(encoding="utf-8")
    modified = False
    succeeded = False
    try:
        current_rev = extract_once(original, REV_EXTRACT, "rev")
        sha = upstream_sha()
        if sha == current_rev:
            print(f"spotify-adblock is already at {sha}")
            succeeded = True
            return

        version = upstream_version(sha)
        src_sri = source_sri(sha)

        updated = replace_once(original, VERSION_PATTERN, version, "version")
        updated = replace_once(updated, REV_PATTERN, sha, "rev")
        updated = replace_once(updated, SRC_HASH_PATTERN, src_sri, "hash")
        updated = replace_once(
            updated,
            CARGO_HASH_PATTERN,
            CARGO_HASH_PLACEHOLDER,
            "cargoHash",
        )

        PACKAGE_FILE.write_text(updated, encoding="utf-8")
        modified = True

        cargo_build = invoke(["nix", "build", "--no-link", ".#default.cargoDeps"])
        if cargo_build.returncode == 0:
            fail(
                "cargoDeps build unexpectedly succeeded with a placeholder cargoHash"
            )
        cargo_hash = cargo_sri(cargo_build)

        updated = replace_once(
            updated, CARGO_HASH_PATTERN, cargo_hash, "cargoHash"
        )
        PACKAGE_FILE.write_text(updated, encoding="utf-8")

        run(["nix", "build", "--no-link", ".#default"])
        succeeded = True
        print(f"Updated spotify-adblock to {version} ({sha})")
    finally:
        if not succeeded and modified:
            PACKAGE_FILE.write_text(original, encoding="utf-8")


def main() -> int:
    try:
        update()
    except UpdateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
