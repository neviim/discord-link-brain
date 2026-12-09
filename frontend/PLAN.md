# Plano de Arquitetura e Design — Frontend Explorador (`discord-link-brain`)

> Observatório tecnológico para localizar, pesquisar, categorizar, explorar no tempo e triar todas as informações cadastradas no acervo do `discord-link-brain`.

---

## 1. Direção Estética & Design System (*Obsidian Telemetry*)

- **Estética dominante**: *Obsidian Telemetry / Neural Archive* (Utilitário Tecnológico de Alta Precisão + Editorial Científico Escuro, com alternância instantânea para o tema claro *Studio Paper*).
- **DFII (Design Feasibility & Impact Index)**: **14 / 15** (Excelente — alta distintividade visual, aderência total a um "segundo cérebro" de links, execução limpa sem bloat, resposta instantânea no cliente).
- **Âncora de diferenciação**:
  > Cockpit assimétrico com **Omnibox Semântico-Facetado (`/` ou `⌘K`)** que aceita operadores (`cat:`, `area:`, `triagem:`, `dom:`, `de:`, `ate:`, `nota:`), acoplado em tempo real a um **Heatmap + Timeline Temporal interativa**, **Hub de 10 Categorias multi-selecionáveis** e uma **Constelação Interativa de Conceitos** — clicar em qualquer categoria, domínio, barra de data ou nó de conceito filtra o acervo inteiro instantaneamente.

### Tipografia
- **Display & Títulos**: `Space Grotesk` / `Syne` (com fallback geométrico moderno de sistema para funcionamento 100% offline).
- **Leitura & Resumos**: `Plus Jakarta Sans` / `IBM Plex Sans` (alta legibilidade para resumos e "Por que importa" em português).
- **Telemetria, Datas, URLs & Operadores**: `JetBrains Mono` / `ui-monospace` com `font-variant-numeric: tabular-nums`.

### Sistema de Cores (CSS Variables)
| Token | Modo Escuro (*Obsidian Telemetry*) | Modo Claro (*Studio Paper*) | Função |
|---|---|---|---|
| `--bg-canvas` | `#070a10` | `#f4f3ee` | Fundo estrutural com malha técnica sutil |
| `--bg-surface` | `#0e131d` | `#ffffff` | Painéis, sidebar, cards |
| `--bg-elevated` | `#151c2a` | `#f8f7f3` | Hover, drawers, overlays |
| `--accent-primary` | `#22d3ee` | `#0284c7` | Foco, busca ativa, conexões selecionadas |
| `--accent-warm` | `#f59e0b` | `#d97706` | `inbox`, sinais de atenção, destaques temporais |
| `--accent-emerald` | `#10b981` | `#059669` | `aplicado`, conhecimento consolidado |
| `--accent-violet` | `#a78bfa` | `#7c3aed` | Conceitos com página no wiki (`20_WIKI/`) |
| `--accent-rose` | `#f43f5e` | `#e11d48` | `descartado`, erros |

---

## 2. Mecanismos Facilitados de Pesquisa e Exploração

1. **Omnibox Inteligente (`/` ou `Ctrl+K` / `⌘K`)**:
   - Busca instantânea normalizada (sem acento-sensibilidade) em título, resumo, *por que importa*, conceitos, domínio, autor, URL e data.
   - Operadores rápidos: `cat:video`, `area:ia`, `triagem:inbox`, `dom:github.com`, `de:2026-08-01`, `ate:2026-08-31`, `nota:4`.
   - Destaque visual (`<mark>`) dos termos encontrados nos resultados.
   - **Filtros Inteligentes de 1 Clique (Smart Views)**: *Inbox para triar*, *Aplicados (Ouro)*, *Últimos 7 dias*, *Sem avaliação*, *Com conceitos candidatos*.

2. **Navegação por Categorias (Hub + Clusters)**:
   - As 10 categorias oficiais de `dlb/models.py`: `artigo`, `documentacao`, `ferramenta`, `repositorio`, `paper`, `video`, `discussao`, `lancamento`, `curso`, `outro`.
   - Multi-seleção de categorias, barra de distribuição proporcional e visão dedicada **Por Categoria** agrupando os registros por tema.

3. **Exploração no Tempo (Heatmap + Histograma + Linha do Tempo)**:
   - Seletor rápido de janela (`Tudo`, `Hoje`, `7d`, `30d`, `90d`, ou datas customizadas `De` / `Até`).
   - **Matriz de Atividade (Heatmap)** de 16 semanas + **Gráfico Temporal Interativo por Mês/Semana** em SVG: clicar em qualquer barra ou dia filtra o acervo exatamente para aquele período.
   - Visão **Linha do Tempo** cronológica agrupando os links por Mês → Dia.

4. **Mapa de Conceitos & Constelação Interativa**:
   - Relatório visual de temas recorrentes (integrado ao `dlb/temas.py` via `/api/temas`), separando conceitos já compilados em `20_WIKI/` dos candidatos sem página.
   - **Grafo Radial / Constelação Interativa em SVG** conectando os principais conceitos e suas coocorrências: clicar num conceito filtra instantaneamente todos os links ligados a ele.

