# Configuração

Tudo vem de variáveis de ambiente. O `.env` na raiz do projeto preenche o que
não estiver definido no ambiente — **o ambiente sempre vence**, e é isso que
permite ao container apontar `OBSIDIAN_VAULT=/vault` sem que o `.env` do
projeto (que traz o caminho do host) sobrescreva de volta.

```bash
cp .env.example .env
$EDITOR .env
./dlb.sh dev doctor      # confere vault, LLM e acesso ao Discord
```

## O Discord (a única parte manual)

**1. Criar o bot.** <https://discord.com/developers/applications> →
*New Application* → aba *Bot* → *Reset Token* e copie.

**2. Ligar o Message Content Intent.** Mesma aba *Bot* → *Privileged Gateway
Intents* → **Message Content Intent**. Sem isso o campo `content` das mensagens
chega vazio e o pipeline acha zero link num canal cheio deles.

**3. Convidar para o servidor.** Aba *OAuth2 → URL Generator*, escopo `bot`, e
exatamente três permissões:

| Permissão | Bit | Para quê |
|---|---|---|
| View Channel | 1024 | abrir o canal |
| Read Message History | 65536 | ler mensagens passadas — é o que o `sync` faz |
| Add Reactions | 64 | marcar ✅ / 📚 |

Soma: **66624**. Nada além disso — o bot só lê.

**4. Se o canal for privado**, entrar no servidor não basta. Botão direito no
canal → *Editar canal* → *Permissões* → **Adicionar membros ou cargos** →
escolha o bot → marque *Ver canal*, *Ler histórico de mensagens* e *Adicionar
reações*.

**5. Pegar o id do canal.** Discord → Configurações → Avançado → **Modo
desenvolvedor** ligado; botão direito **no canal** (não no servidor) → *Copiar ID*.

> **Token de usuário.** O código aceita `DISCORD_TOKEN_TYPE=user` para ler canais
> aos quais só você tem acesso, mas automatizar uma conta pessoal viola os Termos
> de Serviço do Discord e pode banir a conta. Use bot.

## Variáveis da aplicação

Lidas por `config.py`. Valem no host e dentro do container.

### Discord

| Variável | Padrão | O quê |
|---|---|---|
| `DISCORD_TOKEN` | — | **obrigatória.** Token do bot |
| `DISCORD_TOKEN_TYPE` | `bot` | `bot` ou `user` |
| `DISCORD_CHANNEL_IDS` | — | **obrigatória.** Ids separados por vírgula |
| `DISCORD_CHANNEL_NAMES` | — | apelidos legíveis: `id:nome,id:nome`. Usado no nome dos arquivos |
| `DISCORD_GUILD_IDS` | não | A que servidor cada canal pertence: `id_canal:id_servidor`. Só o `migrar` usa — o `sync` descobre pela API. |

### Vault

| Variável | Padrão | O quê |
|---|---|---|
| `OBSIDIAN_VAULT` | `~/Documents/Obsidian/vault` | Raiz do vault. `~` é expandido |
| `TIMEZONE` | `UTC` | Define a virada do dia. **Declare o seu**: com o padrão, um link postado às 22h em `America/Sao_Paulo` cai no dia seguinte |

### LLM

| Variável | Padrão | O quê |
|---|---|---|
| `LLM_BACKEND` | `claude-cli` | `claude-cli` · `anthropic` · `none` |
| `LLM_MODEL` | `claude-opus-5` | Modelo usado na classificação |
| `CLAUDE_BIN` | `claude` | Caminho do binário, se não estiver no `PATH` |
| `ANTHROPIC_API_KEY` | — | Só para `LLM_BACKEND=anthropic` |

| Backend | Como funciona |
|---|---|
| `claude-cli` | Chama `claude -p --output-format json`. Usa seu login existente, **sem API key** |
| `anthropic` | SDK oficial + `ANTHROPIC_API_KEY`. Requer `pip install anthropic` |
| `none` | Sem LLM: usa título e descrição da página. Bom para `--dry-run` e teste |

### Síntese de período

| Variável | Padrão | O quê |
|---|---|---|
| `SINTESE_BACKEND` | `codex` | `codex` · `claude-cli` · `anthropic` |
| `CODEX_BIN` | `codex` | Caminho do binário do Codex CLI |
| `SINTESE_MODEL` | — | Vazio usa o padrão do backend |
| `SINTESE_TIMEOUT` | `900` | Segundos por chamada |

O padrão é `codex` e não `claude-cli` **de propósito**: são duas assinaturas
diferentes, e o `docker/scheduler.sh` já vive a tensão entre a grade de 6h e a
janela de uso de 5h da Claude. A classificação diária é o gasto que não pode
esperar; a síntese semanal é uma chamada por semana e pode sair de outra fila.

