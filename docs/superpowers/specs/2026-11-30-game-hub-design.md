# Game Hub — design

Data: 2026-11-30 · Local do projeto: `~/Projetos/game-hub`

## Intenção

O usuário joga jogos de Windows no Fedora. Hoje isso funciona via Bottles, mas exige
terminal, ajustes manuais e atalhos criados à mão. Ele quer um **hub próprio**: um app
desktop onde aponta uma pasta ou um `.exe`, o jogo é instalado, aparece numa biblioteca
bonita, abre com um clique e desinstala com o mínimo de ações.

Palavras do usuário: *"o mínimo de ações possíveis para instalar, jogar e desinstalar"*,
*"bem clean, bem animado, e sem cara de IA"*. Design visual pode ser refinado depois.

## Objetivos

- **Instalar** a partir de uma pasta ou `.exe` (instalador ou jogo portátil) com no máximo
  **escolher o arquivo + 1 clique de confirmação**. Também aceitar arrastar e soltar na janela.
- **Jogar** com 1 clique.
- **Desinstalar** com 2 cliques (menu ⋮ → confirmar).
- **Capas e banners baixados automaticamente**, sem o usuário configurar nada.
- Cada jogo ganha **atalho no menu do GNOME** automaticamente (e perde ao desinstalar).
- Interface no layout **C · Destaque + prateleira** (mockup aprovado): banner grande do
  último jogo jogado com botão Jogar, prateleira de capas abaixo, animações suaves.

## Não-objetivos

- Baixar jogos / integração com lojas (o hub só trabalha com arquivos locais).
- Gerenciar múltiplas garrafas, runners ou DXVK pela interface.
- Configuração de controle, conquistas, saves na nuvem, estatísticas detalhadas.
- Empacotar como Flatpak (ver Restrições).
- **Arquivos compactados** (`.zip`, `.rar`, `.7z`, `.iso`): o usuário extrai antes (decisão dele).
  Se receber um, o hub mostra a mensagem "Extraia o arquivo primeiro e arraste a pasta".

## Anti-objetivos (falha mesmo que "funcione")

- **Cara de IA**: gradientes roxo/azul, brilho neon, glassmorphism, emojis na interface,
  cards genéricos com sombra colorida, textos de marketing.
- Precisar abrir terminal ou o Bottles para qualquer fluxo normal.
- Quebrar os dois jogos já instalados (Return of the Obra Dinn, Am I Nima).
- Perguntas desnecessárias: se o hub tem confiança na detecção, não pergunta.

## Restrições do ambiente (verificadas)

- Fedora 42, GNOME/Wayland, GPU Intel UHD (Raptor Lake), disco `/home` em **btrfs**.
- Python 3.13, PyGObject com **GTK 4.18** e **libadwaita 1.7**, PyYAML — já instalados.
- **Bottles** Flatpak (instalação de usuário, `com.usebottles.bottles`). CLI:
  `flatpak run --command=bottles-cli com.usebottles.bottles <subcomando>`.
- Garrafa existente **"Jogos"**: runner `sys-wine-11.0`, `WINE_LARGE_ADDRESS_AWARE=1`,
  `LogPixels=144`, DXVK 3.1.1, VKD3D-Proton 3.1. Caminho:
  `~/.var/app/com.usebottles.bottles/data/bottles/bottles/Jogos/` (`drive_c/`, `bottle.yml`).
  - O runner `soda` corrompia a descompactação de repacks (erro `ISDone/Unarc -12 CRC`);
    `sys-wine-11.0` funciona. Não trocar o runner.
- **Sandbox do Bottles**: ele só enxerga o próprio diretório de dados e
  `~/Games/Instaladores` (somente leitura, via `flatpak override`). Instaladores precisam
  estar nessa pasta; jogos portáteis vão para dentro de `drive_c`.
- Programas cadastrados ficam em `bottle.yml` → `External_Programs` (uuid → name,
  executable, folder, path). `bottles-cli add` cadastra; não há comando de remover.
- `bottles-cli run -b Jogos -p "<nome>"` **bloqueia enquanto o jogo roda** (observado),
  então a vida do subprocesso ≈ vida do jogo.
