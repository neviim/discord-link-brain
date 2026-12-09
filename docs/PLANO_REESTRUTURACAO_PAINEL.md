# Plano Unificado de Reestruturação — Painel Operacional (`/`)

**Data:** 09/12/2026 · **Base:** branch `master` (`b115c23`)  
**Escopo:** Reestruturar a página operacional clássica `/` (servida por `dlb/painel.py`) para torná-la mais eficiente no servidor, mais fluida em tempo real e visualmente alinhada ao novo **LinkBrain Observatory** (`/app/`), mantendo **zero dependências externas**, **CSP estrita** e **100% de compatibilidade com os 898 testes atuais**.

---

## 1. Governança e Divisão de Papéis

Este plano foi elaborado de forma coordenada entre três frentes complementares:

| Frente | Responsável | Entrega neste planejamento |
|---|---|---|
| **Coordenação & Integração** | Antigravity (Coordenador) | Conciliação entre restrições técnicas e propostas visuais, garantia de contratos de teste, construção do plano unificado e entrega do protótipo gráfico interativo. |
| **Arquitetura, Eficiência & Testes** | **Claude** | Auditoria de custo por requisição em `dlb/painel.py`, `painel_dados.py`, `journal.py` e `painel.js`; mapeamento dos invariantes da suíte (898 testes); estratégia de atualização parcial por fragmentos HTML + SSE; roteiro em 4 fases e rollout seguro. |
| **Pesquisa de Design, UX & DataViz** | **Codex** | Diagnóstico visual comparativo (`/` vs `/app/`), definição do design system unificado (*Obsidian Telemetry* + *Studio Paper*), wireframes Bento responsivos (Desktop/Tablet/Mobile), evolução dos 5 gráficos SVG e especificação da demonstração gráfica. |

---

## 2. Diagnóstico Unificado da Página Atual (`/`)

### 2.1 Diagnóstico Visual e de Experiência (Codex)

A página atual já possui disciplina semântica acima da média (HTML acessível, SVGs sem ruído, texto de apoio claro), mas ainda se comporta como uma tela administrativa genérica em contraste com a maturidade visual do `/app/`:

- **Hierarquia plana:** KPIs, alertas do Gestor, gráficos, pendências e bloco "Agora" competem com peso visual parecido — o operador leva mais tempo para localizar a próxima ação.
- **Grade homogênea:** `main` travado em `1100px` com `auto-fit` uniforme desperdiça largura útil em desktop e não cria contraste de escala entre o número principal, o ritmo de 30 dias e os quadros comparativos.
- **Saúde fragmentada:** status do agendador, responder, próximo ciclo e versão de build aparecem espalhados em KPIs e rodapé em vez de uma faixa contínua de telemetria.
- **Responsabilidades misturadas visualmente:** os dados já separam pendências de *"você"* e do *"pipeline"*, mas ambos compartilham a mesma tabela.
- **Tema sem controle manual:** `/` depende apenas de `prefers-color-scheme`, sem o seletor `Escuro / Claro / Sistema` presente em `/app/`.
- **SVGs funcionais, porém áridos:** cor chapada, sem profundidade sutil, sem feedback de hover/foco via CSS e sem `<title>` descritivo na raiz de cada gráfico.

### 2.2 Diagnóstico Técnico e de Eficiência (Claude)

Cada `GET /` hoje executa trabalho redundante em disco e o tempo real força recargas completas desnecessárias:

| Gargalo atual | Custo observado hoje | Onde ocorre |
|---|---|---|
| Listagem de `.state/runs/` | **5× por requisição** (`4×` em `ultimos()` + `1×` em `execucoes(24)`) | `dlb/painel.py`, `dlb/journal.py` |
| `stat()` em todas as notas do vault | **2× por requisição** (`links()` + `painel_dados.versao()`) | `dlb/painel_dados.py` |
| Leitura e parse do `.env` | **2× por requisição** (`_agenda_curta()` + `diagnostico_config()`) | `dlb/painel.py` |
| `resumo(entradas)` | Passada extra fora do cache por versão do acervo | `dlb/painel.py` |
| Pulso SSE `/api/ao-vivo` | Recalculado **por cliente conectado** a cada 5 s (`N` abas = `2N` varreduras) | `dlb/painel.py` |
| Atualização no cliente | `location.reload()` recarrega página inteira, derruba SSE e ignora `lock`/`chat_ocupado` | `dlb/static/painel.js` |
| Estáticos `/static/*` | `Cache-Control: no-store` global impede `304 Not Modified` para CSS/JS | `dlb/painel.py` |

