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
- A fila de instalação é lembrada: se você fechar o hub, ela continua na próxima abertura.
  Dá para **cancelar** a instalação em andamento; a cópia temporária e a pasta parcial são limpas.
- Se o jogo fecha logo ao abrir, o hub mostra um **diagnóstico** com dicas tiradas dos logs.
- Tempo jogado e "jogado por último" em cada jogo; ordene por Recentes, Nome ou Tempo jogado.
- Busca, favoritos e categorias fixas (Jogando, Quero jogar, Terminados).
- Quatro visualizações, com botões no topo (Ctrl+1 a Ctrl+4): **Prateleira**, **Grade**
  de capas grandes, **Grade compacta** e **Lista** no estilo Steam.
- **Roleta**: sorteia um jogo numa roleta de capas, filtrando por marcação
  (por exemplo, só os não terminados).
- Tamanho de cada jogo e total em disco, com aviso antes de instalar sem espaço.
- Disponível em português e em inglês (o idioma segue o do sistema).

## Desempenho máximo

Todo jogo roda com o máximo do seu hardware. Ao preparar a garrafa, o hub liga: GameMode,
GPU dedicada (em notebooks híbridos), DXVK, VKD3D, sincronização `ntsync` (se o sistema tiver;
senão `fsync`) e `WINE_LARGE_ADDRESS_AWARE=1`. Numa garrafa que já existe, só entra o que
falta: nada que você ligou é desligado, e o `bottle.yml` original fica guardado em
`bottle.yml.gamehub.bak`. Com o jogo aberto, o hub também pede o perfil de energia
"desempenho" ao sistema e solta ao fechar. Nenhum limite de CPU ou memória é aplicado.

## Propriedades do jogo

No menu do jogo, **Propriedades** permite ajustar só aquele jogo:

- GameMode, GPU dedicada, DXVK, VKD3D e FSR;
- variáveis de ambiente e argumentos de linha de comando;
- **Jogar offline** (o jogo abre sem acesso à internet);
- **Mostrar FPS (MangoHud)**: instala a extensão do Flatpak se faltar.

## Preferências da garrafa

No menu principal, **Preferências da garrafa** reúne o que vale para todos os jogos:

- **Versão do Wine** (runner). Trocar afeta todos os jogos da garrafa;
- **Dependências** comuns (Visual C++, .NET, DirectX, fontes) com um botão;
- **Pasta de backup dos saves** (veja abaixo);
- chaves opcionais do **SteamGridDB** (capas) e da **API Steam** (conquistas);
- **Atualizações**: o hub confere a Release mais nova do GitHub uma vez por dia e avisa.
  Dá para desligar.

## Saves

Em cada jogo: **Exportar saves** gera um `.zip`. **Importar** aceita esse `.zip`, uma pasta ou
arquivos soltos (um save baixado, ou vindo de outro PC) e coloca tudo na pasta de save do jogo.
É possível **restaurar** o backup anterior. Se você escolher uma **pasta de backup**, os saves
são copiados para lá toda vez que o jogo fecha (serve para sincronizar com Syncthing,
Nextcloud etc.). Ao apagar um jogo, apagar os saves é opcional.

## Capas

Troque a capa por um arquivo (**Trocar capa…**) ou busque de novo (**Buscar capa de novo**).
Com uma chave do SteamGridDB nas Preferências da garrafa, as capas vêm de lá.

## Conquistas

Botão **Conquistas** no destaque do jogo, com a contagem ("2/50"), uma barra de progresso
e a imagem da última conquista. A tela de conquistas tem lista ou grade de imagens, filtro
(todas / desbloqueadas / bloqueadas), selo de raridade pela % global e um botão para revelar
as descrições secretas. O hub avisa na hora em que uma conquista é desbloqueada.

Ele lê os arquivos que os próprios jogos ou emuladores de Steam gravam (Goldberg/GSE
`achievements.json` e `steam_settings/`, CODEX/RUNE `achievements.ini`,
`SteamData/user_stats.ini`). Quando o jogo traz a lista completa com imagens em
`steam_settings/`, o total e as imagens aparecem na hora, sem internet; senão, nome,
descrição e ícones vêm da página pública da Steam (a chave da API Steam é opcional).
É só leitura: o hub nunca desbloqueia nem altera conquistas. Cópias sem sistema de
conquistas não mostram o botão.

## Distros suportadas

Qualquer distro com **GTK 4.10+**, **libadwaita 1.5+**, **Python 3.10+** e **Flatpak**
(opcionais: **libmanette**, para o modo sofá; **GameMode**, recomendado):

- Ubuntu 24.04+, Linux Mint 22+, Pop!_OS 24.04+, Debian 13+
- Fedora 40+, Arch / Manjaro / EndeavourOS, openSUSE Tumbleweed

Ubuntu 22.04 e Debian 12 são antigos demais (a libadwaita deles é a 1.1/1.2).
Windows e macOS não são suportados.

## Instalação

### Opção 1: pacote da sua distro (recomendado)

Baixe o arquivo da sua distro na página de
[**Releases**](https://github.com/MerigoDavi/game-hub/releases/latest) e instale.
As dependências vêm junto (libmanette e GameMode entram como recomendadas).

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
   | Ubuntu / Mint / Debian | `sudo apt install python3-gi python3-yaml gir1.2-gtk-4.0 gir1.2-adw-1 flatpak libnotify-bin x11-xserver-utils gir1.2-manette-0.2 gamemode` |
   | Fedora | `sudo dnf install python3-gobject python3-pyyaml gtk4 libadwaita flatpak libnotify xrandr libmanette gamemode` |
   | Arch / Manjaro | `sudo pacman -S --needed python-gobject python-yaml gtk4 libadwaita flatpak libnotify xorg-xrandr libmanette gamemode` |
   | openSUSE | `sudo zypper install python3-gobject python3-PyYAML typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 flatpak libnotify-tools xrandr typelib-1_0-Manette-0_2 gamemode` |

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

Chaves do SteamGridDB e da Steam (`steamgriddb_key`, `steam_api_key`) também podem ir
aqui, mas é mais fácil pelas Preferências da garrafa.
Biblioteca e capas ficam em `~/.local/share/game-hub/`.

## Desenvolvimento

```bash
python3 -m pytest -q                       # testes
make mo                                    # compila as traduções (precisa do gettext)
python3 tools/check_i18n.py                # confere as traduções (--update atualiza o .pot)
packaging/debian/build-deb.sh              # gera o .deb
make dist                                  # tarball usado pelo .rpm
packaging/test-packages.sh                 # instala cada pacote num contêiner (podman)
```

Uma tag `vX.Y.Z` enviada ao GitHub gera os pacotes `.deb`, `.rpm` e Arch e publica
uma Release automaticamente (veja `.github/workflows/ci.yml`). Para uma versão nova,
atualize: `pyproject.toml`, `gamehub/__init__.py`, `packaging/rpm/game-hub.spec`,
`packaging/arch/PKGBUILD`, `packaging/aur/PKGBUILD` e `debian/changelog`.

## Licença

MIT