- Jogos já instalados a importar na primeira execução:
  - Return of the Obra Dinn — `drive_c/Program Files (x86)/DODI-Repacks/Return of the Obra Dinn/ObraDinn.exe` (veio de instalador; tem `Uninstall/unins000.exe`)
  - Am I Nima — `drive_c/Games/Am I Nima/Am I Nima.exe` (portátil)
  - Atalhos manuais existentes: `~/.local/share/applications/obra-dinn.desktop`,
    `am-i-nima.desktop` — o hub os substitui pelos seus.

## Abordagens consideradas

| | Abordagem | Trade-off |
|---|---|---|
| **A** ✅ escolhida | App GNOME nativo em **Python + GTK4/libadwaita**, usando `bottles-cli` por baixo | Visual nativo, zero dependências novas, reaproveita a garrafa e as correções já testadas. Depende do formato do `bottles-cli`/`bottle.yml`. |
| B | App web (Tauri/Electron) | Mais liberdade visual, mas pesado, exige Node/Rust e destoa do GNOME. |
| C | Usar Heroic/Lutris | Zero código, mas não é o app pedido e tem fluxo de instalação escondido. |

O usuário escolheu **A**.

## Design

### Arquitetura

Pacote Python `gamehub`, separado em núcleo (sem GTK, testável) e interface:

- `core/library.py` — biblioteca persistida em `~/.local/share/game-hub/library.json`.
- `core/bottles.py` — wrapper do `bottles-cli` e leitura/edição de `bottle.yml`
  (remover programa = apagar a entrada de `External_Programs`, com backup do arquivo antes).
- `core/detect.py` — classifica a origem (instalador vs portátil) e limpa o nome.
- `core/install.py` — fluxo de instalação (silenciosa, com fallback interativo).
- `core/exefinder.py` — acha o executável principal do jogo.
- `core/art.py` — busca e cache de capas.
- `core/desktop.py` — cria/remove atalhos `.desktop`.
- `core/uninstall.py` — desinstalação.
- `ui/` — `Adw.Application`, janela, banner (hero), prateleira, diálogos.

Operações demoradas (instalar, copiar, baixar arte, desinstalar) rodam fora da thread da
interface e reportam progresso para ela.

### Modelo de dados (por jogo)

`id` (slug), `name`, `bottle` ("Jogos"), `bottles_program_name`, `exe_path` (caminho no host),
`install_dir`, `kind` (`installer` | `portable`), `uninstaller` (caminho ou null),
`steam_appid` (ou null), `art` (caminhos locais de capa, banner, logo), `installed_at`,
`last_played`, `size_bytes`, `save_dir` (se conhecido).

### Fluxo: adicionar jogo

1. Usuário clica **+** (seletor de pasta ou arquivo) **ou arrasta** uma pasta/`.exe` para a janela.
2. **Detecção** (`detect.py`):
   - **Portátil** se a pasta tem um `.exe` ao lado de uma pasta `<nome>_Data` ou de
     `UnityPlayer.dll`, ou se o `.exe` não é instalador.
   - **Instalador** se o `.exe` contém a assinatura `Inno Setup Setup Data` ou `Nullsoft`,
     ou se o nome casa com `setup*.exe` / `install*.exe`. Se a pasta tem um só `.exe`
     e ele é instalador, usa ele.
   - **Nome limpo**: remove `[...]`, `(...)`, termos de repack (`DODI`, `FitGirl`, `Repack`,
     `GOG`, versões `v1.2.3`, `Build 123`), troca `.`/`_` por espaço.
     Ex.: `Return of the Obra Dinn [DODI Repack]` → `Return of the Obra Dinn`; `Am.I.Nima` → `Am I Nima`.
3. **Busca de arte** já em paralelo (ver Capas) — o nome oficial da Steam, se encontrado, vira o nome sugerido.
4. **Um cartão de confirmação**: capa, nome (editável), tipo detectado, botão **Instalar**.
   Esse é o único clique obrigatório.