O `codex exec` é chamado com `--output-schema`, o que faz o modelo devolver JSON
válido sem cerca — mas a validação em `sintese.py` continua, porque a fronteira do
LLM é porteiro obrigatório neste projeto, não confiança.

#### Codex no servidor (container)

Três coisas precisam estar certas, e cada uma sozinha derruba a síntese e a busca:

1. **Binário nativo em caminho fixo.** O `codex` instalado pelo npm é um script
   Node, e o container não tem Node. O `bin/refresh-claude.sh` (cron a cada 30 min)
   copia o ELF estático do pacote para `bin/codex`. No `.env` do servidor:
   `CODEX_BIN=/opt/discord-link-brain/bin/codex`. Não use só `codex`: instalado
   via nvm, ele não está no PATH do deploy por ssh nem do cron.
2. **Login feito uma vez, no host.** O servidor não tem navegador, então use o
   login por código de dispositivo:
   ```bash
   codex login --device-auth     # abre um código para digitar no navegador de outra máquina
   codex login status            # deve dizer "Logged in using ChatGPT"
   ```
   O login fica em `~/.codex/auth.json`. Com conta ChatGPT, o token de acesso
   expira, mas o refresh token renova sozinho a cada uso; só volta a pedir login
   se a sessão for revogada (troca de senha, "sair de todos os dispositivos") ou se
   o refresh token expirar por muito tempo sem uso. Com chave de API
   (`printenv OPENAI_API_KEY | codex login --with-api-key`), não expira nunca.
3. **`~/.codex` montado com escrita.** O compose monta essa pasta em
   `/home/dlb/.codex` sem `:ro` justamente para o token renovado dentro do
   container ser gravado de volta no host. Montar somente-leitura faz o login
   "vencer" na primeira renovação.

### Enriquecimento

| Variável | Padrão | O quê |
|---|---|---|
| `ENRICH_LINKS` | `1` | Abrir as páginas para descobrir do que tratam |
| `ENRICH_TIMEOUT` | `10` | Segundos por página |

### Notas atômicas

| Variável | Padrão | O quê |
|---|---|---|
| `LINK_NOTES` | `1` | Escrever uma nota por link em `50_LINKS/` |

Com `LINK_NOTES=1` o bullet do diário fica magro e aponta para a nota; com `0` ele
continua rico, com resumo e conceitos embutidos, como era antes da camada existir.
Desligar não apaga nada do que já foi escrito.

#### O link para a mensagem original

`GET /channels/{id}/messages` **não** devolve `guild_id` em cada mensagem. O `sync`
resolve isso com uma consulta por canal por execução; o `migrar` é offline por
desenho e depende de `DISCORD_GUILD_IDS`.

Sem essa config, captura antiga fica com `channels/@me/...` — que não abre num canal
de servidor. Com ela, `dlb migrar --force` reconstrói o link certo nas notas de
`50_LINKS/`. As notas de `10_FONTES/` **continuam** com o valor como foi capturado:
a fonte não se corrige (invariante 9 do ESQUEMA), a correção mora na camada derivada.

A pasta `50_LINKS/` **não** entra em `validate_vault()`: um vault que ainda não foi
emendado continua funcionando, e a pasta é criada na primeira escrita. Mas antes de
ligar isto num vault novo, emende o `90_META/ESQUEMA.md` dele — `tipo: link` e as
propriedades `triagem`, `dominio` e `categoria` precisam estar registradas.

### Falar no Discord

| Variável | Padrão | O quê |
|---|---|---|
| `DISCORD_POST_ENABLED` | `0` | O bot pode enviar mensagem |
| `RESPONDER_PREFIX` | `?buscar` | Gatilho no canal (`?b` também vale) |
| `RESPONDER_INTERVALO` | `60` | Segundos entre voltas do laço |
| `RESPONDER_MAX_POR_HORA` | `10` | Teto de chamadas de modelo por hora |
| `RESPONDER_MAX_PERGUNTA` | `500` | Caracteres aceitos na pergunta |
| `RESPONDER_CHANNEL_IDS` | = `DISCORD_CHANNEL_IDS` | Onde vigiar perguntas |
| `RESPONDER_EMOJI` | `💬` | Respondida |
| `RESPONDER_PENDENTE_EMOJI` | `⏳` | Vista, pensando |
| `RESPONDER_ERRO_EMOJI` | `❌` | Recusada ou falhou |

**A permissão muda de 66624 para 68672** (soma *Enviar mensagens*, 2048).
Reconvide o bot ou marque a permissão no canal, e confira com
`dlb doctor --testar-envio` — ele posta uma linha e apaga em seguida.

