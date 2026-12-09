/**
 * Renderização das 6 visões do LinkBrain Observatory (100% escapado contra XSS, zero inline styles).
 *  - Grade Tecnológica (cards)
 *  - Tabela Radar (densa)
 *  - Clusters por Categoria
 *  - Linha do Tempo (Mês -> Dia)
 *  - Mapa de Conceitos + Constelação SVG
 *  - Assistente Semântico IA (/api/chat)
 */

import { areaMeta, catMeta, CATEGORIAS_ORDEM, triagemMeta } from "../data/taxonomy.js";
import { escapeHtml, highlightText, normalizar } from "../state/searchEngine.js";
import { formatarMesLongo, renderConstelacaoConceitos } from "./charts.js";
import { renderDomainValueCard } from "./omniboxAndStatus.js";

function catClass(cat) {
  return `cat-${CATEGORIAS_ORDEM.includes(cat) ? cat : "outro"}`;
}

function renderStars(nota) {
  if (nota == null) return "";
  const n = Math.max(0, Math.min(5, Number(nota)));
  return `<span class="stars" title="Avaliação: ${n}/5">${"★".repeat(n)}${"☆".repeat(5 - n)}</span>`;
}

function renderLinkCard(item, idx, state) {
  const cm = catMeta(item.categoria);
  const tm = triagemMeta(item.triagem);
  const am = areaMeta(item.area);
  const focused = idx === state.focusedIndex ? " focused" : "";
  const selected = Array.isArray(state.selectedBatch) && state.selectedBatch.includes(item.nome);
  const batchCls = selected ? " is-batch-selected" : "";

  const conceptsHtml = (item.conceitos || [])
    .slice(0, 5)
    .map((c) => {
      const ehWiki = !item._semPaginaSet.has(c);
      return `<button type="button" class="concept-tag ${ehWiki ? "wiki" : ""}" data-filter-concept="${escapeHtml(c)}" title="${
        ehWiki ? "Conceito com página no wiki" : "Conceito candidato"
      } — clique para filtrar">${escapeHtml(c)}</button>`;
    })
    .join("");

  return `
    <article class="link-card ${catClass(item.categoria)}${focused}${batchCls}" data-open-link="${escapeHtml(item.nome)}" data-idx="${idx}" tabindex="0">
      <div class="card-meta-top">
        <div class="card-meta-left">
          <button type="button" class="batch-check ${selected ? "checked" : ""}" data-toggle-batch="${escapeHtml(item.nome)}" data-idx="${idx}" aria-pressed="${selected}" aria-label="Selecionar ${escapeHtml(item.titulo || item.nome)} para ação em lote" title="Selecionar para ação em lote (Shift+Clique para intervalo)">${selected ? "✓" : ""}</button>
          <span class="cat-badge ${catClass(item.categoria)}">
            ${cm.icon}
            <span>${escapeHtml(cm.label)}</span>
          </span>
        </div>
        <span class="triagem-badge ${escapeHtml(item.triagem)}">${escapeHtml(tm.label)}</span>
      </div>

      <h3 class="card-title">${highlightText(item.titulo || item.nome, state.query)}</h3>

      ${item.resumo ? `<p class="card-summary">${highlightText(item.resumo, state.query)}</p>` : ""}

      ${
        item.porque_importa
          ? `<div class="card-why"><strong>Por que importa:</strong> ${highlightText(item.porque_importa, state.query)}</div>`
          : ""
      }

      ${conceptsHtml ? `<div class="card-concepts">${conceptsHtml}</div>` : ""}

      <div class="card-footer">
        <span class="card-source">
          <span>${escapeHtml(item.dia || "sem data")}</span>
          <span>·</span>
          <span>${escapeHtml(item.dominio || "link")}</span>
          ${item.area ? `<span>· ${escapeHtml(am.label)}</span>` : ""}
        </span>
        ${renderStars(item.nota)}
      </div>
    </article>
  `;
}

function renderEmpty(state) {
  return `
    <div class="empty-state">
      <h3>Nenhum registro encontrado neste recorte</h3>
      <p>${
        state.allLinks.length === 0
          ? "Ainda não há links cadastrados neste vault. Execute <code>python3 -m dlb sync</code> ou ative o Modo Demonstração para explorar o observatório."
          : "Nenhum link combina todos os filtros atuais. Tente remover uma faceta, ampliar a janela de datas ou simplificar os termos de busca."
      }</p>
      <button type="button" class="action-btn" data-action="clear-all">Limpar todos os filtros</button>
    </div>
  `;
}

