# Game Hub

Aplicativo GNOME (GTK4 + libadwaita) para instalar e jogar seus jogos de Windows
no Fedora. Por baixo, usa o Bottles (via `bottles-cli`) para rodar os jogos, mas
você não precisa abrir o terminal nem o Bottles para o dia a dia: os jogos são
instalados, listados numa biblioteca e abertos pelo hub.

## Requisitos

- Bottles instalado como Flatpak (`com.usebottles.bottles`).
- Uma garrafa chamada **"Jogos"** no Bottles. O nome pode ser trocado no arquivo de
  configuração (veja abaixo).
- Python 3.13 ou superior, com PyGObject e libadwaita disponíveis no sistema.

## Instalação

No diretório do repositório:

```bash
./install.sh
```

O script cria a entrada de menu `io.github.gamehub.desktop` em
`~/.local/share/applications/` e o ícone em
`~/.local/share/icons/hicolor/scalable/apps/`. Ele não precisa de root.

## Como abrir

- Pelo menu de aplicativos do GNOME (Super), procure por **Game Hub**.
- Ou, a partir do diretório do repositório:

```bash
python3 -m gamehub
```

## Onde ficam os dados

- Biblioteca e cache de dados: `~/.local/share/game-hub/`
- Configuração: `~/.config/game-hub/config.json` (opcional; sem ele, valem os padrões,
  inclusive a garrafa "Jogos")
