# Game Hub

Aplicativo para Linux (GTK4 + libadwaita) que instala, abre e desinstala jogos de
Windows com o mínimo de cliques. Por baixo ele usa o [Bottles](https://usebottles.com)
(Wine), mas no dia a dia você não precisa abrir o terminal nem o Bottles.

- Arraste a pasta ou o instalador (`setup.exe`) de um jogo para a janela, ou clique em **+**.
  Dá para colocar vários de uma vez: eles entram numa fila e são instalados um por vez.
- Jogos portáteis (só uma pasta com o `.exe`) são copiados; instaladores rodam sozinhos
  quando possível (Inno Setup e afins).
- Capa automática, atalho no menu de aplicativos, escolha de monitor (jogos Unity),
  botão **Forçar abrir** para quando um jogo travar, e desinstalação completa.

## Distros suportadas

Qualquer distro com **GTK 4.10+**, **libadwaita 1.5+**, **Python 3.10+** e **Flatpak**:

- Ubuntu 24.04+, Linux Mint 22+, Pop!_OS 24.04+, Debian 13+
- Fedora 40+, Arch / Manjaro / EndeavourOS, openSUSE Tumbleweed

Ubuntu 22.04 e Debian 12 são antigos demais (a libadwaita deles é a 1.1/1.2).
Windows e macOS não são suportados.

## Instalação

### Opção 1: pacote da sua distro (recomendado)

Baixe o arquivo da sua distro na página de
[**Releases**](https://github.com/MerigoDavi/game-hub/releases/latest) e instale.
As dependências vêm junto.

| Distro | Arquivo | Como instalar |
|---|---|---|
| Ubuntu / Mint / Pop!_OS / Debian | `game-hub_X.Y.Z_all.deb` | `sudo apt install ./game-hub_*_all.deb` (ou dois cliques no arquivo) |
| Fedora | `game-hub-X.Y.Z-1.*.noarch.rpm` | `sudo dnf install ./game-hub-*.noarch.rpm` |
| openSUSE Tumbleweed | `game-hub-X.Y.Z-1.*.noarch.rpm` | `sudo zypper install --allow-unsigned-rpm ./game-hub-*.noarch.rpm` |
| Arch / Manjaro / EndeavourOS | `game-hub-X.Y.Z-1-any.pkg.tar.zst` | `sudo pacman -U ./game-hub-*-any.pkg.tar.zst` |

No Arch também dá para compilar com o [`PKGBUILD`](packaging/arch/PKGBUILD):
`makepkg -si` dentro de `packaging/arch/`.

Depois, abra o **Game Hub** pelo menu de aplicativos. Na primeira vez ele mostra
**"Preparar"**: clique e ele instala o Bottles (Flathub), cria a garrafa **"Jogos"** e
libera a pasta `~/Games/Instaladores`. Leva alguns minutos, só na primeira vez.

### Repositórios

AUR (Arch), Copr (Fedora/openSUSE) e PPA (Ubuntu) estão preparados, mas ainda
não foram publicados. Por enquanto, use os arquivos da página de Releases.
Detalhes para quem mantém: [docs/PACKAGING.md](docs/PACKAGING.md).

### Opção 2: direto do código (qualquer distro)

1. Instale as dependências:

   | Distro | Comando |
   |---|---|
   | Ubuntu / Mint / Debian | `sudo apt install python3-gi python3-yaml gir1.2-gtk-4.0 gir1.2-adw-1 flatpak libnotify-bin x11-xserver-utils gir1.2-manette-0.2` |
   | Fedora | `sudo dnf install python3-gobject python3-pyyaml gtk4 libadwaita flatpak libnotify xrandr libmanette` |
   | Arch / Manjaro | `sudo pacman -S --needed python-gobject python-yaml gtk4 libadwaita flatpak libnotify xorg-xrandr libmanette` |
   | openSUSE | `sudo zypper install python3-gobject python3-PyYAML typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 flatpak libnotify-tools xrandr typelib-1_0-Manette-0_2` |

2. Baixe e rode o instalador (não precisa de root):

   ```bash
   git clone https://github.com/MerigoDavi/game-hub.git
   cd game-hub
   ./install.sh
   ```

   Ele confere as dependências, faz a mesma preparação do botão "Preparar" e cria o
   atalho **Game Hub** no menu. Para atualizar: `git pull` e reabra o hub.

### O que a preparação faz

- Instala o Bottles pelo Flathub, se você ainda não tiver.
- Cria a garrafa **"Jogos"** (ambiente de jogos) com sites bloqueados (alguns instaladores
  abrem páginas sozinhos) e controles de PS4/PS5 reconhecidos como controle padrão.
  Uma garrafa que já existe nunca é alterada.
- Libera a pasta `~/Games/Instaladores` (só leitura) para o Bottles.

Se a criação da garrafa falhar num Bottles recém-instalado, abra o Bottles uma vez,
deixe terminar a configuração inicial e tente de novo.

## Dicas

- **Controle:** controles de Xbox, PS4 e PS5 conectados (USB ou Bluetooth) funcionam
  como controle padrão nos jogos.
- **Modo sofá:** o botão de tela cheia (ou **F11**, ou **Start** no controle) deixa a tela
  cheia, com capas maiores. Direcionais ou analógico esquerdo movem, **A** abre, **B** volta.
  Precisa da **libmanette** (opcional; o menu tem **Testar controle**). Com um jogo aberto,
  o controle é só do jogo.
- **Jogo travou / "não acontece nada" ao clicar em Jogar:** use **Forçar abrir**, que fecha
  os jogos abertos e abre de novo.
- **Erro de CRC / Unarc no instalador:** no Bottles, troque o runner da garrafa para um
  `sys-wine` ou outra versão do Wine e tente de novo.

## Configuração (opcional)

`~/.config/game-hub/config.json` permite trocar os padrões, por exemplo:

```json
{ "bottle": "OutraGarrafa" }
```

Biblioteca e capas ficam em `~/.local/share/game-hub/`.

## Desenvolvimento

```bash
python3 -m pytest -q                       # testes
packaging/debian/build-deb.sh              # gera o .deb
make dist                                  # tarball usado pelo .rpm
```

Uma tag `vX.Y.Z` enviada ao GitHub gera os pacotes `.deb`, `.rpm` e Arch e publica
uma Release automaticamente (veja `.github/workflows/ci.yml`). Lembre de atualizar a
versão em `pyproject.toml`, `packaging/rpm/game-hub.spec` e `packaging/arch/PKGBUILD`.

## Licença

MIT
