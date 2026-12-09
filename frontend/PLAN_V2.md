# Plano Arquitetural V2 (`_arquivar`) — Evolução dos 6 Novos Recursos

Plano técnico elaborado pelo agente `_arquivar` para implementar os 6 recursos de alto impacto no **LinkBrain Observatory** (`frontend/` + extensões cirúrgicas em `dlb/`), preservando zero dependências externas, CSP estrita (zero inline styles/scripts), escrita cirúrgica em `50_LINKS/*.md` e fronteira completa de mutação.

## Recursos Planejados
1. **Modo "Ritual de Triagem" (Inbox Zero)** — tela focada 1 link por vez com atalhos `1`–`4`, `S` (pular), `Z` (voltar) e barra de progresso da sessão.
2. **Avaliação (`nota: 1–5 ★`) e `## Minhas notas`** — leitura estruturada em `dlb/corpus.py`, escrita cirúrgica em `dlb/acoes.py` (`avaliar` e `salvar_notas`) e edição ao vivo no Inspetor.
3. **Links Relacionados + "Redescobrir" (`ressurgir`)** — motor de similaridade determinístico no Inspetor e sorteio de links antigos (30+ dias) via `GET /api/ressurgir` (somente leitura) + fallback demo local.
4. **Filtros salvos na URL + Buscas Favoritas** — sincronização bidirecional via `URLSearchParams` (`history.replaceState`) e presets persistidos em `localStorage`.
5. **Sínteses Semanais e Mensais na Linha do Tempo** — parser `dlb/sintese.py:ler_sinteses`, endpoint `GET /api/sinteses` e cards colapsáveis no topo de cada mês/semana.
6. **Paginação progressiva** — renderização em lotes de 48 itens com `<progress>`, *"Carregar mais"* e *"Mostrar todos"*.

## Divisão de Frentes (Sem Colisão de Arquivos)
- **Frente A — Backend**: `dlb/corpus.py`, `dlb/acoes.py`, `dlb/sintese.py`, `dlb/painel.py`
- **Frente B — Frontend Dados, Estado & Motores**: `frontend/src/data/demoData.js`, `frontend/src/state/api.js`, `frontend/src/state/searchEngine.js`, `frontend/src/state/urlPresets.js`, `frontend/src/state/store.js`
- **Frente C — Frontend UI, Estilos & Orquestração**: `frontend/index.html`, `frontend/src/components/inspector.js`, `frontend/src/components/views.js`, `frontend/src/components/triageAndRediscover.js`, `frontend/src/styles/components.css`, `frontend/src/main.js`
- **Frente D — QA, Testes & Documentação**: `tests/test_acoes.py`, `tests/test_frontend_api.py`, `README.md`
