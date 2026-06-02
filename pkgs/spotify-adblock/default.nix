{
  lib,
  fetchFromGitHub,
  rustPlatform,
  makeDesktopItem,
  spotify,
  makeWrapper,
}:
rustPlatform.buildRustPackage rec {
  nativeBuildInputs = [makeWrapper];
  pname = "spotify-adblock";
  version = "1.0.3";

  src = fetchFromGitHub {
    owner = "abba23";
    repo = pname;
    rev = "813d3451c53126bf1941baaf8dd37f1152c3f412";
    hash = "sha256-nwiX2wCZBKRTNPhmrurWQWISQdxgomdNwcIKG2kSQsE=";
  };

  cargoHash = "sha256-oGpe+kBf6kBboyx/YfbQBt1vvjtXd1n2pOH6FNcbF8M=";

  meta = with lib; {
    description = "Adblocker for Spotify";
    homepage = "https://github.com/abba23/spotify-adblock";
    license = licenses.gpl3;
    maintainers = with lib.maintainers; [body20002];
  };

  desktopItem = makeDesktopItem {
    name = pname;
    desktopName = "Spotify (adblock)";
    genericName = "Music Player";
    icon = "spotify-client";
    exec = "env LD_PRELOAD=@out@/lib/libspotifyadblock.so ${spotify}/bin/spotify %U";
    tryExec = "${spotify}/bin/spotify";
    terminal = false;
    categories = ["Audio" "Music" "Player" "AudioVideo"];
    startupWMClass = "spotify";
  };

  postInstall = ''
    echo "Installing desktop item..."
    mkdir -p $out/share/applications
    cp ${desktopItem}/share/applications/* $out/share/applications
    substituteAllInPlace $out/share/applications/*
    echo "Copying default config.toml"
    mkdir -p $out/etc/spotify-adblock
    cp ${src}/config.toml $out/etc/spotify-adblock
    echo "Creating wrapper script for nix run..."
    makeWrapper ${spotify}/bin/spotify $out/bin/spotify-adblock \
      --set LD_PRELOAD $out/lib/libspotifyadblock.so \
      --add-flags "%U"
  '';
}