function renderPaginationBar(visiveisCount, totalCount) {
  if (totalCount <= visiveisCount) return "";
  const restante = totalCount - visiveisCount;
  const proxLote = Math.min(48, restante);
  return `
    <div class="pagination-bar" role="region" aria-label="Paginação do acervo">
      <div class="pagination-info">
        <span class="kpi-sub">Mostrando <strong>${visiveisCount}</strong> de <strong>${totalCount}</strong> registros</span>
        <progress class="ratio-meter" value="${visiveisCount}" max="${totalCount}" aria-label="Proporção de registros exibidos"></progress>
      </div>
      <div class="pagination-actions">
        <button type="button" class="action-btn" data-action="load-more">Carregar mais ${proxLote}</button>
        <button type="button" class="action-btn ghost" data-action="show-all">Mostrar todos (${totalCount})</button>
      </div>
    </div>
  `;
}

export function renderExplorerView(filtered, state) {
  if (!filtered.length) return renderEmpty(state);

  const limite = Math.max(1, Number(state.visibleCount) || 48);
  const visiveis = filtered.slice(0, limite);
  const paginationHtml = renderPaginationBar(visiveis.length, filtered.length);

  if (state.layout === "table") {
    const rows = visiveis
      .map((item, idx) => {
        const cm = catMeta(item.categoria);
        const tm = triagemMeta(item.triagem);
        const selected = Array.isArray(state.selectedBatch) && state.selectedBatch.includes(item.nome);
        const rowClasses = [
          idx === state.focusedIndex ? "focused" : "",
          selected ? "is-batch-selected" : "",
        ]
          .filter(Boolean)
          .join(" ");
        const rowClassAttr = rowClasses ? ` class="${rowClasses}"` : "";
        const conceitos = (item.conceitos || [])
          .slice(0, 3)
          .map((c) => `<span class="concept-tag">${escapeHtml(c)}</span>`)
          .join(" ");
        return `
          <tr${rowClassAttr} data-open-link="${escapeHtml(item.nome)}" data-idx="${idx}">
            <td class="td-batch">
              <button type="button" class="batch-check ${selected ? "checked" : ""}" data-toggle-batch="${escapeHtml(item.nome)}" data-idx="${idx}" aria-pressed="${selected}" aria-label="Selecionar ${escapeHtml(item.titulo || item.nome)} para ação em lote" title="Selecionar para ação em lote (Shift+Clique para intervalo)">${selected ? "✓" : ""}</button>
            </td>
            <td class="td-date">${escapeHtml(item.dia || "—")}</td>
            <td class="td-title">
              <strong>${highlightText(item.titulo || item.nome, state.query)}</strong>
              ${item.resumo ? `<span>${highlightText(item.resumo.slice(0, 140), state.query)}${item.resumo.length > 140 ? "…" : ""}</span>` : ""}
            </td>
            <td><span class="cat-badge ${catClass(item.categoria)}">${escapeHtml(cm.label)}</span></td>
            <td><span class="triagem-badge ${escapeHtml(item.triagem)}">${escapeHtml(tm.label)}</span></td>
            <td class="td-date">${escapeHtml(item.dominio || "—")}</td>
            <td>${conceitos || "—"}</td>
            <td>${renderStars(item.nota) || "—"}</td>
          </tr>
        `;
      })
      .join("");

    return `
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th class="th-batch" aria-label="Seleção">✓</th>
              <th>Data</th>
              <th>Título &amp; Resumo</th>
              <th>Categoria</th>
              <th>Triagem</th>
              <th>Domínio</th>
              <th>Conceitos</th>
              <th>Nota</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      ${paginationHtml}
    `;
  }

  return `
    <div class="cards-grid">${visiveis.map((item, i) => renderLinkCard(item, i, state)).join("")}</div>
    ${paginationHtml}
  `;
}

