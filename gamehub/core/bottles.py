from __future__ import annotations

import dataclasses
import re
import os
import shutil
import subprocess
from pathlib import Path, PureWindowsPath
from typing import Callable

import yaml

from gamehub.config import Config
from gamehub.core.components import parse_runner_list
from gamehub.i18n import _

CLI = ["flatpak", "run", "--command=bottles-cli", "com.usebottles.bottles"]

# Installers run as a temporary program with Wine's audio drivers disabled.
INSTALLER_PREFIX = "Game Hub instalador - "
MUTE_ENV = {"WINEDLLOVERRIDES": "winepulse.drv=d;winealsa.drv=d;wineoss.drv=d"}


class BottlesError(RuntimeError):
    pass


def _default_run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=60)


def _long_run(argv: list[str]) -> subprocess.CompletedProcess:
    # dependency installs download and run Windows installers: can take a long while
    return subprocess.run(argv, capture_output=True, text=True, timeout=3600)


DEPS_SCRIPT = Path(__file__).resolve().parent.parent / "bottles_deps.py"


def log_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "program"


class Bottles:
    def __init__(
        self,
        cfg: Config,
        runner: Callable[[list[str]], subprocess.CompletedProcess] = _default_run,
        popen: Callable[..., subprocess.Popen] = subprocess.Popen,
    ):
        self.cfg = cfg
        self._run = runner
        self._popen = popen

    def for_game(self, game) -> "Bottles":
        """The Bottles for the game's own bottle (a game may live outside the default one,
        e.g. to use another Wine runner). Same object when it is the default bottle."""
        bottle = getattr(game, "bottle", None)
        if not bottle or bottle == self.cfg.bottle:
            return self
        return Bottles(dataclasses.replace(self.cfg, bottle=bottle), self._run, self._popen)

    def add_program(self, name: str, exe: Path) -> None:
        argv = CLI + ["add", "-b", self.cfg.bottle, "-n", name, "-p", str(exe)]
        res = self._run(argv)
        if res.returncode != 0:
            raise BottlesError(
                f"bottles-cli add failed ({res.returncode}): {(res.stderr or res.stdout or '').strip()}"
            )

    def stop(self) -> None:
        try:
            self._run(CLI + ["stop", "-b", self.cfg.bottle])
        except Exception:
            pass

    def _spawn(self, argv: list[str], program: str) -> subprocess.Popen:
        logs = self.cfg.data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / f"{log_name(program)}.log", "ab") as log:
            return self._popen(argv, stdout=log, stderr=subprocess.STDOUT)

    def run_argv(self, program_name: str, extra_args: list[str] | tuple = (), *,
                 offline: bool = False) -> list[str]:
        base = CLI[:2] + ["--unshare=network"] + CLI[2:] if offline else list(CLI)
        argv = base + ["run", "-b", self.cfg.bottle, "-p", program_name]
        if extra_args:
            argv += ["--", *extra_args]  # "--" so bottles-cli doesn't parse "-monitor" itself
        return argv

    def shell_argv(self, command: str) -> list[str]:
        return CLI + ["shell", "-b", self.cfg.bottle, "-i", command]

    def launch(self, program_name: str, extra_args: list[str] | tuple = ()) -> subprocess.Popen:
        return self._spawn(self.run_argv(program_name, extra_args), program_name)

    def run_exe(self, exe: Path, args: list[str]) -> subprocess.Popen:
        argv = CLI + ["run", "-b", self.cfg.bottle, "-e", str(exe)] + list(args)
        return self._spawn(argv, Path(exe).stem)

    def run_installer(self, exe: Path, args: list[str]) -> subprocess.Popen:
        """Run an installer with Wine audio off, so repack music stays quiet.

        `run -e` ignores per-run environment, so the installer goes in as a
        temporary program carrying MUTE_ENV; forget_installers() drops it.
        If that can't be set up, the installer still runs, just with sound."""
        name = INSTALLER_PREFIX + Path(exe).stem
        try:
            self.forget_installers()  # leftovers from a run that crashed
            self.add_program(name, exe)
            if not self.set_program_options(name, {"environment": dict(MUTE_ENV)}):
                raise BottlesError("installer program not registered")
        except (BottlesError, OSError, subprocess.SubprocessError):
            return self.run_exe(exe, args)
        return self._spawn(self.run_argv(name, args), Path(exe).stem)

    def forget_installers(self) -> None:
        data = self._load()
        progs = data.get("External_Programs") or {}
        keep = {k: v for k, v in progs.items()
                if not str(v.get("name", "")).startswith(INSTALLER_PREFIX)}
        if len(keep) != len(progs):
            data["External_Programs"] = keep
            self._write(data)

    def _load(self) -> dict:
        try:
            data = yaml.safe_load(self.cfg.bottle_yml.read_text(encoding="utf-8"))
        except (FileNotFoundError, yaml.YAMLError):
            return {}  # unreadable counts as empty; _write refuses to overwrite it
        return data if isinstance(data, dict) else {}

    def bottle_data(self) -> dict:
        return self._load()

    def backup_yml(self) -> None:
        yml = self.cfg.bottle_yml
        if not yml.is_file():
            return
        bak = yml.with_name(yml.name + ".gamehub.bak")
        if not bak.exists():  # the first, pre-hub state is kept for good
            shutil.copy2(yml, bak)
        shutil.copy2(yml, yml.with_name(yml.name + ".gamehub.prev"))  # rolling: state before this write

    def _edit(self, *flag: str) -> None:
        res = self._run(CLI + ["edit", "-b", self.cfg.bottle, *flag])
        if res.returncode != 0:
            raise BottlesError(
                f"bottles-cli edit failed ({res.returncode}): {(res.stderr or res.stdout or '').strip()}"
            )

    def edit_params(self, params: dict) -> None:
        for key, value in params.items():
            text = str(value).lower() if isinstance(value, bool) else str(value)
            self._edit("--params", f"{key}:{text}")

    def add_env(self, key: str, value: str) -> None:
        self._edit("--env-var", f"{key}={value}")

    def list_runners(self) -> list[str]:
        res = self._run(CLI + ["list", "components", "-f", "category:runners"])
        if res.returncode != 0:
            raise BottlesError(
                f"bottles-cli list failed ({res.returncode}): {(res.stderr or res.stdout or '').strip()}"
            )
        return parse_runner_list(res.stdout or "")

    def current_runner(self) -> str:
        value = self._load().get("Runner")
        return value if isinstance(value, str) else ""

    def set_runner(self, name: str) -> None:
        self.backup_yml()
        self._edit("--runner", name)

    def installed_dependencies(self) -> list[str]:
        deps = self._load().get("Installed_Dependencies")
        return [d for d in deps if isinstance(d, str)] if isinstance(deps, list) else []

    def _stage_script(self) -> Path:
        """Copy bottles_deps.py into the Bottles app data dir, which its sandbox always sees
        (the install dir, e.g. /usr/share, can't be exposed with --filesystem)."""
        dest_dir = self.cfg.bottles_root.parent.parent / "game-hub"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / DEPS_SCRIPT.name
        shutil.copyfile(DEPS_SCRIPT, dest)
        return dest

    def install_dependency(self, dep: str, runner: Callable[[list[str]], subprocess.CompletedProcess]
                           | None = None) -> None:
        """Runs bottles_deps.py inside the Bottles Flatpak (headless install)."""
        self.backup_yml()
        try:
            script = self._stage_script()
        except OSError as exc:
            raise BottlesError(_("não deu para preparar o instalador: {exc}").format(exc=exc)) from exc
        argv = ["flatpak", "run", "--command=python3", "com.usebottles.bottles",
                str(script), self.cfg.bottle, dep]
        res = (runner or _long_run)(argv)
        if res.returncode != 0:
            lines = (res.stderr or res.stdout or "").strip().splitlines()
            raise BottlesError(lines[-1].strip() if lines else _("falhou ({code})").format(code=res.returncode))

    def programs(self) -> dict[str, dict]:
        return dict(self._load().get("External_Programs") or {})

    def remove_program(self, name: str) -> bool:
        data = self._load()
        progs = data.get("External_Programs") or {}
        keep = {k: v for k, v in progs.items() if v.get("name") != name}
        if len(keep) == len(progs):
            return False
        data["External_Programs"] = keep
        self._write(data)
        return True

    def _write(self, data: dict) -> None:
        yml = self.cfg.bottle_yml
        if yml.exists():
            try:
                ok = isinstance(yaml.safe_load(yml.read_text(encoding="utf-8")), dict)
            except (OSError, yaml.YAMLError):
                ok = False
            if not ok:
                raise OSError("bottle.yml ilegível: não vou sobrescrever")
        self.backup_yml()
        tmp = yml.with_name(yml.name + ".gamehub.tmp")
        tmp.write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )
        os.replace(tmp, yml)  # atomic: a crash never leaves a half-written bottle.yml

    def set_program_options(self, name: str, opts: dict) -> bool:
        data = self._load()
        for entry in (data.get("External_Programs") or {}).values():
            if entry.get("name") == name:
                entry.update(opts)
                self._write(data)
                return True
        return False

    def host_to_win(self, p: Path) -> str:
        try:
            rel = Path(p).relative_to(self.cfg.drive_c)
        except ValueError:
            raise ValueError(f"{p} is outside {self.cfg.drive_c}") from None
        return str(PureWindowsPath("C:\\", *rel.parts))

    def win_to_host(self, s: str) -> Path:
        win = PureWindowsPath(s)
        if win.drive.upper() != "C:":
            raise ValueError(f"unsupported Windows path: {s}")
        return self.cfg.drive_c.joinpath(*win.parts[1:])

    def desktop_exec(self, program_name: str) -> str:
        quoted = '"' + program_name.replace("\\", "\\\\").replace('"', '\\"') + '"'
        return f"Exec={' '.join(CLI)} run -b {self.cfg.bottle} -p {quoted}"
