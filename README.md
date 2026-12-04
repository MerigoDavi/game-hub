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

1. Instale as dependências da sua distro:

   | Distro | Comando |
   |---|---|
   | Ubuntu / Mint / Debian | `sudo apt install python3-gi python3-yaml gir1.2-gtk-4.0 gir1.2-adw-1 flatpak libnotify-bin x11-xserver-utils` |
   | Fedora | `sudo dnf install python3-gobject python3-pyyaml gtk4 libadwaita flatpak libnotify xrandr` |
   | Arch / Manjaro | `sudo pacman -S --needed python-gobject python-yaml gtk4 libadwaita flatpak libnotify xorg-xrandr` |
   | openSUSE | `sudo zypper install python3-gobject python3-PyYAML typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 flatpak libnotify-tools xrandr` |

2. Baixe o projeto e rode o instalador (não precisa de root):

   ```bash
   git clone https://github.com/MerigoDavi/game-hub.git
   cd game-hub
   ./install.sh
   ```

   O instalador:
   - confere as dependências e diz o que falta;
   - instala o Bottles pelo Flathub, se você ainda não tiver;
   - cria a garrafa **"Jogos"** (ambiente de jogos), com sites bloqueados (alguns
     instaladores abrem páginas sozinhos) e controles de PS4/PS5 reconhecidos como controle padrão;
   - libera a pasta `~/Games/Instaladores` para o Bottles e cria o atalho **Game Hub** no menu.

   Se ele não conseguir criar a garrafa num Bottles recém-instalado, abra o Bottles
   uma vez, deixe terminar a configuração inicial e rode `./install.sh` de novo.

3. Abra o **Game Hub** pelo menu de aplicativos.

Para atualizar: `git pull` dentro da pasta e reabra o hub.

## Dicas

- **Controle:** controles de Xbox, PS4 e PS5 conectados (USB ou Bluetooth) funcionam
  como controle padrão nos jogos.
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
python3 -m pytest -q
```
