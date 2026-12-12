#!/usr/bin/env python3
"""Check the pinned upstream config.toml for required ad-blocking rules.

This is an external package-configuration regression check. It reads the pin
from the local package expression, downloads config.toml from raw GitHub at
that exact revision, and applies the denylist regexes with Python's ``re``.

It does not run the Rust library, does not query the Nix store, and does not
claim full integration coverage. It only verifies that the packaged upstream
configuration blocks regional and legacy ad endpoints, blocks gabo tracking,
and leaves the playplay music-key endpoint alone.

Run with no arguments:

    python3 tests/check_rules.py
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import tomllib
import urllib.request


REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_FILE = REPO_ROOT / "pkgs" / "spotify-adblock" / "default.nix"

OWNER = "abba23"
REPO = "spotify-adblock"

BLOCK_CASES = [
    ("regional ads", "https://gew1-spclient.spotify.com/ads/v3/ads"),
    ("regional ad-logic", "https://gew1-spclient.spotify.com/ad-logic/v1/decision"),
    ("legacy ads", "https://spclient.wg.spotify.com/ads/v3/ads"),
    ("legacy ad-logic", "https://spclient.wg.spotify.com/ad-logic/v1/decision"),
    (
        "gabo tracking",
        "https://spclient.wg.spotify.com/gabo-receiver-service/v3/events",
    ),
]

ALLOW_CASES = [
    (
        "legacy playplay music key",
        "https://spclient.wg.spotify.com/playplay/v1/key/0123456789abcdef",
    ),
    (
        "regional playplay music key",
        "https://gew1-spclient.spotify.com/playplay/v1/key/0123456789abcdef",
    ),
]


def read_pinned_revision(package_text: str) -> str:
    src_block = re.search(
        r"src\s*=\s*fetchFromGitHub\s*\{(?P<body>.*?)\}",
        package_text,
        re.DOTALL,
    )
    if src_block is None:
        raise SystemExit("FAIL: could not find src = fetchFromGitHub { ... } in %s" % PACKAGE_FILE)

    rev = re.search(r'\brev\s*=\s*"([0-9a-fA-F]{40})"', src_block.group("body"))
    if rev is None:
        raise SystemExit("FAIL: could not find a 40-character rev in %s" % PACKAGE_FILE)

    return rev.group(1).lower()


def fetch_config(rev: str) -> tuple[str, str]:
    url = "https://raw.githubusercontent.com/%s/%s/%s/config.toml" % (
        OWNER,
        REPO,
        rev,
    )
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "spotify-adblock-nix-rule-check/1"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8"), url


def compile_rules(config_text: str) -> list[re.Pattern[str]]:
    config = tomllib.loads(config_text)
    denylist = config.get("denylist")
    if not isinstance(denylist, list) or not denylist:
        raise SystemExit("FAIL: config.toml has no non-empty denylist")

    patterns: list[re.Pattern[str]] = []
    for index, entry in enumerate(denylist):
        if not isinstance(entry, str):
            raise SystemExit("FAIL: denylist entry %d is not a string" % index)
        try:
            patterns.append(re.compile(entry))
        except re.error as error:
            raise SystemExit(
                "FAIL: denylist entry %d is not a Python-compatible regex: %s (%s)"
                % (index, entry, error)
            ) from error
    return patterns


def matching_rules(patterns: list[re.Pattern[str]], url: str) -> list[str]:
    return [pattern.pattern for pattern in patterns if pattern.search(url)]


def main() -> int:
    package_text = PACKAGE_FILE.read_text(encoding="utf-8")
    rev = read_pinned_revision(package_text)
    config_text, config_url = fetch_config(rev)
    patterns = compile_rules(config_text)

    failures = 0
    print("scope:    config.toml denylist regex checks only (not full Rust integration)")
    print("revision: %s" % rev)
    print("config:   %s" % config_url)
    print("denylist: %d rule(s)" % len(patterns))

    for label, url in BLOCK_CASES:
        matches = matching_rules(patterns, url)
        if matches:
            print("PASS BLOCK %-20s %s" % (label, url))
        else:
            failures += 1
            print("FAIL BLOCK %-20s %s (no denylist rule matched)" % (label, url))

    for label, url in ALLOW_CASES:
        matches = matching_rules(patterns, url)
        if matches:
            failures += 1
            print(
                "FAIL ALLOW %-20s %s (matched: %s)"
                % (label, url, " | ".join(matches))
            )
        else:
            print("PASS ALLOW %-20s %s" % (label, url))

    total = len(BLOCK_CASES) + len(ALLOW_CASES)
    if failures:
        print("\n%d of %d checks failed" % (failures, total))
        return 1

    print("\nAll %d checks passed" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