export function renderCategoriesView(filtered, state, derivados = null) {
  if (!filtered.length) return renderEmpty(state);

  const grupos = new Map();
  for (const cat of CATEGORIAS_ORDEM) grupos.set(cat, []);
  for (const item of filtered) {
    const k = grupos.has(item.categoria) ? item.categoria : "outro";
    grupos.get(k).push(item);
  }

  const ativos = Array.from(grupos.entries())
    .filter(([, itens]) => itens.length > 0)
    .sort((a, b) => b[1].length - a[1].length);

  const overview = ativos
    .map(([cat, itens]) => {
      const cm = catMeta(cat);
      const pct = Math.round((itens.length / filtered.length) * 100);
      return `
        <button type="button" class="cat-hub-card ${catClass(cat)}" data-filter-cat="${escapeHtml(cat)}">
          <div class="cat-hub-top">
            <span class="cat-badge ${catClass(cat)}">${cm.icon}<span>${escapeHtml(cm.label)}</span></span>
            <span class="cat-hub-num">${itens.length}</span>
          </div>
          <span class="kpi-sub">${pct}% do recorte · ${escapeHtml(cm.desc)}</span>
        </button>
      `;
    })
    .join("");

  const clusters = ativos
    .map(([cat, itens]) => {
      const cm = catMeta(cat);
      return `
        <section class="cat-cluster-section">
          <div class="cluster-header">
            <h3 class="cluster-title">
              <span class="cat-badge ${catClass(cat)}">${cm.icon}<span>${escapeHtml(cm.label)}</span></span>
              <span>${itens.length} registro(s)</span>
            </h3>
            <button type="button" class="micro-reset" data-filter-cat="${escapeHtml(cat)}">isolar categoria →</button>
          </div>
          <div class="cards-grid">
            ${itens.map((item, i) => renderLinkCard(item, i, state)).join("")}
          </div>
        </section>
      `;
    })
    .join("");

  const domainValueHtml = derivados?.domainValueStats
    ? renderDomainValueCard(derivados.domainValueStats)
    : "";

  return `
    <div class="category-overview-grid">${overview}</div>
    ${domainValueHtml}
    ${clusters}
  `;
}

function renderSynthesisLinks(links, tituloPorNome) {
  if (!Array.isArray(links) || !links.length) return "";
  return `
    <div class="synthesis-links">
      ${links
        .map((nome) => {
          const rotulo = tituloPorNome.get(nome) || nome;
          return `<button type="button" class="concept-tag wiki" data-open-link="${escapeHtml(nome)}" title="Abrir nota: ${escapeHtml(nome)}">${escapeHtml(rotulo)}</button>`;
        })
        .join("")}
    </div>
  `;
}

function renderSynthesisCard(sintese, tipo, tituloPorNome) {
  if (!sintese) return "";
  const ehMensal = tipo === "monthly";
  const badge = ehMensal
    ? "Síntese Mensal"
    : `Síntese Semanal · ${sintese.rotulo || sintese.nome || ""}`;

  const metaPartes = [];
  if (sintese.n_itens) metaPartes.push(`${sintese.n_itens} registro(s)`);
  if (sintese.status) metaPartes.push(sintese.status);
  if (sintese.atualizado) metaPartes.push(`atualizado ${sintese.atualizado}`);

  const temasHtml = Array.isArray(sintese.temas) && sintese.temas.length
    ? `
      <div class="synthesis-section">
        <h5>Temas em destaque</h5>
        <div class="synthesis-items">
          ${sintese.temas
            .map(
              (t) => `
                <article class="synthesis-item">
                  <strong>${escapeHtml(t.nome || "Tema")}</strong>
                  ${t.texto ? `<p>${escapeHtml(t.texto)}</p>` : ""}
                  ${renderSynthesisLinks(t.links, tituloPorNome)}
                </article>
              `
            )
            .join("")}
        </div>
      </div>
    `
    : "";

  const conexoesHtml = Array.isArray(sintese.conexoes) && sintese.conexoes.length
    ? `
      <div class="synthesis-section">
        <h5>Conexões</h5>
        <div class="synthesis-items">
          ${sintese.conexoes
            .map(
              (c) => `
                <article class="synthesis-item">
                  <p>${escapeHtml(c.texto || "")}</p>
                  ${renderSynthesisLinks(c.links, tituloPorNome)}
                </article>
              `
            )
            .join("")}
        </div>
      </div>
    `
    : "";

  const perguntasHtml = Array.isArray(sintese.perguntas) && sintese.perguntas.length
    ? `
      <div class="synthesis-section">
        <h5>Perguntas em aberto</h5>
        <ul class="synthesis-questions">
          ${sintese.perguntas.map((q) => `<li>${escapeHtml(q)}</li>`).join("")}
        </ul>
      </div>
    `
    : "";

  return `
    <details class="synthesis-card ${ehMensal ? "monthly" : "weekly"}"${ehMensal ? " open" : ""}>
      <summary class="synthesis-summary">
        <span class="synthesis-badge ${ehMensal ? "monthly" : "weekly"}">${escapeHtml(badge)}</span>
        <span class="synthesis-summary-meta">${escapeHtml(metaPartes.join(" · "))}</span>
      </summary>
      <div class="synthesis-body">
        ${sintese.panorama ? `<p class="synthesis-panorama">${escapeHtml(sintese.panorama)}</p>` : ""}
        ${temasHtml || conexoesHtml ? `<div class="synthesis-grid">${temasHtml}${conexoesHtml}</div>` : ""}
        ${perguntasHtml}
      </div>
    </details>
  `;
}

