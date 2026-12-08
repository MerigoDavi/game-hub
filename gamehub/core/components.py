"""Wine runners and common Windows dependencies offered in the bottle preferences."""
from __future__ import annotations

from gamehub.i18n import N_

# (Bottles dependency id, label). Every id is verified against the Bottles catalog.
COMMON_DEPS = [
    ("vcredist2019", "Visual C++ 2015–2022"),
    ("dotnet48", ".NET Framework 4.8"),
    ("d3dx9", "DirectX 9 (d3dx9)"),
    ("xact", N_("Áudio XACT")),
    ("allfonts", N_("Fontes do Windows")),
]


def parse_runner_list(output: str) -> list[str]:
    """Names from `bottles-cli list components -f category:runners` ("- name" lines)."""
    return [line[2:].strip() for line in output.splitlines()
            if line.startswith("- ") and line[2:].strip()]
