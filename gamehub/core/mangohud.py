"""MangoHud as a Flatpak Vulkan layer for the Bottles runtime (pure parsing; callers run flatpak)."""
from __future__ import annotations

import re

LAYER = "org.freedesktop.Platform.VulkanLayer"
EXTENSION = f"{LAYER}.MangoHud"


def runtime_ref(flatpak_info_output: str) -> str | None:
    """`Runtime: org.gnome.Platform/x86_64/50` -> `org.gnome.Platform//50`."""
    for line in flatpak_info_output.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "Runtime":
            parts = value.strip().split("/")
            if len(parts) == 3 and all(parts):
                return f"{parts[0]}//{parts[2]}"
    return None


def vulkan_layer_branch(runtime_metadata: str) -> str | None:
    """`version` of the VulkanLayer extension point in `flatpak info -m <runtime>` output."""
    in_section = False
    for line in runtime_metadata.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_section = line == f"[Extension {LAYER}]"
        elif in_section:
            m = re.match(r"version\s*=\s*(\S+)$", line)
            if m:
                return m.group(1)
    return None


def extension_ref(branch: str) -> str:
    return f"{EXTENSION}//{branch}"


def installed(flatpak_list_output: str, branch: str) -> bool:
    for line in flatpak_list_output.splitlines():
        cols = line.split("\t")
        if len(cols) >= 2 and cols[0].strip() == EXTENSION and cols[1].strip() == branch:
            return True
    return False
