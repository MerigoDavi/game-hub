# Game Hub

Install and play Windows games on Linux in a few clicks. Game Hub is a GTK4 + libadwaita
app that installs, launches and uninstalls Windows games. It runs them through
[Bottles](https://usebottles.com) (Wine), but day to day you never need the terminal or the
Bottles window. Drop a game folder or a `setup.exe` on the window and press **Play**.

## Installation

### Option 1: your distro's package (recommended)

Download the file for your distro from the
[**Releases**](https://github.com/MerigoDavi/game-hub/releases/latest) page and install it.
Dependencies come along (libmanette and GameMode are pulled in as recommended).

| Distro | File | How to install |
|---|---|---|
| Ubuntu / Mint / Pop!_OS / Debian | `game-hub_X.Y.Z_all.deb` | `sudo apt install ./game-hub_*_all.deb` (or double-click the file) |
| Fedora | `game-hub-X.Y.Z-1.*.noarch.rpm` | `sudo dnf install ./game-hub-*.noarch.rpm` |
| openSUSE Tumbleweed | `game-hub-X.Y.Z-1.*.noarch.rpm` | `sudo zypper install --allow-unsigned-rpm ./game-hub-*.noarch.rpm` |
| Arch / Manjaro / EndeavourOS | `game-hub-X.Y.Z-1-any.pkg.tar.zst` | `sudo pacman -U ./game-hub-*-any.pkg.tar.zst` |

On Arch you can also build from the [`PKGBUILD`](packaging/arch/PKGBUILD): run `makepkg -si`
inside `packaging/arch/`.

Then open **Game Hub** from your app menu. The first time it shows **Set up**: click it and
it installs Bottles (Flathub), creates the **"Jogos"** bottle and opens up the
`~/Games/Instaladores` folder to it. This takes a few minutes, once.

### Option 2: from source (any distro)

1. Install the dependencies:

   | Distro | Command |
   |---|---|
   | Ubuntu / Mint / Debian | `sudo apt install python3-gi python3-yaml gir1.2-gtk-4.0 gir1.2-adw-1 flatpak libnotify-bin x11-xserver-utils gir1.2-manette-0.2 gamemode` |
   | Fedora | `sudo dnf install python3-gobject python3-pyyaml gtk4 libadwaita flatpak libnotify xrandr libmanette gamemode` |
   | Arch / Manjaro | `sudo pacman -S --needed python-gobject python-yaml gtk4 libadwaita flatpak libnotify xorg-xrandr libmanette gamemode` |
   | openSUSE | `sudo zypper install python3-gobject python3-PyYAML typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 flatpak libnotify-tools xrandr typelib-1_0-Manette-0_2 gamemode` |

2. Clone and run the installer (no root needed):

   ```bash
   git clone https://github.com/MerigoDavi/game-hub.git
   cd game-hub
   ./install.sh
   ```

   It checks the dependencies, does the same setup as the **Set up** button and adds
   **Game Hub** to your app menu. To update: `git pull` and reopen the hub.

### Supported distros

Any distro with **GTK 4.10+**, **libadwaita 1.5+**, **Python 3.10+** and **Flatpak**
(optional: **libmanette** for couch mode; **GameMode**, recommended):

- Ubuntu 24.04+, Linux Mint 22+, Pop!_OS 24.04+, Debian 13+
- Fedora 40+, Arch / Manjaro / EndeavourOS, openSUSE Tumbleweed

Ubuntu 22.04 and Debian 12 are too old (their libadwaita is 1.1/1.2).
Windows and macOS are not supported.

### What the setup does

- Installs Bottles from Flathub, if you don't have it yet.
- Creates the **"Jogos"** bottle (gaming environment), with websites blocked (some installers
  open pages on their own) and PS4/PS5 controllers seen as a standard controller.
  An existing bottle is never changed.
- Gives Bottles read-only access to `~/Games/Instaladores`.

If creating the bottle fails on a freshly installed Bottles, open Bottles once, let it finish
its first-run setup and try again.

### Package repositories

AUR (Arch), Copr (Fedora/openSUSE) and a PPA (Ubuntu) are prepared but not published yet.
For now, use the files from the Releases page. Maintainer notes: [docs/PACKAGING.md](docs/PACKAGING.md).

## Features

- Drag a game folder or installer (`setup.exe`) onto the window, or click **+**. Several at
  once go into a queue and install one by one; the queue survives closing the hub, and the
  running install can be **cancelled** (temporary copies and partial folders are cleaned up).
- Portable games (just a folder with the `.exe`) are copied; installers run unattended when
  possible (Inno Setup and similar).
- Automatic covers, app menu shortcut, monitor choice (Unity games), a **Force open** button
  for when a game hangs, and complete uninstall.
- If a game closes right after opening, the hub shows a **diagnosis** with hints from the logs.
- Playtime and "last played" per game; sort by Recent, Name or Playtime.
- Search, favorites and fixed categories (Playing, Want to play, Finished).
- Four layouts, with buttons in the header bar (Ctrl+1 to Ctrl+4): **Shelf**, **Grid** of big
  edge-to-edge covers, **Compact grid** and a Steam-like **List**.
- **Roulette**: draws a game on a spinning reel of covers, filtered by tags
  (for example, only unfinished games).
- Size of each game and total on disk, with a warning before installing without enough space.
- Available in Portuguese and English (follows the system language).

### Maximum performance

Every game runs with everything your hardware has. When preparing the bottle, the hub turns on
GameMode, the dedicated GPU (on hybrid laptops), DXVK, VKD3D, `ntsync` synchronization (when
the system has it; otherwise `fsync`) and `WINE_LARGE_ADDRESS_AWARE=1`. On an existing bottle
it only adds what is missing: nothing you turned on is turned off, and the original
`bottle.yml` is kept as `bottle.yml.gamehub.bak`. While a game runs, the hub also asks the
system for the "performance" power profile and releases it on exit. No CPU or memory limit is
ever applied.

### Game properties

In a game's menu, **Properties** tunes just that game:

- GameMode, dedicated GPU, DXVK, VKD3D and FSR;
- environment variables and command-line arguments;
- **Play offline** (the game starts without internet access);
- **Show FPS (MangoHud)**: installs the Flatpak extension if missing.

### Bottle preferences

In the main menu, **Bottle preferences** holds what applies to every game:

- **Wine version** (runner). Changing it affects every game in the bottle;
- common **Dependencies** (Visual C++, .NET, DirectX, fonts) in one click;
- **Saves backup folder** (see below);
- optional **SteamGridDB** (covers) and **Steam API** (achievements) keys;
- **Updates**: the hub checks the newest GitHub Release once a day and tells you. Can be
  turned off.

### Saves

For each game: **Export** creates a `.zip`. **Import** takes that `.zip`, a folder or loose
files (a downloaded save, or one from another PC) and puts everything in the game's save
folder. You can **restore** the previous backup. If you pick a **backup folder**, saves are
copied there every time the game closes (handy for Syncthing, Nextcloud and the like).
Deleting a game's saves on uninstall is optional.

### Covers

Replace a cover with a file (**Change cover…**) or fetch it again (**Look for the cover
again**). With a SteamGridDB key in Bottle preferences, covers come from there.

### Achievements

An **Achievements** button in the game's hero shows the count ("2/50"), a progress bar and the
picture of the latest unlock. The achievements screen has a list or a grid of pictures, a
filter (all / unlocked / locked), rarity badges from the global percentage and a button to
reveal secret descriptions. The hub notifies you the moment an achievement unlocks.

It reads the files the games or Steam emulators write (Goldberg/GSE `achievements.json` and
`steam_settings/`, CODEX/RUNE `achievements.ini`, `SteamData/user_stats.ini`). When the game
ships the full list with pictures in `steam_settings/`, the total and pictures show up right
away, offline; otherwise names, descriptions and icons come from the public Steam page (the
Steam API key is optional). It is read-only: the hub never unlocks or changes achievements.
Copies with no achievement system don't show the button.

## Tips

- **Controllers:** Xbox, PS4 and PS5 controllers (USB or Bluetooth) work as a standard
  controller in games.
- **Couch mode:** the fullscreen button (or **F11**, or **Start** on the controller) goes
  fullscreen with bigger covers. D-pad or left stick moves, **A** opens, **B** goes back.
  Needs **libmanette** (optional; the menu has **Test controller**). While a game runs, the
  controller belongs to the game only.
- **A game hangs / nothing happens on Play:** use **Force open**, which closes the running
  games and opens it again.
- **CRC / Unarc error in an installer:** in Bottles, switch the bottle's runner to a
  `sys-wine` or another Wine version and try again.

## Configuration (optional)

`~/.config/game-hub/config.json` overrides the defaults, for example:

```json
{ "bottle": "AnotherBottle" }
```

SteamGridDB and Steam keys (`steamgriddb_key`, `steam_api_key`) can go here too, but Bottle
preferences is easier. The library and covers live in `~/.local/share/game-hub/`.

## Development

```bash
python3 -m pytest -q                       # tests
make mo                                    # compile translations (needs gettext)
python3 tools/check_i18n.py                # check translations (--update refreshes the .pot)
packaging/debian/build-deb.sh              # build the .deb
make dist                                  # tarball used by the .rpm
packaging/test-packages.sh                 # install each package in a container (podman)
```

The UI's source strings are in Portuguese; `po/en.po` holds the English translation.

Pushing a `vX.Y.Z` tag builds the `.deb`, `.rpm` and Arch packages and publishes a Release
named after the matching entry in [CHANGELOG.md](CHANGELOG.md) (see
`.github/workflows/ci.yml`). For a new version, add a `## vX.Y.Z — Name` section to the
changelog and bump `pyproject.toml`, `gamehub/__init__.py`, `packaging/rpm/game-hub.spec`,
`packaging/arch/PKGBUILD`, `packaging/aur/PKGBUILD` and `debian/changelog`.

## License

MIT
