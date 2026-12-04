Name:           game-hub
Version:        0.1.0
Release:        1%{?dist}
Summary:        Instale e jogue jogos de Windows com poucos cliques
License:        MIT
URL:            https://github.com/MerigoDavi/game-hub
Source0:        game-hub-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  make

Requires:       python3 >= 3.10
Requires:       flatpak
%if 0%{?suse_version}
Requires:       python3-gobject
Requires:       python3-PyYAML
Requires:       typelib(Gtk) = 4.0
Requires:       typelib(Adw) = 1
Recommends:     libnotify-tools
Recommends:     xrandr
%else
Requires:       python3-gobject
Requires:       python3-pyyaml
Requires:       gtk4 >= 4.10
Requires:       libadwaita >= 1.5
Recommends:     libnotify
Recommends:     xrandr
%endif

%description
Aplicativo GTK4/libadwaita que instala, abre e desinstala jogos de Windows
usando o Bottles (Wine) por baixo.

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