*Enviar links incorporados* **não** é necessária: toda URL sai como `<url>`, o que
suprime a prévia do Discord.

Postar é opt-in porque a assimetria é real: escrita no vault é idempotente e
corrigível reexecutando; mensagem que outro humano leu, não é.

**As marcas do responder são um vocabulário separado** de `PROCESSED_EMOJI`/
`DUPLICATE_EMOJI`. Se colidissem, uma pergunta que contivesse um link seria pulada
pelo `sync` para sempre, e uma mensagem arquivada não poderia mais ser perguntada.
`Config.validar_marcas()` levanta erro na colisão, e o `doctor` mostra.

### Busca no acervo

| Variável | Padrão | O quê |
|---|---|---|
| `BUSCA_BACKEND` | `lexico-llm` | Como ranquear (`embeddings` quando doer) |
| `BUSCA_MODEL_BACKEND` | `codex` | Quem responde: `codex` · `claude-cli` · `anthropic` |
| `BUSCA_MAX_CHARS` | `120000` | Orçamento de prompt |

Sem embeddings, e a conta é simples: 70 notas somam ~33 mil caracteres. O corpus
inteiro cabe num prompt com folga, e mandar tudo tem recall estritamente melhor que
top-k — não existe `k` para errar. O `doctor` imprime o corpus contra o orçamento;
quando passar de 100%, é o momento medido de escrever `_ranquear_embeddings`.

### Ressurgimento e temas

| Variável | Padrão | O quê |
|---|---|---|
| `RESSURGIR_DIAS` | `30` | Idade mínima do link |
| `RESSURGIR_N` | `3` | Quantos por dia |
| `RESSURGIR_CARENCIA` | `180` | Dias antes de o mesmo link poder voltar |
| `RESSURGIR_RESUMO_MAX` | `220` | Caracteres de resumo na mensagem |
| `RESSURGIR_CANAL` | primeiro de `DISCORD_CHANNEL_IDS` | Onde postar o ressurgimento |
| `DLB_RESSURGIR` | `0` | Automático, uma vez por dia (container) |
| `TEMAS_LIMIAR` | `8` | Links para um conceito ser "tema maduro" |
| `TEMAS_IGNORAR` | lista embutida | Plataformas a descartar do ranking |

#### Os três canais fazem coisas diferentes

| Variável | O canal serve para |
|---|---|
| `DISCORD_CHANNEL_IDS` | o **sync lê** links para arquivar |
| `RESPONDER_CHANNEL_IDS` | o **responder lê** `?buscar` — e responde **ali mesmo** |
| `RESSURGIR_CANAL` | o bot **posta sozinho**, uma vez por dia |

Não é "pergunta aqui, resposta ali": a resposta sai como reply no mesmo canal da
pergunta. O que se separa é **função**, não sentido.

Separar `RESSURGIR_CANAL` serve para o ressurgimento — a única coisa que posta sem
gatilho seu — não sujar o canal de captura, que é o registro cronológico do que você
guardou. E porque três links por dia numa aba que você não abre de manhã é o mesmo
que não postar.

O link dentro da mensagem de ressurgimento **não** volta para a captura: mensagem de
bot é descartada por padrão, e mesmo com `--include-bots` a URL já está em
`10_FONTES` e o dedup a barra. Há teste para as duas barreiras.

#### Variáveis internas do container

`DLB_MODE`, `DLB_HEARTBEAT` e `DLB_HEARTBEAT_RESPONDER` são postas pelo
`docker-compose.yml`, não por quem edita o `.env` — por isso ficam fora do
`.env.example`. Defini-las à mão só faz sentido rodando `python -m dlb responder`
solto no host e querendo um arquivo de heartbeat.

Há um teste (`TestEnvExampleNaoFicaParaTras`) que falha se uma variável nova for
lida pelo código sem aparecer no `.env.example` e aqui. Documentação some do radar;
teste não.

### Marcação no Discord

| Variável | Padrão | O quê |
|---|---|---|
| `MARK_PROCESSED` | `1` | Reagir nas mensagens resolvidas |
| `PROCESSED_EMOJI` | `✅` | "entrou no vault agora" |
| `DUPLICATE_EMOJI` | `📚` | "você já tinha isto" |

Para o pipeline, **qualquer uma das duas** significa "mensagem resolvida". A
distinção é para o seu olho. Reação de humano nunca conta — só a do próprio bot.

Booleanos aceitam `0`, `false`, `no` como falso; qualquer outra coisa é
verdadeiro.

## Variáveis do container

Lidas pelo `docker-compose.yml` e pelo `docker/scheduler.sh`. Não valem fora do
Docker.