5. **Instalador**:
   - Se a origem não está em `~/Games/Instaladores`, copia para lá (`cp --reflink=auto`, instantâneo em btrfs).
     Se o usuário escolheu só o `.exe`, copia a **pasta-mãe inteira** — a menos que ela seja uma pasta genérica
     (`~`, `~/Downloads`, `~/Área de trabalho`, `~/Documentos`); nesse caso copia o `.exe` e os arquivos que
     compartilham o prefixo do nome ou têm extensão de dados de repack (`.bin`, `.doi`, `.dat`, `.cab`, `-*.bin`).
   - Inno Setup: roda silencioso dentro da garrafa com
     `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /DIR="C:\Games\<Nome>"`.
     NSIS: `/S /D=C:\Games\<Nome>`.
   - Progresso: indeterminado + tamanho crescente da pasta de destino, mostrado na capa
     provisória na prateleira.
   - Se terminar sem `.exe` de jogo na pasta de destino (ou falhar), mostra
     "A instalação automática não funcionou — **Abrir instalador**" e roda o modo interativo
     normal; depois procura o jogo em `drive_c` pelos arquivos novos.
6. **Portátil**: copia a pasta (reflink) para `drive_c/Games/<Nome>`. A original não é apagada.
7. **Executável do jogo** (`exefinder.py`): ignora `unins*`, `UnityCrashHandler*`,
   `*setup*`, `*redist*`, `vcredist*`, `dxsetup*`, `*crash*`; dá pontos para `.exe`
   ao lado de `<nome>_Data`, nome parecido com o nome do jogo, e maior tamanho.
   Se houver empate real, pergunta com uma lista curta; senão, segue sozinho.
8. Cadastra no Bottles (`bottles-cli add`), cria o atalho `.desktop` com a capa como ícone,
   salva na biblioteca. O novo jogo aparece na prateleira com animação de entrada.

### Fluxo: jogar

- Clique no botão **Jogar** do banner ou em uma capa da prateleira → roda
  `bottles-cli run -b Jogos -p "<nome>"`.
- Clicar numa capa (não no ▶) troca o banner para aquele jogo com crossfade; o banner por
  padrão mostra o **último jogado**.
- Enquanto o subprocesso vive, o botão vira **"Jogando…"** (desabilitado). Ao terminar,
  atualiza `last_played`.
- O atalho `.desktop` usa o mesmo comando, então jogar pelo menu do GNOME também funciona
  (mas não atualiza `last_played` — aceitável).

### Fluxo: desinstalar

- Menu **⋮** do jogo → **Desinstalar** → diálogo de confirmação com caixa
  **"Apagar também os saves"** (desmarcada; só aparece se `save_dir` for conhecido).
- Se há `uninstaller` (`unins000.exe`), roda com `/VERYSILENT /SUPPRESSMSGBOXES`;
  depois apaga o que sobrar da pasta. Senão, apaga a pasta.
- Remove: entrada em `bottle.yml`, `.desktop`, cache de arte, entrada da biblioteca.
- **Saves de jogos Unity**: `<pasta>_Data/app.info` tem duas linhas (empresa, produto) →
  `drive_c/users/<user>/AppData/LocalLow/<empresa>/<produto>`.
  Ex.: Obra Dinn → `LocalLow/3909/ObraDinn`; Am I Nima → `LocalLow/HO! Games/Am I Nima`.
- **O que o hub pode apagar/alterar** (lista fechada; qualquer outro caminho é recusado no código):
  - pastas de jogos dentro de `drive_c` da garrafa (nunca `drive_c` inteiro, `windows/` ou `users/` — exceto o `save_dir` quando a caixa estiver marcada);
  - `~/.local/share/game-hub/` (biblioteca, arte);
  - `.desktop` **criados pelo hub** (marcados com `X-GameHub-Id=<id>`) e, uma única vez na importação, os dois atalhos manuais `obra-dinn.desktop` e `am-i-nima.desktop`;
  - a entrada do jogo em `bottle.yml` (edição, com backup `bottle.yml.gamehub.bak` antes);
  - **cópias de instaladores que o próprio hub fez** em `~/Games/Instaladores` (registradas na biblioteca), apagadas após instalação bem-sucedida. Arquivos que o usuário colocou lá, ou os originais em qualquer lugar, nunca são apagados.

### Capas (download automático, sem chave)

- Busca: `https://store.steampowered.com/api/storesearch/?term=<nome>&l=english&cc=US`
  → primeiro item cujo nome não contém "Soundtrack"/"DLC" e que casa razoavelmente com o
  nome procurado. Testado: Obra Dinn → 653530, Am I Nima → 3224600.
