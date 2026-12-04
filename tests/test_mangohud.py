from gamehub.core import mangohud

INFO = """Bottles - Manage wine prefixes
        ID: com.usebottles.bottles
       Ref: app/com.usebottles.bottles/x86_64/stable
   Runtime: org.gnome.Platform/x86_64/50
       Sdk: org.gnome.Sdk/x86_64/50
"""

META = """[Runtime]
name=org.gnome.Platform
runtime=org.gnome.Platform/x86_64/50

[Extension org.freedesktop.Platform.GL]
versions=25.08;25.08-extra;1.4
version=1.4
directory=lib/GL
subdirectories=true

[Extension org.freedesktop.Platform.VulkanLayer]
version = 25.08
directory = lib/extensions/vulkan
subdirectories = true

[Extension org.freedesktop.Platform.Locale]
directory=share/runtime/locale
"""

LIST = """org.freedesktop.Platform.VulkanLayer.MangoHud\t25.08
com.usebottles.bottles\tstable
"""


def test_runtime_ref():
    assert mangohud.runtime_ref(INFO) == "org.gnome.Platform//50"
    assert mangohud.runtime_ref("nothing here") is None


def test_vulkan_layer_branch_only_from_its_section():
    assert mangohud.vulkan_layer_branch(META) == "25.08"
    assert mangohud.vulkan_layer_branch("[Extension org.freedesktop.Platform.GL]\nversion=1.4\n") is None
    assert mangohud.vulkan_layer_branch("") is None


def test_extension_ref():
    assert mangohud.extension_ref("25.08") == "org.freedesktop.Platform.VulkanLayer.MangoHud//25.08"


def test_installed():
    assert mangohud.installed(LIST, "25.08")
    assert not mangohud.installed(LIST, "24.08")
    assert not mangohud.installed("", "25.08")
