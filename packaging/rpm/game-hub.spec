Name:           game-hub
Version:        0.3.0
Release:        1%{?dist}
Summary:        Install and play Windows games on Linux in a few clicks
License:        MIT
URL:            https://github.com/MerigoDavi/game-hub
Source0:        game-hub-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  make
BuildRequires:  gettext

# Rich dependencies so the same noarch .rpm installs on Fedora and openSUSE.
Requires:       python3 >= 3.10
Requires:       python3-gobject
Requires:       (python3-pyyaml or python3-PyYAML)
Requires:       (typelib-1_0-Gtk-4_0 >= 4.10 if openSUSE-release else gtk4 >= 4.10)
Requires:       (typelib-1_0-Adw-1 >= 1.5 if openSUSE-release else libadwaita >= 1.5)
Requires:       flatpak
Recommends:     (libnotify or libnotify-tools)
Recommends:     xrandr
Recommends:     (typelib-1_0-Manette-0_2 if openSUSE-release else libmanette)
Recommends:     gamemode

%description
GTK4/libadwaita app that installs, launches and uninstalls Windows games,
using Bottles (Wine) under the hood.

%prep
%autosetup

%build

%install
make install DESTDIR=%{buildroot} PREFIX=%{_prefix}
rm -rf %{buildroot}%{_datadir}/licenses

%files
%license LICENSE
%doc README.md
%{_bindir}/game-hub
%{_datadir}/game-hub/
%{_datadir}/applications/io.github.gamehub.desktop
%{_datadir}/icons/hicolor/scalable/apps/io.github.gamehub.svg
%{_datadir}/icons/hicolor/scalable/actions/gamehub-trophy-symbolic.svg
