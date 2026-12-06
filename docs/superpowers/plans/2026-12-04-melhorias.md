# Game Hub v0.2 — Melhorias Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship items 1–19 of the improvement list plus "máximo do hardware por padrão" in Game Hub.

**Architecture:** Pure logic goes in `gamehub/core/*` (tested with pytest, no GTK, no network);
GTK code in `gamehub/ui/*` stays thin and calls core. Per-game options live in the library
(`Game.settings`) and are mirrored into the Bottles program entry in `bottle.yml`, which
`bottles-cli run -p` already honors. Launching goes through one function (`core/session.py`)
used by both the window and the desktop-shortcut launcher, so playtime, power profile and
offline mode work from both.

**Tech Stack:** Python ≥3.10, PyGObject, GTK 4.10+, libadwaita 1.5, PyYAML, Bottles Flatpak
(`bottles-cli`), optional libmanette 0.2 (gamepad), gettext.

**Spec:** `docs/superpowers/specs/2026-12-04-melhorias-design.md`

## Global Constraints

- Python 3.10 floor: no `match`-only idioms required, no 3.11+ stdlib (`tomllib`, `ExceptionGroup`).
- libadwaita API ≤ 1.5 only (OK: `Adw.PreferencesDialog`, `Adw.AlertDialog`, `Adw.Dialog`, `Adw.SwitchRow`, `Adw.ComboRow`, `Adw.EntryRow`). Forbidden: `Adw.Spinner`, `Adw.ToggleGroup`, `Adw.WrapBox`, `Adw.BottomSheet`.
- No new mandatory dependency. libmanette is optional: import guarded, feature hidden when missing.
- Tests never touch the network, the real bottle, `~`, or D-Bus: inject runners/fetchers, use the `cfg` fixture (`tests/conftest.py`).
- UI copy in pt-BR, short, plain, no jargon or exclamation spam ("sem cara de IA"); every new string wrapped in `_()` once Task 19 lands (earlier tasks: plain strings, Task 19 wraps them).
- Never disable or remove anything in an existing bottle; bottle changes are additive and backed up (`bottle.yml.gamehub.bak`) and written atomically (tmp + `os.replace`).
- Never limit CPU/RAM (no cgroups, no `systemd-run -p MemoryMax`).
- Run tests with `python3 -m pytest -q`; all must pass before each commit.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- `docs/superpowers/` is gitignored: use `git add -f` for files there.

## Review Focus

1. The desktop-shortcut launcher and the open window both write `library.json` at the same time (playtime from one, favorite toggle from the other) → no update may be lost. Owner: Task 1 (`test_update_game_concurrent_writers_lose_nothing`).
2. A `library.json` / `queue.json` written by v0.1 (no new fields) or hand-edited with wrong types loads with defaults, never crashes. Owner: Task 1 (`test_old_library_gets_default_settings`), Task 7 (`test_queue_load_skips_bad_items`).
3. `bottle.yml` missing, unreadable or edited by the Bottles GUI meanwhile → hub writes never corrupt it and never drop keys it doesn't know. Owner: Task 4 (`test_set_program_options_keeps_unknown_keys`).
4. Optional pieces missing (libmanette, PowerProfiles D-Bus, MangoHud extension, `.mo` file, no network for update check) → app starts and the rest works; feature hidden or silently skipped. Owners: Task 2 (`test_power_hold_without_service_is_noop`), Task 16, Task 17 (`test_check_offline_returns_none`), Task 19 (`test_missing_translation_falls_back_to_portuguese`).
5. Cancel pressed at any moment of an install (during staging copy, during installer, right as it finishes) → no half game left in the library, staged copy removed, user's original files untouched. Owner: Task 8 (`test_cancel_during_copy_cleans_up`, `test_cancel_never_touches_source`).

---

### Task 1: Library model — settings, playtime, favorites, safe concurrent updates

**Files:**
- Modify: `gamehub/core/library.py`
- Test: `tests/test_library.py`

**Interfaces:**
- Produces:
  - `@dataclass GameSettings`: `gamemode: bool = True`, `discrete_gpu: bool = True`, `dxvk: bool = True`, `vkd3d: bool = True`, `fsr: bool = False`, `mangohud: bool = False`, `offline: bool = False`, `env: dict[str, str] = {}`, `args: str = ""`.
  - New `Game` fields: `settings: GameSettings`, `playtime_s: int = 0`, `favorite: bool = False`, `category: str | None = None` (one of `CATEGORIES = ("jogando", "quero-jogar", "terminados")`).
  - `Library.update_game(game_id: str, fn: Callable[[Game], None]) -> Game | None` — under an exclusive `fcntl.flock` on `library.json.lock`: reload from disk, apply `fn` to that game, save; also refreshes `self`'s in-memory copy. Returns the updated game or `None` if missing.
  - `Library.add_playtime(game_id: str, seconds: int, ended: datetime) -> None` — via `update_game`; adds seconds and sets `last_played`.
  - `Library.save()` also takes the lock.

- [ ] **Step 1: Write failing tests**
  - `test_old_library_gets_default_settings`: write a v0.1 JSON game dict (no `settings`/`playtime_s`) → `load()` → `g.settings == GameSettings()`, `g.playtime_s == 0`, `g.favorite is False`.
  - `test_settings_roundtrip`: settings with `env={"DXVK_HUD": "fps"}`, `offline=True` survive save/load.
  - `test_bad_settings_types_fall_back`: `"settings": "lixo"` and `"settings": {"gamemode": "x", "nope": 1}` → defaults for bad/unknown keys, game still loads.
  - `test_unknown_category_becomes_none`.
  - `test_update_game_concurrent_writers_lose_nothing`: two `Library` objects on the same file; A `update_game(id, favorite=True)`, B (stale in memory) `add_playtime(id, 60, now)` → reload: `favorite is True and playtime_s == 60`.