- Imagens da CDN: `https://cdn.cloudflare.steamstatic.com/steam/apps/<appid>/`
  `library_600x900.jpg` (capa), `library_hero.jpg` (banner), `logo.png` (logo sobre o banner),
  `header.jpg` (fallback). Todas retornaram 200 para os dois jogos.
- Cache em `~/.local/share/game-hub/art/<id>/`.
- Fallback sem resultado: ícone extraído do `.exe` (ou do `.ico` na pasta) sobre um fundo
  neutro; o usuário pode trocar a imagem pelo menu ⋮ → **Trocar capa**.
- Só o **nome do jogo** é enviado para a Steam.

### Interface (direção C)

- `Adw.ApplicationWindow`, tema escuro (forçado via `Adw.StyleManager`), barra de título
  com **+** à esquerda e menu à direita.
- **Banner (hero)**: imagem `library_hero` cobrindo a largura, leve movimento lento de
  pan/zoom (Ken Burns, ~20 s, ida e volta), degradê escuro da esquerda; logo do jogo
  (`logo.png`) em vez de texto quando houver; rótulo pequeno "Continuar jogando";
  botão **Jogar** claro e sólido.
- **Prateleira**: capas 2:3 em linha com rolagem horizontal; no hover sobem alguns pixels
  com curva de mola; ▶ aparece no hover; último item é "+ Adicionar".
- **Estado vazio**: `Adw.StatusPage` "Arraste um jogo aqui ou clique em +".
- **Instalando**: capa provisória na prateleira com barra/indicador de progresso.
- Paleta neutra (cinzas do libadwaita) com acento claro creme (`#e8e3d3`) — sem roxo, sem neon.
- Animações com `Adw.TimedAnimation`/`Adw.SpringAnimation` e transições CSS do GTK.

### Execução e distribuição

- Roda a partir do código em `~/Projetos/game-hub`; o hub instala o seu próprio
  `.desktop` em `~/.local/share/applications` para aparecer no menu.
- Sem Flatpak: o hub precisa chamar `flatpak run` e mexer em `~/.var/app/...`, o que o
  sandbox atrapalharia.

### Testes

- `pytest` para o núcleo: limpeza de nome, detecção instalador/portátil (com `.exe`
  falsos contendo as assinaturas), pontuação do exefinder, biblioteca JSON, edição de
  `bottle.yml`, parsing do `app.info`, escolha do resultado da Steam (com respostas gravadas).
- `bottles-cli` e rede são substituídos por fakes nos testes.
- Nome da garrafa é configurável (`~/.config/game-hub/config.json`, padrão "Jogos").
- Verificação manual final em uma **garrafa de teste descartável** ("JogosTeste", criada com as
  mesmas configurações: runner `sys-wine-11.0`, LAA, DPI 144): instalar o repack do Obra Dinn
  em modo silencioso, jogar, desinstalar, e apagar a garrafa de teste. Na garrafa real "Jogos"
  só se testa a importação dos 2 jogos existentes e o "Jogar".
- Ids/nomes duplicados: se o slug ou o nome no Bottles já existir, acrescenta sufixo (`-2`).

## Decisões tomadas por mim (Claude), não pelo usuário

- Garrafa única "Jogos" para todos os jogos.
- Cópia (reflink) em vez de mover os arquivos originais.
- Confirmação de 1 clique antes de instalar (evita instalar com nome/tipo errado).
- Tema escuro forçado; acento creme.
- Fonte de arte: Steam pública (sem chave) em vez de SteamGridDB.
- Destino de instalação `C:\Games\<Nome>` para jogos novos.
- Lista fechada do que pode ser apagado; cópias de instalador feitas pelo hub são apagadas após instalar.
- Escolher só o `setup.exe` copia a pasta-mãe (ou só os arquivos relacionados, se a pasta for genérica).
- Teste completo numa garrafa descartável, não na "Jogos".

## Deixado para quem implementar

- Nome final do app e ícone.
- Detalhes de layout (tamanhos, espaçamentos, durações exatas das animações).
- Como detectar o fim do jogo se `bottles-cli run` deixar de bloquear (fallback: `pgrep`).