---

## 3. Decisões de Conciliação (Coordenador)

Ao cruzar a especificação visual do **Codex** com o mapa de testes auditado pelo **Claude**, cinco regras técnicas ficam travadas desde o início para evitar regressões:

1. **Gridlines e acabamento dos SVGs sem quebrar `tests/test_dashboard.py`:**
   - `test_dashboard.py` verifica que `colunas(20)` possui **exatamente 20 `<rect>`** e **nenhum atributo `stroke=` inline** nos elementos SVG.
   - **Decisão:** linhas de grade sutis em `colunas` usam exclusivamente `<line class="viz-grade">` (com `stroke` definido no CSS, nunca em atributo SVG); preenchimentos com gradiente usam `<defs><linearGradient>` com IDs únicos por gráfico; `barras` não adiciona `<rect>` extras de trilho quando isso alterar a contagem esperada.
2. **CSP estrita e zero inline:**
   - A política `default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; form-action 'self'` permanece intacta.
   - **Decisão:** zero atributos `style=`, zero handlers `on*=` e zero `<script>` inline. Todo estado visual (tema, hover, foco, destaque de região SSE) é dirigido por classes CSS e atributos `data-*`.
3. **Contratos de cache e cabeçalhos preservados:**
   - `test_cabecalhos_de_seguranca_e_de_cache` exige `Cache-Control: no-store` exato em `/`.
   - **Decisão:** `/` e `/api/*` mantêm `Cache-Control: no-store`; `ETag` + `Cache-Control: no-cache` (`304`) aplica-se a `/static/*`, e `If-None-Match` em memória aplica-se aos fragmentos `/api/painel/fragmentos`.
4. **Contratos de CSS, envelope e `MENU`:**
   - `test_painel.py` verifica a presença do token `--acento` em `painel.css`; `test_render.py` fixa `href="..." class="ativo"` na navegação; `test_clone_novo.py` exige que toda rota em `MENU` renderize `<main>` + `alertas-config`.
   - **Decisão:** `--acento` continua existindo (mapeado ao novo token semântico primário); a nova versão nasce em `/preview` (fora do `MENU`, autenticada e passando por `_pagina`) antes da virada de `/`.
5. **Cache sempre por assinatura de disco, nunca por TTL:**
   - Respeitando a invariante arquitetural de `Estado`, todo cache novo usa `(mtime_ns, size, ino)` ou `mtime_ns` do diretório `runs/` — garantindo invalidação imediata quando o disco muda.

---

## 4. Direção de Design — "LinkBrain Operational Cockpit" (Codex)

### 4.1 Identidade Unificada com `/app/`

- **Modo Escuro — Obsidian Telemetry:** superfícies azul-negras (`#070A10` → `#0D121C` → `#121927`), ciano (`#22D3EE`) para atividade/série nominal e cores quentes reservadas estritamente a exceções operacionais.
- **Modo Claro — Studio Paper:** papel levemente quente (`#F3F2EC`), cartões brancos (`#FFFFFF`), tinta azul-ardósia (`#0F172A`) e azul técnico (`#0284C7`) de alta legibilidade.
- **Controle de tema em 3 estados:** `data-theme="system" | "dark" | "light"` no `<html>`, com persistência via `localStorage` em `painel.js` e fallback automático para `prefers-color-scheme` quando sem JS.

### 4.2 Tokens CSS Principais