- [ ] **Step 2:** `python3 -m pytest tests/test_library.py -q` → FAIL.
- [ ] **Step 3:** Implement. `_game_from` builds `GameSettings` field by field, keeping a value only when its type matches the default's type (`env` must be `dict[str,str]`).
- [ ] **Step 4:** Tests pass (full suite).
- [ ] **Step 5:** Commit `feat(library): per-game settings, playtime, favorites; locked updates`.

### Task 2: Max-performance profile — bottle params and power profile hold

**Files:**
- Create: `gamehub/core/perf.py`, `gamehub/core/power.py`
- Modify: `gamehub/core/bottles.py`, `gamehub/setup.sh`, `gamehub/ui/window.py` (startup hook)
- Test: `tests/test_perf.py`, `tests/test_power.py`

**Interfaces:**
- Consumes: `Bottles` (`gamehub/core/bottles.py`).
- Produces:
  - `perf.wanted_params(has_ntsync: bool) -> dict[str, object]` → `{"gamemode": True, "discrete_gpu": True, "dxvk": True, "vkd3d": True, "sync": "ntsync" if has_ntsync else "fsync"}`.
  - `perf.WANTED_ENV = {"WINE_LARGE_ADDRESS_AWARE": "1"}`.
  - `perf.missing(bottle_data: dict, has_ntsync: bool) -> tuple[dict, dict]` — (params, env) not yet set. Rules: a bool param counts as missing only if currently `False`/absent; `sync` is missing only if currently `"wine"` or absent (never downgrade `ntsync`→`fsync`); env missing only if key absent.
  - `perf.apply(bottles: Bottles, has_ntsync: bool | None = None) -> bool` — computes `missing` from `bottles.bottle_data()`, calls `bottles.edit_params` / `bottles.add_env`; returns True if it changed anything. `has_ntsync=None` → `Path("/dev/ntsync").exists()`.
  - `python3 -m gamehub.core.perf` CLI: applies to the configured bottle, prints one line, exit 0 (used by `setup.sh`).
  - `Bottles.bottle_data() -> dict` (public alias of `_load`), `Bottles.edit_params(params: dict) -> None` (`bottles-cli edit -b B --params k:v` per key; bools as `true`/`false`), `Bottles.add_env(key: str, value: str) -> None` (`--env-var K=V`). Raise `BottlesError` on non-zero exit.
  - `power.PowerHold(bus_get=..., reason="Jogo aberto")` context manager: `__enter__` calls `HoldProfile("performance", reason, "io.github.gamehub")` on `org.freedesktop.UPower.PowerProfiles` (`/org/freedesktop/UPower/PowerProfiles`), falling back to `net.hadess.PowerProfiles` (`/net/hadess/PowerProfiles`); `__exit__` calls `ReleaseProfile(cookie)`. Any GLib/D-Bus error → no-op. `bus_get` injectable (default `Gio.bus_get_sync(Gio.BusType.SYSTEM)`).