export function renderTimelineView(filtered, state) {
  if (!filtered.length) return renderEmpty(state);

  const mensais = Array.isArray(state.sinteses?.mensais) ? state.sinteses.mensais : [];
  const semanais = Array.isArray(state.sinteses?.semanais) ? state.sinteses.semanais : [];

  const tituloPorNome = new Map();
  for (const item of state.allLinks || []) {
    if (item && item.nome) {
      tituloPorNome.set(item.nome, item.titulo || item.nome);
    }
  }

  const porMes = new Map();
  for (const item of filtered) {
    const mes = (item.dia || "").slice(0, 7) || "Sem data";
    const dia = item.dia || "Sem data";
    if (!porMes.has(mes)) porMes.set(mes, new Map());
    const dias = porMes.get(mes);
    if (!dias.has(dia)) dias.set(dia, []);
    dias.get(dia).push(item);
  }

  return Array.from(porMes.entries())
    .map(([mes, diasMap]) => {
      let totalMes = 0;
      const semanasDoMes = new Set();
      for (const arr of diasMap.values()) {
        totalMes += arr.length;
        for (const item of arr) {
          if (item.semana) semanasDoMes.add(item.semana);
        }
      }

      const sinteseMensal = mes !== "Sem data"
        ? mensais.find((s) => s && s.rotulo === mes)
        : null;

      const sintesesSemanais = mes !== "Sem data"
        ? semanais.filter(
            (s) =>
              s &&
              (s.mes === mes ||
                s.mes_fim === mes ||
                (s.rotulo && semanasDoMes.has(s.rotulo)))
          )
        : [];

      const sintesesHtml = [
        sinteseMensal ? renderSynthesisCard(sinteseMensal, "monthly", tituloPorNome) : "",
        ...sintesesSemanais.map((s) => renderSynthesisCard(s, "weekly", tituloPorNome)),
      ]
        .filter(Boolean)
        .join("");

      const diasHtml = Array.from(diasMap.entries())
        .map(([dia, itens]) => {
          const cards = itens.map((item, i) => renderLinkCard(item, i, state)).join("");
          return `
            <div class="timeline-day-group">
              <div class="timeline-day-marker">
                <strong>${escapeHtml(dia)}</strong>
                <span>${itens.length} link(s)</span>
              </div>
              <div class="timeline-day-items">${cards}</div>
            </div>
          `;
        })
        .join("");

      return `
        <section class="timeline-month">
          <div class="timeline-month-head">
            <span class="timeline-month-badge">${escapeHtml(mes === "Sem data" ? mes : formatarMesLongo(mes))}</span>
            <span class="kpi-sub">${totalMes} registro(s)</span>
            <span class="timeline-month-line"></span>
          </div>
          ${sintesesHtml ? `<div class="timeline-syntheses">${sintesesHtml}</div>` : ""}
          ${diasHtml}
        </section>
      `;
    })
    .join("");
}

