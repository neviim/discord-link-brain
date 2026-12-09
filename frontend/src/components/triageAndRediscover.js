/**
 * Visões dedicadas de curadoria ativa e ressurgimento do LinkBrain Observatory:
 *  - Ritual de Triagem (modo foco 1-por-vez com atalhos 1–4, S, Z)
 *  - Redescobrir do Passado (sorteio de links antigos somente-leitura)
 *
 * 100% escapado contra XSS, zero inline styles, zero inline event handlers.
 */

import { areaMeta, catMeta, CATEGORIAS_ORDEM, triagemMeta } from "../data/taxonomy.js";
import { escapeHtml } from "../state/searchEngine.js";

function catClass(cat) {
  return `cat-${CATEGORIAS_ORDEM.includes(cat) ? cat : "outro"}`;
}

function safeHref(url) {
  const s = String(url || "").trim();
  if (/^https?:\/\//i.test(s)) return escapeHtml(s);
  return "#";
}

function renderStarPicker(link) {
  const notaAtual = link.nota != null ? Number(link.nota) : 0;
  const estrelas = [1, 2, 3, 4, 5]
    .map((i) => {
      const preenchida = i <= notaAtual;
      return `<button type="button" class="star-btn ${preenchida ? "filled" : ""}" data-avaliar="${i}" data-nota="${escapeHtml(link.nome)}" aria-label="Avaliar com ${i} estrela${i > 1 ? "s" : ""}" title="${i}/5 estrelas">${preenchida ? "★" : "☆"}</button>`;
    })
    .join("");

  return `
    <div class="star-picker">
      <div class="star-group" role="group" aria-label="Avaliação rápida de 1 a 5 estrelas">
        ${estrelas}
      </div>
      <span class="kpi-sub">${link.nota != null ? `${link.nota}/5` : "Sem avaliação"}</span>
      ${
        link.nota != null
          ? `<button type="button" class="micro-reset" data-avaliar="" data-nota="${escapeHtml(link.nome)}">limpar</button>`
          : ""
      }
    </div>
  `;
}

export function renderTriageView(state, derivados) {
  const triage = state.triage || {
    scope: "inbox",
    queue: [],
    index: 0,
    done: 0,
    stats: { inbox: 0, lido: 0, aplicado: 0, descartado: 0, pulados: 0 },
    history: [],
  };

  const inboxCount = derivados?.smartCounts?.inbox ?? 0;
  const filteredCount = derivados?.filtered?.length ?? 0;

  // 1) Tela inicial (nenhuma fila iniciada)
  if (!triage.queue.length) {
    return `
      <div class="triage-stage">
        <section class="triage-focus-card triage-intro-card">
          <span class="temporal-eyebrow">RITUAL DE TRIAGEM · FOCO UM POR VEZ</span>
          <h2 class="triage-title">Transforme links acumulados em decisões claras</h2>
          <p class="triage-lead">
            Revise um registro por vez sem distrações, avalie com estrelas e decida o destino direto pelo teclado.
            Descartar o que perdeu relevância é tão valioso quanto aplicar o que importa.
          </p>

          <div class="triage-start-actions">
            <button
              type="button"
              class="triage-decision-btn tri-inbox"
              data-start-triage="inbox"
              ${inboxCount === 0 ? "disabled" : ""}
            >
              <span>⚡ Iniciar Ritual da Fila Inbox</span>
              <span class="triage-count-pill">${inboxCount}</span>
            </button>
            <button
              type="button"
              class="triage-decision-btn tri-lido"
              data-start-triage="filtered"
              ${filteredCount === 0 ? "disabled" : ""}
            >
              <span>◈ Triar Recorte Filtrado</span>
              <span class="triage-count-pill">${filteredCount}</span>
            </button>
          </div>

          <div class="triage-shortcuts-box">
            <div class="rail-heading">Atalhos durante o ritual</div>
            <div class="triage-shortcuts-grid">
              <span><kbd>1</kbd> Manter Inbox</span>
              <span><kbd>2</kbd> Marcar Lido</span>
              <span><kbd>3</kbd> Marcar Aplicado</span>
              <span><kbd>4</kbd> Descartar</span>
              <span><kbd>S</kbd> Pular item</span>
              <span><kbd>Z</kbd> Voltar ao anterior</span>
            </div>
          </div>
        </section>
      </div>
    `;
  }

  // 2) Ritual concluído
  if (triage.index >= triage.queue.length) {
    const stats = triage.stats || {};
    return `
      <div class="triage-stage">
        <section class="triage-focus-card triage-complete-card">
          <span class="temporal-eyebrow">SESSÃO FINALIZADA · ${triage.queue.length} ITEM(NS) REVISADO(S)</span>
          <h2 class="triage-title">Ritual Concluído</h2>
          <p class="triage-lead">
            Você passou por toda a fila ${triage.scope === "filtered" ? "do recorte filtrado" : "Inbox"} e consolidou suas decisões no acervo.
          </p>

          <div class="triage-summary-grid">
            <div class="triage-stat-card tri-lido">
              <span>Lidos</span>
              <strong>${stats.lido || 0}</strong>
            </div>
            <div class="triage-stat-card tri-aplicado">
              <span>Aplicados</span>
              <strong>${stats.aplicado || 0}</strong>
            </div>
            <div class="triage-stat-card tri-descartado">
              <span>Descartados</span>
              <strong>${stats.descartado || 0}</strong>
            </div>
            <div class="triage-stat-card tri-inbox">
              <span>Mantidos em Inbox</span>
              <strong>${stats.inbox || 0}</strong>
            </div>
            <div class="triage-stat-card">
              <span>Pulados</span>
              <strong>${stats.pulados || 0}</strong>
            </div>
          </div>

          <div class="triage-start-actions">
            <button
              type="button"
              class="action-btn"
              data-start-triage="inbox"
              ${inboxCount === 0 ? "disabled" : ""}
            >
              Nova rodada Inbox (${inboxCount})
            </button>
            <button
              type="button"
              class="action-btn ghost"
              data-start-triage="filtered"
              ${filteredCount === 0 ? "disabled" : ""}
            >
              Triar recorte filtrado (${filteredCount})
            </button>
            <button type="button" class="action-btn ghost" data-triage-exit="1">
              Voltar ao acervo
            </button>
          </div>
        </section>
      </div>
    `;
  }

  // 3) Em andamento
  const nomeAtual = triage.queue[triage.index];
  const link = state.allLinks.find((l) => l.nome === nomeAtual);
  const passoAtual = triage.index + 1;
  const totalFila = triage.queue.length;

  const progressHeader = `
    <div class="triage-progress-head">
      <div class="triage-progress-meta">
        <span class="temporal-eyebrow">RITUAL DE TRIAGEM · ${triage.scope === "filtered" ? "RECORTE FILTRADO" : "FILA INBOX"}</span>
        <strong class="triage-step-label">${passoAtual} de ${totalFila}</strong>
      </div>
      <div class="triage-progress-actions">
        <button type="button" class="action-btn ghost" data-triage-undo="1" ${triage.index <= 0 ? "disabled" : ""}>
          ← Voltar (Z)
        </button>
        <button type="button" class="action-btn ghost" data-triage-exit="1">
          Encerrar sessão
        </button>
      </div>
    </div>
    <progress class="ratio-meter" value="${passoAtual}" max="${totalFila}" aria-label="Progresso do ritual de triagem"></progress>
  `;

  if (!link) {
    return `
      <div class="triage-stage">
        ${progressHeader}
        <section class="triage-focus-card">
          <h2 class="triage-title">Registro não encontrado no estado atual</h2>
          <p class="triage-lead">A nota <code>${escapeHtml(nomeAtual)}</code> pode ter sido renomeada ou removida do vault.</p>
          <div class="triage-start-actions">
            <button type="button" class="action-btn" data-triage-skip="1">Pular para o próximo (S)</button>
            <button type="button" class="action-btn ghost" data-triage-undo="1" ${triage.index <= 0 ? "disabled" : ""}>Voltar (Z)</button>
          </div>
        </section>
      </div>
    `;
  }

  const cm = catMeta(link.categoria);
  const tm = triagemMeta(link.triagem);
  const am = areaMeta(link.area);

  const conceptsHtml = (link.conceitos || [])
    .map((c) => {
      const ehWiki = !link._semPaginaSet?.has(c);
      return `<span class="concept-tag ${ehWiki ? "wiki" : ""}">${escapeHtml(c)}</span>`;
    })
    .join("");

  const notasPreview = (link.minhas_notas || "").trim();

  return `
    <div class="triage-stage">
      ${progressHeader}

      <article class="triage-focus-card ${catClass(link.categoria)}">
        <div class="triage-card-meta">
          <div class="triage-card-badges">
            <span class="cat-badge ${catClass(link.categoria)}">${cm.icon}<span>${escapeHtml(cm.label)}</span></span>
            <span class="triagem-badge ${escapeHtml(link.triagem)}">${escapeHtml(tm.label)}</span>
          </div>
          <span class="kpi-sub">
            ${escapeHtml(link.dia || "sem data")} · ${escapeHtml(link.dominio || "link")}${link.area ? ` · ${escapeHtml(am.label)}` : ""}
          </span>
        </div>

        <h2 class="triage-title">${escapeHtml(link.titulo || link.nome)}</h2>

        ${
          link.url
            ? `
              <div class="inspector-url-box">
                <a href="${safeHref(link.url)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(link.url)}">${escapeHtml(link.url)}</a>
                <a href="${safeHref(link.url)}" target="_blank" rel="noopener noreferrer" class="micro-reset">abrir link ↗</a>
              </div>
            `
            : ""
        }

        <div class="triage-section">
          <h4>Resumo</h4>
          <p class="triage-summary-text">${escapeHtml(link.resumo || "Sem resumo registrado nesta nota.")}</p>
        </div>

        ${
          link.porque_importa
            ? `
              <div class="triage-section">
                <h4>Por que importa</h4>
                <div class="triage-why-box">${escapeHtml(link.porque_importa)}</div>
              </div>
            `
            : ""
        }

        ${
          conceptsHtml
            ? `
              <div class="triage-section">
                <h4>Conceitos (${(link.conceitos || []).length})</h4>
                <div class="card-concepts">${conceptsHtml}</div>
              </div>
            `
            : ""
        }

        <div class="triage-card-extras">
          <div class="triage-section">
            <h4>Avaliação rápida</h4>
            ${renderStarPicker(link)}
          </div>

          <div class="triage-section">
            <h4>## Minhas notas</h4>
            ${
              notasPreview
                ? `<p class="triage-notes-preview">${escapeHtml(notasPreview)}</p>`
                : `<span class="filters-empty">Nenhuma anotação pessoal ainda.</span>`
            }
          </div>
        </div>

        <div class="triage-card-footer">
          <span class="kpi-sub">${escapeHtml(link.autor ? `Autor/canal: ${link.autor}` : link.nome)}</span>
          <button type="button" class="action-btn ghost" data-open-link="${escapeHtml(link.nome)}">
            Abrir inspetor completo
          </button>
        </div>
      </article>

      <div class="triage-decision-bar" role="group" aria-label="Decisão de triagem">
        <button type="button" class="triage-decision-btn tri-inbox ${link.triagem === "inbox" ? "current" : ""}" data-triage-decide="inbox">
          <kbd>1</kbd>
          <span>Manter Inbox</span>
        </button>
        <button type="button" class="triage-decision-btn tri-lido ${link.triagem === "lido" ? "current" : ""}" data-triage-decide="lido">
          <kbd>2</kbd>
          <span>Lido</span>
        </button>
        <button type="button" class="triage-decision-btn tri-aplicado ${link.triagem === "aplicado" ? "current" : ""}" data-triage-decide="aplicado">
          <kbd>3</kbd>
          <span>Aplicado</span>
        </button>
        <button type="button" class="triage-decision-btn tri-descartado ${link.triagem === "descartado" ? "current" : ""}" data-triage-decide="descartado">
          <kbd>4</kbd>
          <span>Descartado</span>
        </button>
        <button type="button" class="triage-decision-btn skip" data-triage-skip="1">
          <kbd>S</kbd>
          <span>Pular</span>
        </button>
      </div>
    </div>
  `;
}

export function renderRediscoverView(state) {
  const rd = state.rediscover || {
    loading: false,
    itens: [],
    elegiveis: 0,
    dias: 30,
    n: 5,
    seed: "",
    hoje: "",
    carregado: false,
  };

  const diasOpcoes = [15, 30, 60, 90];
  const nOpcoes = [3, 5, 8];

  const diasBtns = diasOpcoes
    .map(
      (d) =>
        `<button type="button" class="seg-btn ${Number(rd.dias) === d ? "active" : ""}" data-rediscover-dias="${d}">${d}d</button>`
    )
    .join("");

  const nBtns = nOpcoes
    .map(
      (qtd) =>
        `<button type="button" class="seg-btn ${Number(rd.n) === qtd ? "active" : ""}" data-rediscover-n="${qtd}">${qtd}</button>`
    )
    .join("");

  let corpoHtml = "";

  if (rd.loading) {
    corpoHtml = `
      <div class="empty-state">
        <h3>Garimpando links antigos no acervo…</h3>
        <p>Selecionando registros com ${escapeHtml(rd.dias)}+ dias preservando somente leitura.</p>
      </div>
    `;
  } else if (!rd.itens.length) {
    corpoHtml = `
      <div class="empty-state">
        <h3>Nenhum link elegível com ${escapeHtml(rd.dias)}+ dias</h3>
        <p>
          Não há registros não-descartados antigos o suficiente para este corte de idade mínima.
          Tente reduzir o filtro de dias para revisitar capturas mais recentes.
        </p>
        ${
          Number(rd.dias) > 15
            ? `<button type="button" class="action-btn" data-rediscover-dias="15">Reduzir idade mínima para 15 dias</button>`
            : `<button type="button" class="action-btn ghost" data-rediscover-reroll="1">⟲ Tentar novamente</button>`
        }
      </div>
    `;
  } else {
    const cards = rd.itens
      .map((item) => {
        const cm = catMeta(item.categoria);
        const tm = triagemMeta(item.triagem);
        const am = areaMeta(item.area);
        const idade = Number.isFinite(Number(item.idade_dias)) ? `${item.idade_dias} dias` : "antigo";

        const conceptsHtml = (item.conceitos || [])
          .slice(0, 5)
          .map((c) => {
            const ehWiki = !item._semPaginaSet?.has(c);
            return `<button type="button" class="concept-tag ${ehWiki ? "wiki" : ""}" data-filter-concept="${escapeHtml(c)}">${escapeHtml(c)}</button>`;
          })
          .join("");

        return `
          <article class="link-card rediscover-card ${catClass(item.categoria)}">
            <div class="card-meta-top">
              <div class="rediscover-badges">
                <span class="age-badge">há ${escapeHtml(idade)}</span>
                <span class="cat-badge ${catClass(item.categoria)}">${cm.icon}<span>${escapeHtml(cm.label)}</span></span>
              </div>
              <span class="triagem-badge ${escapeHtml(item.triagem)}">${escapeHtml(tm.label)}</span>
            </div>

            <h3 class="card-title">${escapeHtml(item.titulo || item.nome)}</h3>

            ${item.resumo ? `<p class="card-summary">${escapeHtml(item.resumo)}</p>` : ""}

            ${
              item.porque_importa
                ? `<div class="card-why"><strong>Por que importa:</strong> ${escapeHtml(item.porque_importa)}</div>`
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
            </div>

            <div class="rediscover-actions">
              <button type="button" class="action-btn" data-open-link="${escapeHtml(item.nome)}">Abrir detalhes</button>
              <button type="button" class="action-btn ghost" data-triar="lido" data-nota="${escapeHtml(item.nome)}">Marcar Lido</button>
              <button type="button" class="action-btn ghost" data-triar="aplicado" data-nota="${escapeHtml(item.nome)}">Aplicado</button>
              <button type="button" class="action-btn ghost" data-triar="descartado" data-nota="${escapeHtml(item.nome)}">Descartado</button>
            </div>
          </article>
        `;
      })
      .join("");

    corpoHtml = `<div class="rediscover-grid">${cards}</div>`;
  }

  return `
    <div class="rediscover-shell">
      <section class="rediscover-head">
        <div class="rediscover-head-copy">
          <span class="temporal-eyebrow">MEMÓRIA DE LONGO PRAZO · SOMENTE LEITURA</span>
          <h2 class="temporal-title">Redescobrir do Passado · Ressurgimento</h2>
          <p class="kpi-sub">
            ${escapeHtml(rd.elegiveis)} link(s) elegíveis com ${escapeHtml(rd.dias)}+ dias · somente leitura, sem postar no Discord${rd.hoje ? ` · ref. ${escapeHtml(rd.hoje)}` : ""}
          </p>
        </div>

        <div class="rediscover-controls">
          <div class="rediscover-control-group">
            <span class="kpi-sub">Idade mín.</span>
            <div class="segmented" role="group" aria-label="Idade mínima em dias">
              ${diasBtns}
            </div>
          </div>

          <div class="rediscover-control-group">
            <span class="kpi-sub">Qtd.</span>
            <div class="segmented" role="group" aria-label="Quantidade de links sorteados">
              ${nBtns}
            </div>
          </div>

          <button type="button" class="action-btn" data-rediscover-reroll="1" ${rd.loading ? "disabled" : ""}>
            ⟲ Sortear novos links
          </button>
        </div>
      </section>

      ${corpoHtml}
    </div>
  `;
}
