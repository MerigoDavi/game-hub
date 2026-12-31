"""Unlock (or re-lock) achievements on the user's own Steam account, like Steam Achievement
Manager: a short-lived helper process pretends to be the game (SteamAppId) and talks to the
running Steam client through Valve's libsteam_api.so. One app per process, so each list or
change runs `python3 steamunlock.py <appid> ...` and reads one JSON line back.

The helper part uses only the standard library, so it runs from this file's path alone."""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    from gamehub.i18n import N_, _
except ImportError:  # running as the bare helper script
    N_ = _ = str

STEAM_ROOTS = ("~/.local/share/Steam", "~/.steam/steam",
               "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")
TOOL_NAMES = re.compile(r"^(Proton|Steam Linux Runtime|SteamLinuxRuntime|Steamworks|"
                        r"Steam Controller|Steam\.dll)", re.I)
USERSTATS = b"STEAMUSERSTATS_INTERFACE_VERSION011"
TIMEOUT = 40
ERRORS = {
    "nosteam": N_("A Steam não está aberta, ou este jogo não está na sua conta."),
    "nostats": N_("A Steam recusou a conexão de conquistas."),
    "noach": N_("Este jogo não tem conquistas na Steam."),
    "unknown": N_("Conquista desconhecida: {name}"),
    "refused": N_("A Steam recusou: {name}"),
    "nostore": N_("A Steam não salvou as mudanças."),
    "crash": N_("Erro: {name}"),
}


@dataclass(frozen=True)
class SteamGame:
    appid: int
    name: str


@dataclass(frozen=True)
class SteamAchievement:
    api_name: str
    achieved: bool
    name: str = ""
    description: str = ""


class UnlockError(Exception):
    """A message fit to show the user."""


def _roots() -> list[Path]:
    seen, out = set(), []
    for r in STEAM_ROOTS:
        p = Path(os.path.expanduser(r))
        try:
            real = p.resolve()
        except OSError:
            continue
        if p.is_dir() and real not in seen:
            seen.add(real)
            out.append(real)
    return out


def library_dirs(roots: list[Path] | None = None) -> list[Path]:
    """Every steamapps folder named in libraryfolders.vdf, plus the roots' own."""
    seen, out = set(), []
    for root in roots if roots is not None else _roots():
        cands = [root / "steamapps"]
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        cands += [Path(m) / "steamapps" for m in re.findall(r'"path"\s+"([^"]+)"', text)]
        for c in cands:
            try:
                real = c.resolve()
            except OSError:
                continue
            if real.is_dir() and real not in seen:
                seen.add(real)
                out.append(real)
    return out


def parse_manifest(text: str) -> SteamGame | None:
    appid = re.search(r'"appid"\s+"(\d+)"', text)
    name = re.search(r'"name"\s+"([^"]*)"', text)
    if not appid or not name or TOOL_NAMES.match(name.group(1)):
        return None
    return SteamGame(int(appid.group(1)), name.group(1))