| Token | Obsidian Telemetry (Escuro) | Studio Paper (Claro) | Papel |
|---|---|---|---|
| `--bg-canvas` | `#070A10` | `#F3F2EC` | Fundo da página |
| `--bg-surface` | `#0D121C` | `#FFFFFF` | Cartões principais |
| `--bg-surface-2` | `#121927` | `#F8F7F2` | Sub-blocos e faixas internas |
| `--bg-elevated` | `#172033` | `#EEECE4` | Barra de saúde e estados hover |
| `--text-primary` | `#F1F5F9` | `#0F172A` | Títulos e métricas |
| `--text-secondary` | `#9FB0C8` | `#475569` | Textos de apoio |
| `--text-muted` | `#64748B` | `#64748B` | Metadados e eixos |
| `--acento` / `--series-nominal` | `#22D3EE` | `#0284C7` | Acento da UI e série nominal |
| `--status-ok` | `#34D399` | `#059669` | Saudável / concluído |
| `--status-atencao` | `#FBBF24` | `#B45309` | Atenção / fila acumulada |
| `--status-alerta` | `#FB7185` | `#BE123C` | Falha / incidente crítico |
| `--status-rodando` | `#38BDF8` | `#0369A1` | Execução / lock ativo |

**Rampa ordinal de Triagem (4 etapas, sempre com legenda textual):**
- **Escuro:** Inbox `#356A8A` · Lido `#4B89AD` · Aplicado `#73B7D8` · Descartado `#A7D6EA`
- **Claro:** Inbox `#5D7890` · Lido `#426883` · Aplicado `#2A5876` · Descartado `#163F5A`

### 4.3 Arquitetura Bento do Novo Cockpit (`Desktop 1440px`)

```text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ ◉ LINKBRAIN / OPERAÇÕES   Painel · Estado · Execuções · Agenda · Acervo · Chat · Config │
│                                                    [Tema ☾/☀] [Observatório /app/ ↗]   │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ ● AO VIVO  ·  Geral: Saudável  ·  Agendador 12s  ·  Responder 8s  ·  Próx. 14:30  v2.0.0│
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ GESTOR (largura total)                                                   [Ver estado →] │
│ ✓ Tudo sob controle · Sem alertas acionáveis · Leitura do acervo: 0,2 ms                │
│ (Em incidente: vira cartão dominante com severidade, evidência e 1 ação primária)       │
├────────────────────────────────────┬─────────────────────────────────────────────────────┤
│ ACERVO TOTAL                       │ RITMO DE CAPTURA · últimos 30 dias                  │
│ 1.284                              │        ▂ ▅ ▃ ▇ ▅ ▄ ▆ ...                            │
│ desde 03 mai · 84 dias ativos      │ 42 notas na janela · +18% vs. 30d anteriores        │
│ ─────────────────────────────────  │                                                     │
│ 7 dias: 42 · Hoje: 5 · Triado: 78% │                                                     │
├────────────────────────┬───────────┴─────────────────────────┬───────────────────────────┤
│ TRIAGEM                │ CATEGORIAS                          │ DOMÍNIOS                  │
│ ████ ███ ███ ░░        │ vídeo      █████████ 34             │ youtube.com █████████ 39  │
│ Inbox · Lido · Aplic.  │ artigo     ██████ 18                │ github.com  ██████ 17     │
│ [────── 78% ────────]  │ ferramenta █████ 14                 │ arxiv.org   ████ 12       │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ EXECUÇÕES RECENTES                                         24 runs · antigo → recente   │
│ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■ ■                                         │
│ ✓ 21 concluídas   ! 2 recusadas   × 1 falhou   ◌ 0 rodando                              │
├──────────────────────────────────────────┬───────────────────────────────────────────────┤
│ ESPERANDO VOCÊ                           │ ESPERANDO O PIPELINE                          │
│ 18 notas para triagem        [Abrir →]   │ 1 canal com histórico incompleto   [Ver →]   │
│  3 conceitos sem página      [Abrir →]   │ Responder normal · próximo ciclo 14:30        │
└──────────────────────────────────────────┴───────────────────────────────────────────────┘
```

- **Tablet (768–1199px):** Hero + Ritmo em 2 colunas; Triagem em linha própria; Categorias + Domínios em 2 colunas; Pendências em 2 colunas.
- **Mobile (≤767px):** Coluna única com prioridade operacional no topo (Saúde → Gestor → Acervo → Ritmo → Triagem → Pendências acionáveis com alvos ≥44px).

### 4.4 Evolução dos Gráficos SVG (`dlb/svg.py`)