export function renderConceptsView(derivados, state) {
  const { filtered } = derivados;
  const baseConcepts = derivados.constellationConcepts || derivados.conceptsList || [];
  const baseLinks = derivados.constellationLinks || state.allLinks || [];
  const activeSet = new Set(state.concepts.map(normalizar));

  const minAff = Number(state.constellationMinAffinity) || 0;
  const filterText = String(state.constellationFilter || "");
  const filterNorm = normalizar(filterText);
  const limit = state.constellationLimit !== undefined ? Number(state.constellationLimit) : 26;
  const scope = state.constellationScope === "filtered" ? "filtered" : "all";

  const exibidosNoGrafo = limit > 0 ? Math.min(limit, baseConcepts.length) : baseConcepts.length;

  // Índice de Conceitos: sem limite artificial — mostra todos (e respeita o campo de busca se preenchido)
  const listaIndice = filterNorm
    ? baseConcepts.filter(
        (c) => normalizar(c.nome).includes(filterNorm) || (c.key || "").includes(filterNorm)
      )
    : baseConcepts;

  const rankHtml = listaIndice
    .map((c) => {
      const ativo = activeSet.has(c.key);
      return `
        <button type="button" class="concept-rank-item ${ativo ? "active" : ""}" data-filter-concept="${escapeHtml(c.nome)}">
          <div>
            <strong>${escapeHtml(c.nome)}</strong>
            <div class="kpi-sub">${c.total} link(s) · ${c.diasCount} dia(s)</div>
          </div>
          <span class="concept-status-pill ${c.temPagina ? "wiki" : "cand"}">
            ${c.temPagina ? "Wiki" : "Candidato"}
          </span>
        </button>
      `;
    })
    .join("");

  const escopoRotulo = scope === "filtered" ? "filtro atual" : "acervo todo";

  return `
    <div class="concepts-layout">
      <section class="constellation-card">
        <div class="temporal-header">
          <div>
            <span class="temporal-eyebrow">CONSTELAÇÃO DE CONHECIMENTO · GRAVIDADE &amp; ELASTICIDADE</span>
            <h2 class="temporal-title">Arraste nós para sentir a elasticidade · Roda para zoom · Arraste o fundo para mover</h2>
          </div>
          <div class="constellation-cam-controls" role="group" aria-label="Controles de câmera da constelação">
            <button type="button" class="icon-btn compact" data-constellation-zoom="out" aria-label="Afastar zoom" title="Afastar zoom">−</button>
            <button type="button" class="action-btn ghost compact-btn" data-constellation-zoom="reset" title="Restaurar câmera (1:1)">1:1</button>
            <button type="button" class="icon-btn compact" data-constellation-zoom="in" aria-label="Aproximar zoom" title="Aproximar zoom">+</button>
            <button type="button" class="action-btn ghost" data-action="constellation-pulse" title="Aplicar pulso gravitacional para reequilibrar as molas">↺ Reequilibrar</button>
          </div>
        </div>
        <div class="constellation-toolbar">
          <input
            type="search"
            id="constellation-filter-input"
            class="constellation-search-input"
            value="${escapeHtml(filterText)}"
            placeholder="Filtrar conceitos no grafo e no índice…"
            autocomplete="off"
            spellcheck="false"
            aria-label="Filtrar conceitos no grafo e no índice"
          />
          <div class="segmented" role="group" aria-label="Escopo dos dados na constelação">
            <button type="button" class="seg-btn ${scope === "all" ? "active" : ""}" data-constellation-scope="all" title="Usar todos os links do acervo">Acervo todo</button>
            <button type="button" class="seg-btn ${scope === "filtered" ? "active" : ""}" data-constellation-scope="filtered" title="Usar apenas os links filtrados na barra lateral">Filtro atual (${filtered.length})</button>
          </div>
          <div class="segmented" role="group" aria-label="Quantidade de nós na constelação">
            <button type="button" class="seg-btn ${limit === 26 ? "active" : ""}" data-constellation-limit="26">26</button>
            <button type="button" class="seg-btn ${limit === 50 ? "active" : ""}" data-constellation-limit="50">50</button>
            <button type="button" class="seg-btn ${limit === 100 ? "active" : ""}" data-constellation-limit="100">100</button>
            <button type="button" class="seg-btn ${limit === 0 ? "active" : ""}" data-constellation-limit="0">Todos</button>
          </div>
          <div class="segmented" role="group" aria-label="Filtro de afinidade das conexões">
            <button type="button" class="seg-btn ${minAff === 0 ? "active" : ""}" data-constellation-affinity="0">Todos</button>
            <button type="button" class="seg-btn ${minAff === 0.35 ? "active" : ""}" data-constellation-affinity="0.35">Médios+</button>
            <button type="button" class="seg-btn ${minAff === 0.58 ? "active" : ""}" data-constellation-affinity="0.58">Fortes</button>
          </div>
        </div>
        ${renderConstelacaoConceitos(baseConcepts, baseLinks, state.concepts, {
          minAffinity: minAff,
          filterText,
          limit,
        })}
        <div class="constellation-legend">
          <span class="constellation-shown-pill">Exibindo ${exibidosNoGrafo} de ${baseConcepts.length} conceitos (${escopoRotulo})</span>
          <span class="legend-item"><span class="legend-dot wiki"></span>Com página em 20_WIKI/</span>
          <span class="legend-item"><span class="legend-dot cand"></span>Candidato (#acao/expandir)</span>
          <span class="legend-item"><span class="legend-dot sel"></span>Selecionado (atração central)</span>
          <span class="legend-item"><span class="legend-line strong"></span>Elo próximo (alta elasticidade)</span>
          <span class="legend-item"><span class="legend-line weak"></span>Elo distante (mola suave)</span>
        </div>
      </section>

      <section class="concepts-rank-card">
        <div class="temporal-header">
          <div>
            <span class="temporal-eyebrow">ÍNDICE DE CONCEITOS · ${escapeHtml(escopoRotulo.toUpperCase())}</span>
            <h2 class="temporal-title">${listaIndice.length} de ${baseConcepts.length} conceitos</h2>
          </div>
        </div>
        <div class="concept-rank-list">
          ${rankHtml || `<p class="filters-empty">Nenhum conceito encontrado para este recorte.</p>`}
        </div>
      </section>
    </div>

    ${
      state.concepts.length
        ? `
          <section class="cat-cluster-section">
            <div class="cluster-header">
              <h3 class="cluster-title">Links conectados a: ${escapeHtml(state.concepts.join(", "))} (${filtered.length})</h3>
            </div>
            ${renderExplorerView(filtered, state)}
          </section>
        `
        : ""
    }
  `;
}

