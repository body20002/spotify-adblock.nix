# Spotify Adblock In Nix

### How To Use

#### 1. Add flake to your inputs

```nix
inputs.spotify-adblock = {
  url = "github:body20002/spotify-adblock.nix";
  inputs.nixpkgs.follows = "nixpkgs";
  # inputs.systems.follows = "systems"; # optional
};
```

#### 2. HomeManager (Import & enable the module)

```nix
  imports = [
    # other imports
    inputs.spotify-adblock.homeManagerModules.${system}.spotify-adblock
  ];

  # other settings
  programs.spotify-adblock = {
    enable = true;
    package = inputs.spotify-adblock.default; # do this until it gets merged
    autostart = true;
    configFile = ./path-to-allow-and-deny-list # see: https://github.com/abba23/spotify-adblock/blob/main/config.toml
  };
```

#### 3. Nix OS (Import & enable the module)

```nix
  imports = [
    # other imports
    inputs.spotify-adblock.nixosModules.${system}.spotify-adblock
  ];

  # other settings
  programs.spotify-adblock = {
    enable = true;
    package = inputs.spotify-adblock.default; # do this until it gets merged
    configFile = ./path-to-allow-and-deny-list # see: https://github.com/abba23/spotify-adblock/blob/main/config.toml
  };
```

### Updates

The package pin is refreshed by `.github/workflows/update.yml`. The job runs
daily and can also be started manually from the Actions tab. It updates the
upstream revision, version, source hash, and cargo hash, then runs the unit
tests, the pinned ad-block rule check, and a full Nix build. Only after all
checks pass does it commit `pkgs/spotify-adblock/default.nix` to `main`.

Regular push and pull-request CI runs the same tests and build with read-only
permissions.

To update locally with Python 3.11+ (for `tomllib`), run
`python3 scripts/update.py`. `gh` must be authenticated with `gh auth login`
or `GH_TOKEN`, and `nix-prefetch-url` and `nix` must be available.

Limitations: CI verifies that the package builds and that the pinned
`config.toml` blocks the tested ad endpoints. It does not play live Spotify
audio, so it cannot confirm ad blocking in the desktop client end to end.

If you have any suggestions make an issue :)