### Agendamento

| Variável | Padrão | O quê |
|---|---|---|
| `DLB_SYNC_EVERY_HOURS` | `6` | De N em N horas **ancorado na meia-noite** |
| `DLB_SYNC_AT` | — | `HH:MM` uma vez por dia (usado só se `EVERY_HOURS` estiver vazio) |
| `DLB_SYNC_INTERVAL` | — | Segundos corridos, sem ancoragem. Vence os dois acima |
| `DLB_SYNC_ARGS` | — | Flags extras para o `sync`, ex.: `--no-enrich` |
| `DLB_RUN_ON_START` | `1` | Roda uma vez ao subir |
| `PAINEL_TOKEN` | — | Senha do painel. Vazio = sem auth (exceto com `PAINEL_NOSTR_NPUBS`) e só em `127.0.0.1` |
| `PAINEL_NOSTR_NPUBS` | — | Lista de chaves públicas Nostr (`npub1...` ou hex 64 chars) autorizadas a autenticar no painel via Amber (NIP-55) ou extensão NIP-07 |
| `PAINEL_HOSTS` | — | Nomes extras aceitos no `Host` (MagicDNS completo, domínio de proxy) |
| `PAINEL_CHAT_MAX_POR_HORA` | `20` | Chamadas de modelo por hora que o chat do painel pode fazer |
| `PAINEL_CHAT_ESPERA_S` | `120` | Quanto uma pergunta espera **na fila** do painel (não é timeout do modelo — esse é o `SINTESE_TIMEOUT`) |
| `DLB_HEALTH_TOLERANCE` | `28800` | Segundos sem sync bem-sucedida até `unhealthy` (8h) |
| `DLB_RESPONDER_HEALTH_TOLERANCE` | `300` | O mesmo para o `responder`, cuja volta é de 60 em 60 s |
| `DLB_HEARTBEAT` | `/app/.state/heartbeat` | Arquivo que o healthcheck lê |

Precedência: `INTERVAL` > `EVERY_HOURS` > `AT`.

Para usar `DLB_SYNC_AT`, `DLB_SYNC_EVERY_HOURS` precisa ficar **vazio** no `.env`
(`DLB_SYNC_EVERY_HOURS=`), e não apenas ausente — ausente faz o compose aplicar o
padrão `6`, que vence o `AT` pela precedência acima. `python3 -m dlb painel` avisa
na tela de agenda quando o `AT` está definido e sendo ignorado.

### Histórico

| Variável | Padrão | O quê |
|---|---|---|
| `DLB_BACKFILL` | `0` | Depois de cada sync, mastigar um pedaço do passado |
| `DLB_BACKFILL_DAYS` | `2` | Dias de histórico por execução |
| `DLB_SINTESE` | `0` | 1 = síntese semanal automática |
| `DLB_SINTESE_DIA` | `1` | Dia da semana: 1=segunda … 7=domingo |
| `DLB_SINTESE_MES` | `0` | 1 = no dia 1 do mês, também faz o rollup mensal |

### Caminhos do host (o wrapper resolve sozinho)

O `./dlb.sh` calcula tudo isto a partir do `.env` e do seu `id`. Você só precisa
exportar à mão se for chamar `docker compose` direto.

| Variável | De onde sai |
|---|---|
| `DLB_HOST_VAULT` | `OBSIDIAN_VAULT` do `.env`, com o `~` expandido |
| `DLB_DEV_VAULT` | igual ao anterior, ou uma cópia que você indicar |
| `DLB_DEV_VAULT_MODE` | `ro` por padrão; `rw` com `./dlb.sh dev --rw` |
| `DLB_UID` / `DLB_GID` | seu `id -u` / `id -g` |
| `DLB_CLAUDE_BIN` | `readlink -f` do binário do `claude` |
| `DLB_CLAUDE_HOME` | `~/.claude` — só montado se `LLM_BACKEND=claude-cli` |
| `MINDWALK_BIN` | opcional, para `./dlb.sh map` |

## Conferindo

```bash
./dlb.sh dev doctor
```

```
vault           /vault
                estrutura OK (10_FONTES, 20_WIKI, 30_MOC, 40_DIARIO, 90_META)
llm backend     claude-cli (modelo claude-opus-5)
fuso            UTC
enriquecimento  ligado
marcação        ✅ arquivado agora · 📚 já documentado  (precisa de 'Adicionar reações')
canal 1422…000  OK — #🔗_links
cursor 1422…000 last_message_id=1538… last_run=2026-08-17T21:54:34+00:00

OK
```

`OK` no fim significa que dá para rodar. Qualquer linha com `FALHA` diz o que
está faltando.