def installed_games(roots: list[Path] | None = None) -> list[SteamGame]:
    games: dict[int, SteamGame] = {}
    for lib in library_dirs(roots):
        for acf in lib.glob("appmanifest_*.acf"):
            try:
                g = parse_manifest(acf.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            if g:
                games[g.appid] = g
    return sorted(games.values(), key=lambda g: g.name.casefold())


def find_lib(roots: list[Path] | None = None) -> Path | None:
    """A 64-bit libsteam_api.so with the flat API (Proton ships one)."""
    for lib in library_dirs(roots):
        hits = sorted(glob.glob(str(lib / "common" / "*" / "files" / "lib64" / "libsteam_api.so")))
        if hits:
            return Path(hits[-1])
        hits = sorted(glob.glob(str(lib / "common" / "*" / "lib64" / "libsteam_api.so")))
        if hits:
            return Path(hits[-1])
    return None


def parse_reply(out: str) -> dict:
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                break
    raise UnlockError(_("A Steam não respondeu. Ela está aberta e conectada?"))


def _run(appid: int, args: list[str], runner=subprocess.run) -> dict:
    lib = find_lib()
    if lib is None:
        raise UnlockError(_("Não achei a biblioteca da Steam (libsteam_api.so). "
                            "Instale qualquer versão do Proton pela Steam."))
    try:
        proc = runner([sys.executable, "-I", str(Path(__file__).resolve()), str(lib),
                       str(int(appid)), *args],
                      capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise UnlockError(_("A Steam demorou demais para responder.")) from None
    reply = parse_reply(proc.stdout)
    if not reply.get("ok"):
        msg = ERRORS.get(str(reply.get("error")), N_("Falhou."))
        raise UnlockError(_(msg).format(name=reply.get("name", "")))
    return reply


def read_state(appid: int, runner=subprocess.run) -> list[SteamAchievement]:
    reply = _run(appid, ["list"], runner)
    return [SteamAchievement(str(a["name"]), bool(a["achieved"]), str(a.get("display") or ""),
                             str(a.get("desc") or "")) for a in reply["items"]]


def apply(appid: int, unlock: list[str], lock: list[str], runner=subprocess.run) -> None:
    args = [f"+{n}" for n in unlock] + [f"-{n}" for n in lock]
    if args:
        _run(appid, ["set", *args], runner)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def recommended(state: list[SteamAchievement], earned: dict) -> dict:
    """Achievements still locked on Steam that Game Hub saw unlocked (an emulator's file):
    api name -> when (or None). Matched by api name, else by display name."""
    by_norm = {_norm(k): v for k, v in earned.items()}
    out = {}
    for a in state:
        if a.achieved:
            continue
        if a.api_name in earned:
            out[a.api_name] = earned[a.api_name]
        elif a.name and _norm(a.name) in by_norm:
            out[a.api_name] = by_norm[_norm(a.name)]
    return out


# --- helper process (stdlib only) -------------------------------------------------------

def _helper(lib: str, appid: str, cmd: str, names: list[str]) -> dict:
    import ctypes as C
    import time

    os.environ["SteamAppId"] = appid
    os.environ["SteamGameId"] = appid
    api = C.CDLL(lib)
    api.SteamAPI_Init.restype = C.c_bool
    if not api.SteamAPI_Init():
        return {"ok": False, "error": "nosteam"}
    try:
        api.SteamClient.restype = C.c_void_p
        api.SteamAPI_GetHSteamUser.restype = C.c_int32
        api.SteamAPI_GetHSteamPipe.restype = C.c_int32
        get = api.SteamAPI_ISteamClient_GetISteamUserStats
        get.restype, get.argtypes = C.c_void_p, [C.c_void_p, C.c_int32, C.c_int32, C.c_char_p]
        us = get(api.SteamClient(), api.SteamAPI_GetHSteamUser(),
                 api.SteamAPI_GetHSteamPipe(), USERSTATS)
        if not us:
            return {"ok": False, "error": "nostats"}
        p = C.c_void_p
        req = api.SteamAPI_ISteamUserStats_RequestCurrentStats
        req.restype, req.argtypes = C.c_bool, [p]
        num = api.SteamAPI_ISteamUserStats_GetNumAchievements
        num.restype, num.argtypes = C.c_uint32, [p]
        name_at = api.SteamAPI_ISteamUserStats_GetAchievementName
        name_at.restype, name_at.argtypes = C.c_char_p, [p, C.c_uint32]
        get_a = api.SteamAPI_ISteamUserStats_GetAchievement
        get_a.restype, get_a.argtypes = C.c_bool, [p, C.c_char_p, C.POINTER(C.c_bool)]
        set_a = api.SteamAPI_ISteamUserStats_SetAchievement
        set_a.restype, set_a.argtypes = C.c_bool, [p, C.c_char_p]
        clr_a = api.SteamAPI_ISteamUserStats_ClearAchievement
        clr_a.restype, clr_a.argtypes = C.c_bool, [p, C.c_char_p]
        attr = api.SteamAPI_ISteamUserStats_GetAchievementDisplayAttribute
        attr.restype, attr.argtypes = C.c_char_p, [p, C.c_char_p, C.c_char_p]
        store = api.SteamAPI_ISteamUserStats_StoreStats
        store.restype, store.argtypes = C.c_bool, [p]

        req(us)
        n = 0
        for _ in range(100):
            api.SteamAPI_RunCallbacks()
            n = num(us)
            if n:
                break
            time.sleep(0.1)
        if not n:
            return {"ok": False, "error": "noach"}
        known = []
        for i in range(n):
            raw = name_at(us, i)
            if raw:
                known.append(raw.decode("utf-8", "replace"))
        if cmd == "list":
            items = []
            for nm in known:
                b = C.c_bool()
                get_a(us, nm.encode(), C.byref(b))
                shown = {k: (attr(us, nm.encode(), k.encode()) or b"").decode("utf-8", "replace")
                         for k in ("name", "desc")}
                items.append({"name": nm, "achieved": bool(b.value),
                              "display": shown["name"], "desc": shown["desc"]})
            return {"ok": True, "items": items}
        if cmd == "set":
            for arg in names:
                nm = arg[1:]
                if nm not in known:
                    return {"ok": False, "error": "unknown", "name": nm}
                if not (set_a if arg[0] == "+" else clr_a)(us, nm.encode()):
                    return {"ok": False, "error": "refused", "name": nm}
            if not store(us):
                return {"ok": False, "error": "nostore"}
            for _ in range(20):  # let the store go out before shutting down
                api.SteamAPI_RunCallbacks()
                time.sleep(0.1)
            return {"ok": True}
        return {"ok": False, "error": "badcmd"}
    finally:
        api.SteamAPI_Shutdown()


if __name__ == "__main__":
    try:
        result = _helper(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:])
    except Exception as e:  # report, never a traceback the parent can't read
        result = {"ok": False, "error": "crash", "name": str(e)}
    sys.stdout.write("\n" + json.dumps(result) + "\n")
