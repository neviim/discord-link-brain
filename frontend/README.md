# LinkBrain Observatory (`frontend/`)

Site interativo para **tratar, localizar, pesquisar, categorizar e explorar ao longo do tempo** todas as informações cadastradas pelo `discord-link-brain`.

Zero dependências externas (HTML5 + CSS3 modular + ES Modules nativos).

## Como abrir

### Opção 1 — Integrado ao painel Python (recomendado para uso diário)

```bash
python3 -m dlb painel
```

Abra no navegador: **http://127.0.0.1:8765/app/** (ou clique em **Explorador** no menu do painel clássico).

- Lê diretamente o seu vault (`50_LINKS/` e `40_DIARIO/`) via `/api/acervo`, `/api/temas`, `/api/ressurgir`, `/api/sinteses` e `/api/meta`
- Salva triagens, avaliações (`1–5 ★`) e notas pessoais (`## Minhas notas`) cirurgicamente nos arquivos `.md` do vault via `POST /api/acervo/triar`, `POST /api/acervo/avaliar` e `POST /api/acervo/notas` (todos com proteção CSRF)
- Atualiza automaticamente via SSE (`/api/ao-vivo`) quando novas notas entram no vault
- Integra a busca em linguagem natural via `/api/chat`

### Opção 2 — Servidor standalone de desenvolvimento (`frontend/`)

```bash
cd frontend
npm run dev
```

Abra: **http://127.0.0.1:4173**

- Faz proxy automático de `/api/*` para `http://127.0.0.1:8765` (configurável com `DLB_API_URL`)
- Se o painel Python estiver offline ou o vault ainda não tiver links, ativa automaticamente o **Modo Demonstração** com 21 registros distribuídos ao longo de meses para explorar todas as funcionalidades imediatamente

## Recursos principais

- **Omnibox Inteligente com Autocomplete (`/` ou `Ctrl+K`)**: busca instantânea sem acento-sensibilidade com destaque dos termos, dropdown de sugestões para operadores (`cat:`, `area:`, `triagem:`, `dom:`, `conceito:`, `de:`, `ate:`, `nota:`) com valores reais do vault e abertura direta de links por `Enter`
- **Ações em Lote (Seleção Múltipla)**: marque cards ou linhas da tabela (inclusive intervalos com `Shift+Clique`) para triar em lote (`POST /api/acervo/lote`) ou exportar apenas o subconjunto selecionado
- **Abrir no Obsidian + Reclassificação Cirúrgica**: atalho direto `obsidian://open` no Inspetor e seletores de `categoria` e `area` gravados cirurgicamente via `POST /api/acervo/reclassificar`
- **Saúde do Pipeline no Cabeçalho**: clique no selo *Vault ao Vivo* para consultar heartbeats, alertas do gestor (`/api/estado`) e disparar `sync`, `sintese` ou `temas` via `POST /api/executar`
- **Constelação Gravitacional e Elástica com Zoom/Pan**: física em tempo real (Lei de Hooke + Coulomb + gravidade), arraste elástico, zoom com scroll, pan no fundo, filtro de busca no grafo e controle de afinidade mínima dos elos
- **Taxa de Valor por Fonte**: ranking determinístico (zero LLM) na visão *Por Categoria* mostrando quais domínios geram mais links `aplicados` vs `descartados`
- **Filtros na URL + Buscas Favoritas**: sincronização automática de visão, busca, facetas, período e ordenação na querystring (links compartilháveis e suporte a Voltar/Avançar do navegador) somada a presets salvos localmente em `localStorage`
- **Ritual de Triagem (Inbox Zero)**: modo foco um-por-vez para zerar a fila `inbox` ou o recorte filtrado com decisões e atalhos de teclado (`1`–`4`, `S` pular, `Z` voltar), avaliação rápida e resumo ao final da sessão
- **Estrelas (`1–5 ★`) e `## Minhas notas`**: seletor de nota (`1–5` ou limpar) e editor de anotações pessoais no Inspetor, gravados cirurgicamente no arquivo `.md` preservando o comentário-fronteira e todo o conteúdo gerado pelo pipeline
- **Links Relacionados + Redescobrir (`ressurgir`)**: sugestões de registros relacionados por conceitos/domínio/área dentro do Inspetor e visão dedicada *Redescobrir* consumindo `GET /api/ressurgir` (prévia somente-leitura por idade mínima e `seed`, sem alterar `.state/ressurgir.json` nem postar no Discord)
- **Radar Temporal clicável**: histograma contínuo em SVG (diário/mensal adaptativo, eixo Y e gradiente) — clique em qualquer barra para filtrar o período, ou use atalhos (`7d`, `30d`, `90d`, `1a`) e datas exatas no rodapé à esquerda
- **Hub de 10 Categorias**: multi-seleção e visão dedicada *Por Categoria* agrupada
- **Linha do Tempo com Sínteses Semanais e Mensais**: visualização cronológica agrupada por Mês → Dia enriquecida com cards expansíveis das sínteses `Mensal AAAA-MM.md` e `Semanal AAAA-WNN.md` lidas de `40_DIARIO/` via `GET /api/sinteses` (panorama, temas, conexões e perguntas em aberto)
- **Paginação progressiva**: carregamento incremental em lotes de 48 registros com indicador de progresso na Grade e na Tabela, mantendo a navegação rápida em acervos grandes
- **Consulta IA**: perguntas em linguagem natural sobre o acervo com citações clicáveis
- **Exportação**: baixe qualquer recorte filtrado em **Markdown (Obsidian)**, **CSV** ou **JSON**

Veja o plano arquitetural e de design completo em [PLAN.md](./PLAN.md).