- [ ] **Step 1: Failing tests**
  - `test_wanted_params_ntsync_and_fsync`.
  - `test_missing_never_downgrades`: data `{"Parameters": {"sync": "ntsync", "gamemode": True}}` → params lacks `sync` and `gamemode`.
  - `test_missing_respects_existing_env`: `{"Environment_Variables": {"WINE_LARGE_ADDRESS_AWARE": "0"}}` → env empty (user's choice kept).
  - `test_apply_calls_cli_per_key`: fake runner records argv; expects `["edit","-b","Jogos","--params","gamemode:true"]` etc.; second call after data updated → returns False.
  - `test_power_hold_releases_cookie`: fake bus returns cookie 7 → `ReleaseProfile(7)` called on exit.
  - `test_power_hold_without_service_is_noop`: fake bus raises `GLib.Error` → no exception.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Window: after the startup import finishes (`_after_import`), run `perf.apply` in a thread once; if it changed something and `lib.meta.get("perf_applied")` is falsy, toast "Garrafa ajustada para desempenho máximo" and set the meta flag. `setup.sh`: after bottle creation (and also when it already exists), run `PYTHONPATH="$(dirname "$0")/.." python3 -m gamehub.core.perf || warn "..."`.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat(perf): max-performance bottle defaults and power profile hold`.

### Task 3: One launch path — session with playtime, power hold, offline

**Files:**
- Create: `gamehub/core/session.py`
- Modify: `gamehub/core/bottles.py`, `gamehub/launch.py`, `gamehub/ui/runner.py`
- Test: `tests/test_session.py`, `tests/test_launch.py`

**Interfaces:**
- Consumes: `Library.add_playtime` (T1), `PowerHold` (T2), `monitor.launch_args`.
- Produces:
  - `Bottles.run_argv(program_name, extra_args=(), *, offline: bool = False)` — offline inserts `--unshare=network` right after `flatpak run` (i.e. `["flatpak","run","--unshare=network","--command=bottles-cli", ...]`).
  - `session.launch_argv(game: Game, bottles: Bottles) -> list[str]` — `run_argv(game.program_name, launch_args(game), offline=game.settings.offline)`.
  - `session.play(game: Game, *, cfg: Config, bottles: Bottles, popen=..., clock=time.monotonic, now=datetime.now, power=PowerHold) -> SessionResult` with `@dataclass SessionResult: seconds: int; returncode: int; quick_exit: bool` (`quick_exit = seconds < 15`). Spawns via `bottles._spawn`-style logging (log file `data_dir/logs/<slug>.log`), waits, then `Library(cfg.library_file).add_playtime(game.id, seconds, now())`.
  - `launch.main` no longer `execvp`s: it calls `session.play` (keyword `play=` injectable replacing `execvp`), notifies "X fechou logo depois de abrir. Abra o Game Hub para ver o diagnóstico." when `quick_exit`.
  - `GameRunner._work` calls `session.play`; `on_finished(game_id, result: SessionResult | None, error)` callback replaces the error-only one (window uses it in Tasks 10–11).
- [ ] **Step 1: Failing tests**
  - `test_offline_argv_unshares_network`, `test_online_argv_unchanged` (exact lists).
  - `test_play_records_playtime`: fake popen whose `wait()` advances fake clock 125 s → library `playtime_s == 125`, `last_played` set, `quick_exit False`.
  - `test_play_quick_exit_flag`: 3 s → `quick_exit True`, playtime still added.
  - `test_play_holds_power_while_running`: fake PowerHold records enter/exit around `wait()`.
  - Update `tests/test_launch.py` to inject `play=` instead of `execvp`; existing force/running tests keep their assertions.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass. **Step 5:** Commit `feat(session): single launch path with playtime, power hold, offline`.

### Task 4: Per-game options mirrored into Bottles

**Files:**
- Create: `gamehub/core/gamesettings.py`
- Modify: `gamehub/core/bottles.py`, `gamehub/core/install.py` (apply on finish)
- Test: `tests/test_gamesettings.py`, `tests/test_bottles.py`

**Interfaces:**
- Produces:
  - `gamesettings.program_options(s: GameSettings) -> dict` → keys exactly `gamemode, discrete_gpu, dxvk, vkd3d, fsr, environment, arguments, arguments_enabled`; `environment` = `s.env` plus `MANGOHUD=1` when `s.mangohud`; `arguments_enabled = bool(s.args.strip())`.
  - `gamesettings.parse_env(text: str) -> dict[str,str]` — one `KEY=VALUE` per line, ignores blanks/`#`, raises `ValueError("Linha inválida: …")` on a line without `=` or with invalid key (`^[A-Za-z_][A-Za-z0-9_]*$`).
  - `Bottles.set_program_options(name: str, opts: dict) -> bool` — updates the `External_Programs` entry whose `name` matches; merges keys (keeps every other key), backup + atomic write (factor the write out of `remove_program` into `_write(data)`). Returns False if program not found.
  - `install._finish_install` calls `set_program_options(game.program_name, program_options(game.settings))` after `add_program` (failure → warning only).
- [ ] **Step 1: Failing tests**: `test_program_options_mapping`, `test_mangohud_adds_env`, `test_parse_env_valid_and_invalid`, `test_set_program_options_keeps_unknown_keys` (entry with `pre_script`, `id` kept), `test_set_program_options_missing_program_false`, `test_set_program_options_backup_written`.
- [ ] **Step 2–4:** fail → implement → pass. **Step 5:** Commit `feat: per-game Bottles program options`.

### Task 5: "Propriedades" dialog (items 6, 7, 8)

**Files:**
- Create: `gamehub/ui/properties_dialog.py`, `gamehub/core/mangohud.py`
- Modify: `gamehub/ui/shelf.py` (menu item "Propriedades"), `gamehub/ui/window.py`, `gamehub/setup.sh` (nothing else)
- Test: `tests/test_mangohud.py`

**Interfaces:**
- Consumes: T1 `GameSettings`, T4 `program_options`, `parse_env`, `set_program_options`.
- Produces:
  - `mangohud.extension_ref(runtime_branch: str) -> str` → `"org.freedesktop.Platform.VulkanLayer.MangoHud//<branch>"`.
  - `mangohud.runtime_branch(flatpak_info_output: str) -> str | None` — parses `Runtime: org.gnome.Platform/x86_64/48` line of `flatpak info com.usebottles.bottles`, returns the freedesktop branch mapping: GNOME 47→`24.08`, 48→`24.08`, 49→`25.08`; unknown → `None`. Keep the table in one dict `GNOME_TO_FDO`.
  - `mangohud.installed(flatpak_list_output: str, branch: str) -> bool`.
  - `PropertiesDialog(game, on_save: Callable[[GameSettings], None])` — `Adw.PreferencesDialog` with groups: **Desempenho** (switches: Modo jogo, GPU dedicada, DXVK, VKD3D, FSR), **Tela** (MangoHud switch; when extension missing the row shows "Instalar MangoHud" button that runs `flatpak install --user -y flathub <ref>` in a thread), **Internet** (switch "Jogar offline"), **Avançado** (EntryRow "Argumentos", multi-line `Gtk.TextView` "Variáveis de ambiente", inline error label from `parse_env`).
  - Window `open_properties(game_id)`: on save → `lib.update_game(id, set settings)` then `bottles.set_program_options(...)` in a thread; toast on failure. Refuses while the game is running ("Feche o jogo para mudar as propriedades").
- [ ] **Step 1:** Failing tests for the three `mangohud` functions (sample outputs as test constants).
- [ ] **Step 2–4.** Then manual check: run `scratchpad`-style screenshot (NON_UNIQUE app, fake home) of the dialog and inspect it.
- [ ] **Step 5:** Commit `feat(ui): per-game Propriedades dialog`.

### Task 6: "Preferências da garrafa" — Wine version and dependencies (items 5, 9)

**Files:**
- Create: `gamehub/core/components.py`, `gamehub/bottles_deps.py`, `gamehub/ui/bottle_dialog.py`
- Modify: `gamehub/core/bottles.py`, `gamehub/ui/app.py` (menu entry), `gamehub/ui/window.py`
- Test: `tests/test_components.py`

**Interfaces:**
- Produces:
  - `Bottles.list_runners() -> list[str]` (parse `bottles-cli list components -f category:runners`; verify the exact output format against the real CLI first and paste a sample into the test), `Bottles.current_runner() -> str` (`bottle_data()["Runner"]`), `Bottles.set_runner(name: str) -> None` (`edit -b B --runner name`).
  - `components.COMMON_DEPS = [("vcredist2019", "Visual C++ 2015–2022"), ("dotnet48", ".NET Framework 4.8"), ("d3dx9", "DirectX 9 (d3dx9)"), ("xact", "Áudio XACT"), ("allfonts", "Fontes do Windows")]` — names must exist in Bottles' dependency catalog; verify each (step 1) and drop any that doesn't.
  - `bottles_deps.py`: script run **inside** the Flatpak (`flatpak run --command=python3 com.usebottles.bottles /abs/path/bottles_deps.py <bottle> <dep>`), which uses Bottles' own backend (`bottles.backend.managers.manager.Manager`, `DependencyManager.install`) to install one dependency; exit 0/1, last stderr line = error.
  - `Bottles.install_dependency(dep: str, runner=...) -> None` wraps that call; raises `BottlesError`.
  - `BottleDialog`: ComboRow "Versão do Wine" (subtitle "Vale para todos os jogos da garrafa"), confirmation `Adw.AlertDialog` before switching; list of deps with "Instalar" buttons + per-row progress; footer button "Abrir no Bottles" (`flatpak run com.usebottles.bottles`) as an escape hatch.
- [ ] **Step 1 (spike, 15 min max):** In the real Flatpak, prove `bottles_deps.py` can list the catalog and install `allfonts` into the disposable bottle **JogosTeste** (never "Jogos"). If the backend API can't be driven headless, implement the fallback instead: deps rows open Bottles on the bottle's Dependencies page and the dialog says so; record the decision in the commit message.
- [ ] **Step 2:** Failing tests: `test_parse_runner_list` (real sample), `test_set_runner_argv`, `test_install_dependency_argv_and_error`.
- [ ] **Step 3–4.** **Step 5:** Commit `feat: bottle preferences — Wine version and common dependencies`.

### Task 7: Persistent install queue (item 1)

**Files:**
- Modify: `gamehub/core/queue.py`, `gamehub/core/detect.py` (Source to/from dict), `gamehub/ui/window.py`
- Test: `tests/test_queue.py`

**Interfaces:**
- Produces: `Source.to_dict() -> dict`, `Source.from_dict(d: dict) -> Source` (raises `ValueError`); `InstallQueue.save(path: Path) -> None` (atomic; stores `source`, `name`, cover path if the payload's art finished), `InstallQueue.load(path: Path) -> list[str]` (returns messages for skipped items: source path gone or malformed). File: `cfg.data_dir / "queue.json"`.
- Window: save after every add/cancel/pop; on startup load before `_kick_queue`; toast "Continuando a fila: N jogos" when non-empty; close confirmation text becomes "A fila continua na próxima vez que você abrir o Game Hub. A instalação em andamento será cancelada."
- [ ] **Step 1:** Failing tests: `test_queue_roundtrip`, `test_queue_load_skips_missing_source`, `test_queue_load_skips_bad_items` (garbage JSON, wrong types), `test_queue_keys_continue_after_load` (no duplicate `fila-N`).
- [ ] **Step 2–4.** **Step 5:** Commit `feat(queue): queue survives closing the hub`.

### Task 8: Cancel an install (item 2)

**Files:**
- Modify: `gamehub/core/install.py`, `gamehub/ui/window.py`, `gamehub/ui/shelf.py`
- Test: `tests/test_install.py`

**Interfaces:**
- Produces: `class InstallCancelled(Exception)`; `run_install(..., cancel: threading.Event | None = None)` checks `cancel` between copy chunks (`copy_portable` / staging take `cancel` too) and every poll tick of the installer watcher; on cancel: `bottles.stop()` (installs never overlap a running game — the queue already waits), remove staged copy and partial target via `safe_rmtree`, remove the library entry, raise `InstallCancelled`.
- Shelf: installing card shows a "Cancelar" pill (signal `cancel-install`); interactive-installer wait dialog gets a "Cancelar instalação" button. Window: confirm with `Adw.AlertDialog` ("Cancelar a instalação de X?"), then sets the event; on `InstallCancelled` toast "Instalação de X cancelada" and continue the queue.
- [ ] **Step 1:** Failing tests: `test_cancel_during_copy_cleans_up`, `test_cancel_during_installer_stops_bottle`, `test_cancel_never_touches_source` (source file hashes unchanged), `test_cancel_after_finish_is_ignored` (event set after success → game kept).
- [ ] **Step 2–4.** **Step 5:** Commit `feat(install): cancel an install in progress`.

### Task 9: Deep executables and real game root (item 3)

**Files:**
- Modify: `gamehub/core/exefinder.py`, `gamehub/core/install.py`
- Test: `tests/test_exefinder.py`, `tests/test_install.py`

**Interfaces:**
- Produces: `exefinder.MAX_DEPTH = 5`; ranking rule: `*-Win64-Shipping.exe` / `*-Win32-Shipping.exe` under `Binaries/Win64|Win32` scores like a top candidate **unless** a root-level `<Name>.exe` launcher stub exists next to an `Engine/` folder, which wins. `install.game_root(exe: Path, games_dir: Path) -> Path` — the first-level folder under `games_dir` containing `exe` (or `exe.parent` when not under it). `_finish_install` sets `install_dir = game_root(...)` for portable and installer games.
- [ ] **Step 1:** Failing tests: `test_unreal_prefers_root_stub`, `test_unreal_without_stub_picks_shipping`, `test_game_root_deep_exe`, `test_game_root_outside_games_dir`.
- [ ] **Step 2–4.** **Step 5:** Commit `feat: find deep executables (Unreal) and use the game root folder`.

### Task 10: Diagnostics when a game won't open (item 4)

**Files:**
- Create: `gamehub/core/diagnose.py`, `gamehub/ui/diagnose_dialog.py`
- Modify: `gamehub/ui/window.py`
- Test: `tests/test_diagnose.py`

**Interfaces:**
- Consumes: `SessionResult.quick_exit` (T3).
- Produces: `@dataclass Hint: title: str; fix: str`; `diagnose.collect(game, cfg, tail_lines=200) -> list[tuple[str, str]]` (label, text) from `data_dir/logs/<slug>.log` and Unity `drive_c/users/*/AppData/LocalLow/*/*/Player.log` whose folder name matches the game (normalized); `diagnose.hints(texts: list[str]) -> list[Hint]` with rules:
  - `err:module:import_dll Library (\S+\.dll)` / `could not load .*?(\S+\.dll)` → "Falta a DLL X" / "Instale Visual C++ em Preferências da garrafa" (`vcruntime|msvcp` → vcredist; `d3dx9_` → DirectX 9; `mscoree` → .NET).
  - `mscoree|CLR|\.NET Framework` → .NET.
  - `vkCreateInstance|VK_ERROR_INCOMPATIBLE_DRIVER|DXVK.*Failed` → "Placa de vídeo/Vulkan" / "Desligue DXVK nas Propriedades do jogo".
  - `Unarc|ISDone|CRC` → repack CRC tip (runner).
  - Unity `Crash!!!`/`Fallback handler could not load library` → generic Unity tip.
  - de-duplicated, max 4, in rule order.
- Window: on `quick_exit` toast "X fechou logo depois de abrir" with button "Ver diagnóstico" → `DiagnoseDialog` (hints first, then collapsible log tails, "Copiar log" button). Card menu also gets "Diagnóstico".
- [ ] **Step 1:** Failing tests with real-looking log snippets per rule + `test_hints_dedupe_and_cap` + `test_collect_finds_unity_log`.
- [ ] **Step 2–4.** **Step 5:** Commit `feat: diagnostics for games that close right away`.

### Task 11: Playtime display and sorting (item 10)

**Files:**
- Create: `gamehub/core/fmt.py`
- Modify: `gamehub/core/library.py` (`games(sort=...)`), `gamehub/ui/shelf.py`, `gamehub/ui/hero.py`, `gamehub/ui/window.py`
- Test: `tests/test_fmt.py`, `tests/test_library.py`

**Interfaces:**
- Produces: `fmt.playtime(seconds: int) -> str` (`0`→`"Nunca jogado"`, `<60`→`"menos de 1 min"`, `59 min`, `1 h 05 min`, `≥10 h` → `"12 h"`); `fmt.when(iso: str | None, now: datetime) -> str` (`"hoje"`, `"ontem"`, `"há 3 dias"`, `"em 2 de dez."` beyond 6 days; `None` → `""`); `fmt.size(bytes) -> str` (`"1,2 GB"`, `"850 MB"`, pt-BR decimal comma). `Library.games(sort: Literal["recent","name","playtime"] = "recent")`.
- UI: card subtitle "12 h · ontem"; hero shows the same; header menu "Ordenar por" (radio actions) persisted in config key `sort`.
- [ ] **Step 1:** Failing tests covering each format branch and each sort (ties by name).
- [ ] **Step 2–4.** **Step 5:** Commit `feat: playtime, last played and sorting`.

### Task 12: Search, favorites, categories (item 11)

**Files:**
- Create: `gamehub/core/filtering.py`
- Modify: `gamehub/ui/window.py`, `gamehub/ui/shelf.py`
- Test: `tests/test_filtering.py`

**Interfaces:**
- Consumes: `Game.favorite`, `Game.category`, `CATEGORIES` (T1).
- Produces: `filtering.VIEWS = ("todos", "favoritos", "jogando", "quero-jogar", "terminados")`; `filtering.apply(games: list[Game], query: str, view: str) -> list[Game]` — accent/case-insensitive substring on name (`unicodedata` NFKD), queued/installing cards always kept in "todos".
- UI: `Gtk.SearchBar` + `Gtk.SearchEntry` (Ctrl+F, or typing anywhere), a row of toggle buttons for views (plain `Gtk.ToggleButton` group, not `Adw.ToggleGroup`), card menu: "Favorito" toggle + "Categoria ▸" submenu; star badge on favorite cards. Empty result → `Adw.StatusPage` "Nenhum jogo encontrado".
- [ ] **Step 1:** Failing tests: `test_search_ignores_accents_and_case` ("pokemon" finds "Pokémon"), `test_view_favorites`, `test_view_category`, `test_installing_always_in_todos`.
- [ ] **Step 2–4.** **Step 5:** Commit `feat: search, favorites and categories`.

### Task 13: Save backups (item 12)

**Files:**
- Create: `gamehub/core/saves.py`
- Modify: `gamehub/config.py` (key `saves_sync_dir: Path | None`), `gamehub/core/session.py` (sync after session), `gamehub/ui/window.py`, `gamehub/ui/shelf.py`
- Test: `tests/test_saves.py`

**Interfaces:**
- Produces: `saves.guess_save_dirs(game, cfg) -> list[Path]` (existing dirs only, in order: `game.save_dir`; Unity `LocalLow/<company>/<product>` matching name; `Documents/My Games/<name>`; `AppData/Roaming/<name>`; `AppData/Local/<name>`; `Saved Games/<name>` — under `drive_c/users/*/`; name match normalized); `saves.export_zip(dirs: list[Path], dest: Path, drive_c: Path) -> int` (paths stored relative to `drive_c`; returns file count); `saves.import_zip(src: Path, drive_c: Path, backup_dir: Path) -> Path` (rejects absolute/`..` members → `ValueError`; first zips current contents of the affected dirs into `backup_dir/<ts>.zip`, returns that path); `saves.sync(game, cfg) -> Path | None` (exports to `saves_sync_dir/<game.id>.zip` when configured).
- Item 20 (added 2026-12-05): `saves.import_any(src: Path, game, cfg, backup_dir: Path) -> tuple[Path, int]` — `src` may be a hub `.zip` (→ `import_zip`), any other `.zip`, a folder, or a single file. Non-hub zip/folder/file: contents are copied into the first `guess_save_dirs` result (or `game.save_dir`); when none exists, raise `ValueError("Não achei a pasta de save deste jogo. Abra o jogo uma vez e salve, depois tente de novo.")`. Same backup-first and zip-slip rules. Returns (backup zip path, files copied). Tests: `test_import_folder_into_unity_dir`, `test_import_single_file`, `test_import_foreign_zip_flattens_top_folder` (a zip whose only top entry is a folder copies that folder's contents), `test_import_without_save_dir_errors`.
- UI: card menu "Saves ▸ Exportar… / Importar…" (Importar accepts a .zip, a folder or files: Gtk.FileDialog open + select_folder via two menu items \"Importar arquivo…\" / \"Importar pasta…\") (Gtk.FileDialog); "Nenhum save encontrado" toast when guess is empty; config UI for sync folder lives in the bottle dialog (T6) as a row "Pasta de backup dos saves".
- [ ] **Step 1:** Failing tests: `test_guess_unity_and_my_games`, `test_export_import_roundtrip`, `test_import_rejects_zip_slip`, `test_import_backs_up_current`, `test_sync_only_when_configured`.
- [ ] **Step 2–4.** **Step 5:** Commit `feat: save backup export/import and sync folder`.

### Task 14: Covers — choose a file, SteamGridDB (item 13)

**Files:**
- Modify: `gamehub/core/art.py`, `gamehub/config.py` (key `steamgriddb_key: str | None`), `gamehub/ui/window.py`, `gamehub/ui/shelf.py`
- Test: `tests/test_art.py`

**Interfaces:**
- Produces: `art.set_custom_cover(game_id: str, image: Path, art_dir: Path) -> Path` (validates with `GdkPixbuf`-free check: extension in `.png .jpg .jpeg .webp` and size ≤ 20 MB → `ValueError`; copies to `art_dir/<id>/cover-custom.<ext>`); `art.sgdb_cover(name: str, key: str, fetch: Callable[[str, dict], bytes]) -> bytes | None` (`GET https://www.steamgriddb.com/api/v2/search/autocomplete/<name>` then `/grids/game/<id>?dimensions=600x900`, header `Authorization: Bearer <key>`); `fetch_art` tries Steam first, then SteamGridDB when a key exists.
- UI: card menu "Trocar capa…" (FileDialog, image filter) and "Buscar capa de novo".
- [ ] **Step 1:** Failing tests: `test_custom_cover_copied`, `test_custom_cover_rejects_non_image`, `test_sgdb_flow_with_fake_fetch` (asserts URLs and header), `test_sgdb_skipped_without_key`.
- [ ] **Step 2–4.** **Step 5:** Commit `feat: custom covers and SteamGridDB`.

### Task 15: Disk space (item 14)

**Files:**
- Create: `gamehub/core/disk.py`
- Modify: `gamehub/ui/window.py`, `gamehub/ui/shelf.py`
- Test: `tests/test_disk.py`

**Interfaces:**
- Consumes: `fmt.size` (T11), `Game.size_bytes`.
- Produces: `disk.needed_bytes(source: Source) -> int` (portable: size of what `copy_portable` copies; installer: `2.5 ×` size of the installer folder — repacks expand); `disk.free_bytes(path: Path) -> int` (`shutil.disk_usage` of the nearest existing parent); `disk.check(source, target_dir) -> tuple[bool, int, int]`.
- UI: before queueing, if not ok → `Adw.AlertDialog` "Pode faltar espaço: precisa de ~X, livre Y" with "Instalar mesmo assim" / "Cancelar"; card subtitle includes size; header subtitle "N jogos · X no total".
- [ ] **Step 1:** Failing tests: `test_needed_installer_factor`, `test_needed_portable_counts_copied_files_only`, `test_free_bytes_nonexistent_target_uses_parent`.
- [ ] **Step 2–4.** **Step 5:** Commit `feat: disk usage and low-space warning`.

### Task 16: Couch mode and controller test (items 15, 16)

**Files:**
- Create: `gamehub/ui/gamepad.py`, `gamehub/ui/couch.py`, `gamehub/ui/controller_dialog.py`, `gamehub/core/padmap.py`
- Modify: `gamehub/ui/window.py`, `gamehub/ui/app.py`, `gamehub/setup.sh` (`deps_hint` adds libmanette), packaging (`Recommends`/`optdepends` libmanette: deb `gir1.2-manette-0.2`, Fedora `libmanette`, openSUSE `typelib-1_0-Manette-0_2`, Arch `libmanette`), `README.md`
- Test: `tests/test_padmap.py`

**Interfaces:**
- Produces: `padmap.action_for(button: str) -> str | None` mapping Manette button names → `"up","down","left","right","activate","back","menu"` (`dpad-up`→up …, `south`→activate, `east`→back, `start`→menu); analog stick → direction with dead-zone 0.5 via `padmap.axis_to_dir(axis: str, value: float) -> str | None`.
  `gamepad.GamepadWatcher(on_action: Callable[[str], None], on_event: Callable[[str, str], None] | None)` — wraps `Manette.Monitor`; `GamepadWatcher.available() -> bool` (`False` when `gi.require_version("Manette","0.2")` fails). Only forwards actions while the hub window is active **and no game is running**.
  Couch mode: header button + F11 + Start; fullscreen, bigger cards (CSS class `couch`), focus moves by `on_action` (`Gtk.Widget.child_focus(Gtk.DirectionType.*)`), `activate` presses focused button, `back` leaves couch mode or closes dialogs.
  `ControllerDialog`: lists pads (`device.get_name()`), lights up a button grid live; button "Testar no Wine" runs `bottles-cli shell -b B -i "control joy.cpl"`. Without libmanette: only the Wine button + text "Instale a libmanette para testar aqui".
- [ ] **Step 1:** Failing tests for `action_for` and `axis_to_dir` (dead-zone edges ±0.49/±0.5).
- [ ] **Step 2–4.** Manual check with the real DualSense: navigate cards, A opens game, B leaves couch mode. (Ask the user to try; do not launch games yourself while they play.)
- [ ] **Step 5:** Commit `feat: couch mode and controller test`.

### Task 17: Update check (item 17)

**Files:**
- Create: `gamehub/core/updates.py`
- Modify: `gamehub/__init__.py` (`__version__ = "0.2.0"`), `gamehub/ui/app.py` (About uses `__version__`), `gamehub/config.py` (key `check_updates: bool = True`), `gamehub/ui/window.py`
- Test: `tests/test_updates.py`, `tests/test_version.py`

**Interfaces:**
- Produces: `updates.parse_version(s: str) -> tuple[int, ...]` (strips leading `v`); `updates.check(current: str, fetch: Callable[[str], bytes], *, last_check: str | None, now: datetime) -> tuple[str, str] | None` — at most once per 24 h, `GET https://api.github.com/repos/MerigoDavi/game-hub/releases/latest`, returns `(tag, html_url)` when newer; any error → `None`. Last check stored in `lib.meta["update_check"]`.
- UI: toast "Game Hub X disponível" button "Baixar" → `Gtk.UriLauncher(html_url).launch`.
- `test_version.py`: `__version__` equals `pyproject.toml` version, `packaging/rpm/game-hub.spec` `Version:`, and `packaging/arch/PKGBUILD` `pkgver`.
- [ ] **Step 1:** Failing tests: `test_newer_detected`, `test_same_or_older_none`, `test_check_offline_returns_none`, `test_check_throttled_24h`, versions test.
- [ ] **Step 2–4.** Bump all four version spots to `0.2.0`. **Step 5:** Commit `feat: update check; version 0.2.0`.

### Task 18: Package repositories — AUR, Copr, PPA source (item 18)

**Files:**
- Create: `packaging/aur/PKGBUILD`, `packaging/aur/update-aur.sh`, `.copr/Makefile`, `debian/` (source package: `control`, `rules`, `changelog`, `copyright`, `source/format`, `game-hub.install` if needed), `docs/PACKAGING.md`
- Modify: `.github/workflows/ci.yml`, `README.md`
- Test: `tests/test_version.py` (extend: `debian/changelog` top version, AUR PKGBUILD pkgver)

**Interfaces:**
- AUR: PKGBUILD like `packaging/arch/PKGBUILD` but with a real `sha256sums` filled by `update-aur.sh <version>` (downloads tag tarball, computes sha, regenerates `.SRCINFO` with `makepkg --printsrcinfo`). CI job `aur` (on tags, only if secret `AUR_SSH_KEY` exists) pushes to `ssh://aur@aur.archlinux.org/game-hub.git`.
- Copr: `.copr/Makefile` target `srpm` (`make dist` + `rpmbuild -bs` into `$(outdir)`), so Copr "SCM / make srpm" builds on each push/tag.
- PPA: `debian/` using debhelper-compat 13 with `override_dh_auto_install: $(MAKE) install DESTDIR=$(CURDIR)/debian/game-hub PREFIX=/usr`; build check in CI with `dpkg-buildpackage -us -uc -b` on ubuntu-latest.
- `docs/PACKAGING.md`: exact one-time steps the owner must do (AUR account + SSH key → secret; Copr project + webhook; Launchpad PPA + GPG key + `debuild -S` + `dput`).
- [ ] **Step 1:** Extend `test_version.py` (fails until files exist). **Step 2–4.** CI green on a branch push.
- [ ] **Step 5:** Commit `build: AUR, Copr and PPA packaging`.

### Task 19: English translation (item 19)

**Files:**
- Create: `gamehub/i18n.py`, `po/POTFILES`, `po/game-hub.pot`, `po/en.po`, `tools/check_i18n.py`
- Modify: every `gamehub/**/*.py` with user-visible strings, `gamehub/setup.sh` (messages may stay pt-BR; out of scope), `Makefile` (`mo` target; `install` depends on it), `install.sh` (compile `.mo` if `msgfmt` exists), packaging build deps (`gettext`), `.gitignore` (`gamehub/locale/`)
- Test: `tests/test_i18n.py`

**Interfaces:**
- Produces: `gamehub.i18n._(msg: str) -> str` and `ngettext`; domain `game-hub`, localedir `Path(gamehub.__file__).parent / "locale"`; language from `LANGUAGE`/`LC_ALL`/`LC_MESSAGES`/`LANG`; source strings are pt-BR, so pt locales and missing `.mo` both return the msgid. `make mo` → `gamehub/locale/en/LC_MESSAGES/game-hub.mo`.
  `tools/check_i18n.py`: extracts with `xgettext --language=Python --keyword=_ --keyword=ngettext:1,2`, fails if any string in code is missing from `en.po` or has an empty `msgstr`.
- [ ] **Step 1:** Failing tests: `test_missing_translation_falls_back_to_portuguese` (no `.mo`, `LANG=en_US.UTF-8` → msgid), `test_english_when_mo_present` (compile a tiny `.po` to tmp with `msgfmt`; skip if absent), `test_all_strings_translated` (runs `check_i18n`; skip if `xgettext` absent).
- [ ] **Step 2:** Wrap strings file by file (f-strings → `_("… {name}").format(name=…)`), write `en.po` with natural English (short, same tone).
- [ ] **Step 3–4.** Tests pass; screenshot with `LANG=en_US.UTF-8` looks right.
- [ ] **Step 5:** Commit `feat: English translation`.

### Task 20: Docs and release prep

**Files:**
- Modify: `README.md` (new features, Propriedades, modo sofá, offline, MangoHud, saves, atualizações, desempenho máximo), `packaging/*` deps (`gamemode` recommended: deb `gamemode`, Fedora `gamemode`, Arch `gamemode`, openSUSE `gamemode`), CI.
- [ ] **Step 1:** Full suite + `packaging` container tests (scratchpad `pkgtest.sh`) on Ubuntu 24.04, Fedora, openSUSE, Arch.
- [ ] **Step 2:** Commit `docs: v0.2 README`. Tagging `v0.2.0` (which publishes a Release) waits for the user's go-ahead.

### Task 21: Steam-style achievements (item 21) — execute after Task 18, before Task 19

**Files:**
- Create: `gamehub/core/achievements.py`, `gamehub/core/steamschema.py`, `gamehub/ui/achievements_dialog.py`
- Modify: `gamehub/config.py` (key `steam_api_key: str | None`), `gamehub/core/session.py` (watch during play), `gamehub/ui/shelf.py` (progress on card, menu "Conquistas"), `gamehub/ui/window.py`, `gamehub/core/library.py` (`Game.achievements_seen: list[str] = []`)
- Test: `tests/test_achievements.py`, `tests/test_steamschema.py`

**Interfaces:**
- Consumes: `Game.steam_appid` (exists; set by art fetch), T3 `session.play`, T11 `fmt.when`.
- Produces:
  - `achievements.find_appid(game) -> int | None` — `game.steam_appid`, else `steam_appid.txt` in the exe folder or `steam_settings/steam_appid.txt` (first int).
  - `@dataclass Unlock: api_name: str; unlocked_at: datetime | None`.
  - `achievements.read_unlocks(game, cfg, appid: int) -> dict[str, Unlock]` — merges every source found under `drive_c` (users = `drive_c/users/*`):
    - Goldberg/GSE: `users/*/AppData/Roaming/Goldberg SteamEmu Saves/<appid>/achievements.json` and `users/*/AppData/Roaming/GSE Saves/<appid>/achievements.json` — JSON object `{api_name: {"earned": bool, "earned_time": int}}`.
    - CODEX/RUNE: `users/Public/Documents/Steam/{CODEX,RUNE}/<appid>/achievements.ini` and `users/*/AppData/Roaming/Steam/CODEX/<appid>/achievements.ini` — sections `[API_NAME]` with `Achieved=1` and `UnlockTime=<unix>`; skip `[SteamAchievements]` index section.
    - Malformed files are skipped silently (log at debug).
  - `@dataclass AchievementInfo: api_name: str; name: str; description: str; icon: str; icon_gray: str; hidden: bool; percent: float | None`.
  - `steamschema.fetch(appid: int, *, key: str | None, fetch: Callable[[str], bytes], cache_dir: Path, lang: str = "brazilian") -> list[AchievementInfo]` — cached in `cache_dir/<appid>.json` for 30 days. With key: `https://api.steampowered.com/ISteamUserStats/GetSchemaForGame/v2/?key=<key>&appid=<appid>&l=<lang>`. Without key: parse `https://steamcommunity.com/stats/<appid>/achievements/?l=<lang>` HTML (`div.achieveRow` → `img src`, `h3`, `h5`, `div.achievePercent`), api_name unknown there → match unlocks by normalized display name only when the emulator file gives names, otherwise show unlocks count without metadata. Global percentages always from keyless `https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/?gameid=<appid>`. Icons downloaded lazily into `cache_dir/icons/`. Any network error → return cached or `[]`.
  - `achievements.summary(infos, unlocks) -> tuple[int, int]` (unlocked, total).
  - `achievements.new_unlocks(unlocks, seen: list[str]) -> list[str]`.
  - Session: during `session.play`, a watcher thread polls `read_unlocks` every 5 s; each new api_name → `notify(title="Conquista desbloqueada", body=<name>)` via `notify-send --app-name="Game Hub" -i <icon path>` (injectable), then `Library.update_game` appends to `achievements_seen`. Polling stops when the game exits. No-op when no appid or no source file exists.
- UI: card shows "12/40 🏆" style subtitle without emoji: a small trophy symbolic icon + "12/40"; card menu "Conquistas" opens `AchievementsDialog` (Adw.Dialog): header with progress bar, list rows with icon (gray when locked), name, description (hidden achievements show "Conquista secreta" until unlocked), unlock date via `fmt.when`, global %; sorted unlocked first (newest first) then by global % descending. Empty state: "Este jogo não grava conquistas que o Game Hub consiga ler."
- Read-only rule: never write to any achievements file.

- [ ] **Step 1: Failing tests** with fixture files written into `cfg.drive_c`: `test_goldberg_json_parsed`, `test_codex_ini_parsed_skips_index`, `test_sources_merged_latest_time_wins`, `test_malformed_file_skipped`, `test_find_appid_from_file`, `test_new_unlocks`, `test_schema_with_key_parses_api_json` (fake fetch), `test_schema_without_key_parses_community_html` (small literal HTML), `test_schema_cache_used_offline`, `test_global_percent_merged`, `test_session_watcher_notifies_once` (fake clock/poll, two polls, one notify per new unlock).
- [ ] **Step 2–4:** fail → implement → pass; screenshot of the dialog with fake data.
- [ ] **Step 5:** Commit `feat: Steam-style achievements`.