| Gráfico | Evolução visual | Invariantes preservados |
|---|---|---|
| `colunas` | Gradiente vertical sutil via `<defs>`, barra mais recente em destaque, 2 gridlines horizontais via `<line class="viz-grade">`, hover/foco via `:has()` suavizando demais barras. | Exatamente `N` `<rect>`, largura ≤24px, vão 2px, zero `stroke=`, ≤2 rótulos diretos, `<title>` em cada barra + `<title>` raiz. |
| `barras` | Gradiente horizontal nominal discreto, destaque de grupo no hover/foco, números tabulares alinhados fora da barra. | Sem bordas, cor nominal única, texto externo, `<title>` por barra. |
| `empilhada` | Rampa ordinal acessível (4 passos), acabamento limpo, chips de legenda com contagem + percentual. | Vão 2px, sem bordas, 4 passos, legenda textual obrigatória. |
| `medidor` | Trilho de baixo contraste, preenchimento com gradiente curto, leitura forte da razão no cabeçalho. | Razão contra total, `<title>` acessível, sem gráfico de pizza. |
| `faixa_status` | Células com hover suave, whitelist de classes de status no servidor (E10), legenda ordenada por severidade. | Vão 2px, sem bordas, legenda textual + `<title>` por execução. |

---

## 5. Arquitetura de Eficiência e Tempo Real Parcial (Claude)

### 5.1 Melhorias Estruturais (E1–E10)

| ID | Otimização | Impacto esperado | Risco |
|---|---|---|---|
| **E1** | `Instantaneo` por requisição em `painel.py` (lê links, heartbeats, runs, lock e `.env` uma única vez e copia `acervo.ultima`) | `5→1` listagens de runs; `2→1` leituras de `.env`; elimina condição de corrida com SSE | Baixo |
| **E2** | `journal.indice(state_dir)` memorizado pelo `mtime_ns` de `runs/` | Varredura `O(runs)` apenas quando surge novo run | Baixo |
| **E3** | `env_io.ler_memo(path)` chaveado por `(mtime_ns, size, ino)` | Zero parse com `.env` estável; invalidação imediata ao salvar | Baixo |
| **E4** | Assinatura `(n, max_mtime_ns)` exposta pelo próprio `links()` | Elimina o 2º `stat()` do vault por requisição | Baixo |
| **E5** | `resumo()` memorizado pela versão do acervo (ou derivado do `Agregado`) | Remove 1 passada extra em todas as notas | Baixo |
| **E6** | Pulso SSE compartilhado sob `threading.Lock` no servidor | `N` abas abertas → `1` cálculo por intervalo | Baixo |
| **E7** | SSE versionado por domínio: `versoes = {acervo, runs, lock, env, hb}` (mantendo campos antigos por compatibilidade) | Permite saber exatamente qual região mudou | Médio |
| **E8** | Fragmentos HTML parciais via `GET /api/painel/fragmentos?r=...` com `ETag` e `If-None-Match` | Atualiza só as `<section data-regiao="...">` alteradas sem `location.reload()` e sem derrubar SSE | Médio |
| **E9** | `ETag` por hash + `Cache-Control: no-cache` em `/static/*` (`304 Not Modified`) | CSS/JS deixam de ser baixados novamente a cada visita | Baixo |
| **E10** | Whitelist de status em `svg.faixa_status` (igual a `_selo`) | Defesa em profundidade contra status inesperados | Nulo |

**Por que fragmentos HTML do servidor (e não JSON montado em JS):** preserva **uma única fonte de renderização** com escape-por-construção (`dlb/render.py`), funciona 100% sem JavaScript e não duplica lógica de template entre Python e JS.

### 5.2 Mapa de Regiões SSE (`data-regiao`)

| Região | Conteúdo | Invalidada por |
|---|---|---|
| `status` | Faixa de saúde ao vivo, hero total, sub-KPIs e lock | `acervo`, `hb`, `lock` |
| `atencao` | Bloco decisório do Gestor (`aria-live="polite"`) | `acervo`, `runs`, `hb` |
| `ritmo` | Gráfico SVG de 30 dias + delta de janela | `acervo` |
| `triagem` | Empilhada ordinal + legenda + medidor | `acervo` |
| `categorias` | Gráfico SVG de barras por categoria | `acervo` |
| `dominios` | Gráfico SVG de barras por domínio | `acervo` |
| `execucoes` | Faixa SVG das últimas 24 execuções + legenda | `runs` |
| `pendencias` | Módulos separados *"Esperando você"* e *"Esperando o pipeline"* | `acervo`, `runs`, `env` |