export function renderAssistantView(state) {
  const sugestoes = [
    "O que eu salvei sobre agentes de IA e LLMs?",
    "Quais ferramentas de automação e homelab estão no acervo?",
    "Quais referências sobre Obsidian e segundo cérebro foram aplicadas?",
    "Resuma o que guardei de documentação técnica recente",
  ];

  const quotaInfo = state.chatQuota
    ? `Cota horária do painel: ${state.chatQuota.na_ultima_hora ?? 0}/${state.chatQuota.teto_por_hora ?? 20} chamadas`
    : state.sourceMode === "live"
      ? "Conectado ao endpoint /api/chat (busca léxica + síntese do modelo configurado)"
      : "Modo Demonstração: executa busca semântica local inteligente sobre o acervo de exemplo";

  const historico = state.chatHistory
    .map((entry) => {
      const citas = (entry.citacoes || [])
        .map(
          (c) => `
            <button type="button" class="citation-row" data-open-link="${escapeHtml(c.nome)}">
              <span><strong>${escapeHtml(c.titulo || c.nome)}</strong> · <span class="kpi-sub">${escapeHtml(c.dia || "")}</span></span>
              <span class="micro-reset">inspecionar →</span>
            </button>
          `
        )
        .join("");

      return `
        <article class="chat-answer">
          <div class="rail-heading">Pergunta · ${escapeHtml(entry.quando)}</div>
          <strong>${escapeHtml(entry.pergunta)}</strong>
          <p class="chat-answer-text">${escapeHtml(entry.texto)}</p>
          ${citas ? `<div class="chat-citations"><div class="rail-heading">Referências no seu acervo</div>${citas}</div>` : ""}
        </article>
      `;
    })
    .join("");

  return `
    <div class="assistant-shell">
      <section class="assistant-card">
        <div>
          <span class="temporal-eyebrow">CONSULTA EM LINGUAGEM NATURAL · BUSCA SOBRE O ACERVO</span>
          <h2 class="temporal-title">Pergunte ao seu histórico de links cadastrados</h2>
          <p class="kpi-sub">${escapeHtml(quotaInfo)}</p>
        </div>

        <form id="assistant-form" class="assistant-form">
          <input
            id="assistant-input"
            class="assistant-input"
            type="text"
            placeholder="Ex.: o que eu salvei sobre Tailscale, Obsidian CLI ou agentes de IA?"
            autocomplete="off"
            ${state.chatLoading ? "disabled" : ""}
          />
          <button type="submit" class="assistant-submit" ${state.chatLoading ? "disabled" : ""}>
            ${state.chatLoading ? "Consultando…" : "Perguntar"}
          </button>
        </form>

        <div class="prompt-suggestions">
          ${sugestoes
            .map(
              (s) => `<button type="button" class="prompt-pill" data-ask="${escapeHtml(s)}">${escapeHtml(s)}</button>`
            )
            .join("")}
        </div>
      </section>

      ${historico || `<div class="empty-state"><h3>Faça sua primeira pergunta</h3><p>A resposta cita apenas links que existem no seu acervo — nada inventado fora das suas capturas.</p></div>`}
    </div>
  `;
}
