# Changelog

Each release has a name. The release workflow titles the GitHub Release
"Game Hub vX.Y.Z — Name" and uses the matching section below as its notes.

## v0.3.0 — Spin the Wheel

- Four library layouts with header buttons (Ctrl+1 to Ctrl+4): Shelf, Grid (big
  edge-to-edge covers, details on hover), Compact grid and a Steam-like List.
- Roulette: draw a game on a spinning reel of covers, filtered by tags
  (only / not / any: favorites, playing, want to play, finished, no category, never played).
- Achievements button in the hero with count, progress bar and the latest unlock's picture.
- New achievements screen: list or grid of pictures, unlocked/locked filter, rarity badges,
  reveal secret descriptions.
- Achievements in more games: full lists and pictures from `steam_settings/` (also next to
  `steam_api` DLLs in subfolders), `SteamData/user_stats.ini`, missing totals fetched from
  Steam in the background; DRM-free copies no longer show an empty button.
- Sort and random pick get their own header buttons.
- Faster: covers decoded once and cached, search hides cards instead of rebuilding them,
  achievement scans debounced, the hero's slow zoom pauses while a game runs.

## v0.2.0 — Full Power

- Maximum performance by default: GameMode, dedicated GPU, DXVK, VKD3D, ntsync/fsync,
  large address aware, "performance" power profile while playing. No CPU/RAM limits.
- Per-game Properties (FSR, env vars, arguments, play offline, MangoHud) and Bottle
  preferences (Wine version, dependencies, keys, updates).
- Saves: export, import (zip, folder or loose files), restore, automatic backup folder.
- Custom covers and SteamGridDB.
- Disk usage per game and a low-space warning before installing.
- Couch mode with controller navigation, and a controller test.
- Steam-style achievements read from Goldberg/GSE and CODEX/RUNE files, with unlock
  notifications.
- Update check against GitHub Releases.
- English translation.
- AUR, Copr and PPA packaging prepared.

## v0.1.1 — Respawn

- CI fix so the release packages build (PyYAML in the test job).

## v0.1.0 — First Boot

- Drag a game folder or installer onto the window: portable games are copied, installers
  run unattended when possible, all inside a Bottles bottle.
- Install queue that survives restarts, cancellable installs, complete uninstall.
- Force open for hung games, monitor choice for Unity games, diagnosis when a game
  closes right away.
- Automatic covers, playtime, favorites, categories and search.
- Packages for Debian/Ubuntu, Fedora/openSUSE and Arch; first-run Bottles setup.