---

## 6. Roteiro de Implementação em 4 Fases

| Fase | Escopo | Responsável sugerido | Critério de aceite principal |
|---|---|---|---|
| **Fase 1** *(M)* | **Fundação de eficiência e guardas** (`Instantaneo`, `journal.indice`, `env_io.ler_memo`, pulso SSE compartilhado, `ETag` em `/static/*`, whitelist E10 + novos testes `test_csp_sem_inline`, `test_custo_por_requisicao`, `test_pulso_compartilhado`, `test_static_etag`) | **Claude** | 898 + novos testes verdes; `5→1` listagens de runs e `2→1` leituras de `.env`; HTML de `/` inalterado. |
| **Fase 2** *(G)* | **Nova composição SSR em `/preview`** (`_regioes_dashboard`, novo design system em `painel.css`, melhorias seguras nos SVGs de `dlb/svg.py`, toggle de tema `Escuro/Claro/Sistema`, rota `/preview` fora de `MENU`) | **Codex** (CSS/SVG/Layout) + **Claude** (SSR/Regiões) | `/preview` completo sem JS, `test_csp_sem_inline` verde, contraste WCAG validado, `/` clássico intacto. |
| **Fase 3** *(M)* | **Tempo real parcial** (`GET /api/painel/fragmentos`, SSE com `versoes`, `painel.js` atualizando `[data-regiao]` sem `location.reload()`, `data-base-s` numérico para relógios, `lock` em ≤5 s) | **Claude** | Nova nota atualiza só `status`, `ritmo` e `triagem` sem perder scroll e sem derrubar SSE; 0 erros CSP. |
| **Fase 4** *(M)* | **Virada controlada, telas irmãs e rollout** (`/` assume a v2; v1 mantida em `/classico` por 1 ciclo; telas `/estado`, `/execucoes`, `/agenda`, `/acervo`, `/chat`, `/config` herdam tokens/componentes; módulo 7 de `deploy/producao.py` ganha checagem de CSP e ausência de `style=`) | **Claude** + **Codex** + **Coordenador** | Suíte completa verde, `./deploy/producao.py` nos 7 módulos OK e rollback em 2 níveis (`/classico` + `git revert`) testado. |

---

## 7. Demonstração Gráfica Interativa (Antes da Virada)

Antes de alterar qualquer linha de produção em `dlb/`, foi criado o protótipo demonstrativo estático e interativo (zero dependências externas, compatível com CSP estrita) em:

- [`docs/prototipos/cockpit-operacional/index.html`](prototipos/cockpit-operacional/index.html)
- [`docs/prototipos/cockpit-operacional/cockpit.css`](prototipos/cockpit-operacional/cockpit.css)
- [`docs/prototipos/cockpit-operacional/cockpit.js`](prototipos/cockpit-operacional/cockpit.js)
- [`docs/prototipos/cockpit-operacional/dados-demo.js`](prototipos/cockpit-operacional/dados-demo.js)

### O que você pode testar no protótipo

1. **Modos de visualização:** `Novo Cockpit (Depois)`, `Painel Clássico (Antes)` e `Comparativo Antes × Depois` lado a lado.
2. **Simulação de cenários operacionais:** `Saudável`, `Atenção (fila de triagem)` e `Alerta operacional (agendador parado + lock)`.
3. **Alternância de temas:** `Obsidian Telemetry (Escuro)`, `Studio Paper (Claro)` e `Sistema`.
4. **Simulação de SSE parcial (Fase 3):** botão **"⚡ Simular nova nota (SSE)"** que atualiza apenas as regiões afetadas (`status`, `ritmo`, `triagem`) com destaque visual, além do modo **"Inspecionar Regiões SSE"** para visualizar as fronteiras `data-regiao`.

### Como abrir localmente

Basta abrir `docs/prototipos/cockpit-operacional/index.html` no navegador ou subir um servidor estático rápido na raiz do repositório:

```bash
python3 -m http.server 8799 --directory docs/prototipos/cockpit-operacional
# Depois acesse: http://127.0.0.1:8799/
```