5. **Tratamento & Triagem Cirúrgica (Inspector Drawer)**:
   - Painel lateral deslizante com detalhes completos da nota (`titulo`, `url`, `dominio`, `autor`, `dia`, `semana`, `fonte`, `resumo`, `porque_importa`, `conceitos`, `nota`).
   - Triagem em 1 clique (`inbox` → `lido` → `aplicado` → `descartado`) via `POST /api/acervo/triar` (com proteção CSRF e mesma escrita cirúrgica de 1 linha em `50_LINKS/*.md`).
   - Atalhos de teclado: `/` (buscar), `j`/`k` (navegar), `Enter` (abrir detalhe), `1`-`4` (triar no inspetor), `Esc` (fechar).

6. **Assistente Semântico (Busca em Linguagem Natural)**:
   - Integrado ao endpoint `/api/chat` (`busca.buscar()`), com exibição da cota horária, perguntas sugeridas e citações clicáveis que abrem o card do link no inspetor.

7. **Modos de Visualização & Exportação**:
   - **Grade** (cards ricos), **Tabela** (radar denso), **Linha do Tempo** (cronológico), **Por Categoria** (clusters), **Mapa de Conceitos** (grafo + nuvem estruturada) e **Assistente IA**.
   - Exportação do recorte filtrado atual em **JSON**, **CSV** ou **Markdown** (pronto para colar no Obsidian).

---

## 3. Arquitetura Técnica & Integração com `discord-link-brain`

```text
frontend/
├── PLAN.md                 # Este plano de arquitetura e design
├── README.md               # Como rodar (integrado ao painel ou standalone)
├── package.json            # Scripts dev (Node nativo, zero dependências externas)
├── server.mjs              # Servidor de dev local com proxy automático para 127.0.0.1:8765
├── index.html              # Estrutura semântica do cockpit
└── src/
    ├── styles/
    │   ├── tokens.css      # Variáveis de tema (Escuro + Claro) e tipografia
    │   ├── layout.css      # Grid assimétrico, topbar, sidebar, drawer, responsivo
    │   └── components.css  # Cards, omnibox, heatmap, grafo, tabela, chat, modais
    ├── data/
    │   ├── taxonomy.js     # Metadados visuais das 10 categorias, 4 áreas, 4 triagens e ícones SVG
    │   └── demoData.js     # Dataset realista de demonstração (fallback quando offline/vazio)
    ├── state/
    │   ├── api.js          # Cliente da API (/api/acervo, /api/dashboard, /api/temas, /api/meta, /api/chat, /api/ao-vivo)
    │   ├── searchEngine.js # Parser de sintaxe (cat:, area:, dom:, de:, ate:), busca normalizada e highlight
    │   └── store.js        # Store reativo centralizado (filtros, ordenação, views, seleção, tema)
    ├── components/
    │   ├── charts.js       # Heatmap temporal, histograma interativo e grafo de constelação SVG
    │   ├── views.js        # Renderização das 6 visões (Grade, Tabela, Timeline, Categorias, Conceitos, Chat IA)
    │   ├── inspector.js    # Drawer de detalhe, triagem ao vivo e ações rápidas
    │   └── exporters.js    # Exportação do recorte filtrado (JSON, CSV, Markdown)
    └── main.js             # Orquestração, SSE ao vivo, atalhos de teclado e eventos
```

### Extensões cirúrgicas e retrocompatíveis no backend (`dlb/painel.py`)
1. `GET /api/acervo`: incluir os campos já presentes em `LinkEntry` (`porque_importa`, `autor`, `fonte`) mantendo 100% dos campos existentes.
2. `GET /api/meta`: retorna `csrf`, `vault`, `categorias`, `areas`, `triagens`, `exige_token` para o frontend operar autenticado e com proteção CSRF.
3. `GET /api/temas`: expõe o relatório de `temas.levantar()` em JSON (conceitos maduros, emergentes, todos com contagem, dias e se têm página no wiki).
4. `POST /api/acervo/triar`: versão JSON de triagem usando a mesma fronteira de segurança (`_host_esperado`, `_autorizado`, `_ler_corpo`, `_origem_confiavel`, `csrf`, `acoes.triar`).
5. `GET /app` e `GET /app/<arquivo>`: serve o frontend da pasta `frontend/` por **lista branca explícita** de arquivos (sem path traversal, seguindo exatamente o modelo de segurança de `/static/`).
6. Link `Explorador` adicionado ao menu do painel clássico para transição imediata.

### Dois modos de uso
- **Integrado (Produção/Dia a dia)**: `python3 -m dlb painel` → abrir `http://127.0.0.1:8765/app` (conectado direto ao vault real, com SSE, CSRF e autenticação do painel).
- **Standalone / Dev**: `cd frontend && npm run dev` → abrir `http://127.0.0.1:4173` (faz proxy automático para `127.0.0.1:8765` se estiver rodando; se estiver offline, oferece modo demonstração interativo com 1 clique).
