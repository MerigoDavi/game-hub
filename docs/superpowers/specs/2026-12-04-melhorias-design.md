# Game Hub — melhorias v0.2 (design)

Origem: lista de melhorias aprovada pelo usuário em 2026-12-04 (itens 1–19), exceto
"Ampliar alcance" (emuladores, importar de outras fontes). Mais um requisito novo:
**todo jogo roda com o máximo do hardware por padrão** — sem limites de recursos.

## Requisitos

### Desempenho máximo (P)
- P1. A garrafa usa por padrão: `gamemode: true`, `discrete_gpu: true` (GPU dedicada em
  notebooks híbridos), `dxvk: true`, `vkd3d: true`, `sync: ntsync` se o host tem
  `/dev/ntsync`, senão `fsync`; env `WINE_LARGE_ADDRESS_AWARE=1`.
- P2. Aplicado ao criar a garrafa (setup) e, de forma aditiva, a uma garrafa existente na
  abertura do hub (só o que falta; nunca desliga nada que o usuário ligou; avisa uma vez).
- P3. Enquanto um jogo roda, o hub segura o perfil de energia "performance"
  (D-Bus `org.freedesktop.UPower.PowerProfiles.HoldProfile`, fallback `net.hadess.PowerProfiles`)
  e solta ao fechar. Sem o serviço, segue sem erro.
- P4. Nenhum limite de memória/CPU é aplicado em lugar nenhum.

### Itens
1. Fila de instalação persistente: sobrevive a fechar o hub e continua na próxima abertura.
2. Cancelar a instalação em andamento (automática e manual); limpa cópia temporária e pasta parcial.
3. Detecção de .exe em pastas fundas (Unreal `Binaries/Win64`), e `install_dir` = raiz do jogo.
4. Diagnóstico quando o jogo fecha logo ao abrir: dicas a partir dos logs (Bottles/Wine, Unity).
5. Versão do Wine (runner): é da garrafa no Bottles; fica em "Preferências da garrafa" com aviso
   de que vale para todos os jogos.
6. Por jogo: gamemode, GPU dedicada, DXVK, VKD3D, FSR, variáveis de ambiente e argumentos.
7. Por jogo: modo offline (sem internet) — `flatpak run --unshare=network`.
8. Por jogo: MangoHud (FPS na tela) — instala a extensão Flatpak do MangoHud se faltar.
9. Dependências comuns (vcredist, .NET, DirectX, fontes) com um botão, via Bottles.
10. Tempo jogado e "jogado por último"; ordenar por Recentes / Nome / Tempo jogado.
11. Busca, favoritos e categorias fixas: Jogando, Quero jogar, Terminados.
12. Backup de saves: exportar/importar .zip; opcionalmente copiar para uma pasta de
    sincronização após cada sessão.
13. Trocar a capa por um arquivo; buscar capas no SteamGridDB (chave opcional na config).
14. Espaço em disco: tamanho por jogo, total, aviso antes de instalar sem espaço.
15. Modo sofá: tela cheia navegável por controle (libmanette, opcional).
16. Teste de controle: botões ao vivo (libmanette) + abrir o `joy.cpl` do Wine.
17. Aviso de atualização: confere a Release mais nova no GitHub uma vez por dia (desligável).
18. Repositórios: AUR, Copr e fonte para PPA preparados; publicação depende de contas do dono.
19. Tradução para inglês (gettext); português continua o padrão.

### Adicionados em 2026-12-05 (pedido do usuário)
20. Importar save: além do .zip exportado pelo hub, aceitar uma pasta ou arquivos soltos
    (ex.: save baixado ou vindo de outro PC) e colocá-los na pasta de save do jogo.
21. Conquistas no estilo Steam: lista por jogo (ícone, nome, descrição, data, % global),
    progresso no card ("12/40") e aviso na hora em que uma conquista é desbloqueada.
    Fonte: os arquivos de conquistas que os próprios jogos/emuladores de Steam gravam
    na garrafa (Goldberg/GSE `achievements.json`, CODEX/RUNE `achievements.ini`);
    metadados (nome, descrição, ícones) da página pública da Steam pelo appid, com a
    chave da Steam Web API opcional para o esquema completo. Só leitura: o hub nunca
    desbloqueia nem altera conquistas.
