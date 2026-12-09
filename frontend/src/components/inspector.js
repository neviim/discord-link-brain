/**
 * Drawer lateral de Inspeção, Metadados e Triagem em 1 clique.
 */

import {
  areaMeta,
  AREAS_META,
  catMeta,
  CATEGORIAS_META,
  CATEGORIAS_ORDEM,
  TRIAGENS_META,
} from "../data/taxonomy.js";
import { encontrarRelacionados, escapeHtml } from "../state/searchEngine.js";

function safeHref(url) {
  const s = String(url || "").trim();
  if (/^https?:\/\//i.test(s)) return escapeHtml(s);
  return "#";
}

function obsidianHref(nome, vaultNome) {
  const file = encodeURIComponent(`50_LINKS/${String(nome || "")}`);
  const vault = String(vaultNome || "").trim();
  const raw = vault
    ? `obsidian://open?vault=${encodeURIComponent(vault)}&file=${file}`
    : `obsidian://open?file=${file}`;
  return escapeHtml(raw);
}

export function renderInspector(link, state, indexInfo) {
  if (!link) return "";
  const cm = catMeta(link.categoria);
  const am = areaMeta(link.area);
  const catCls = `cat-${CATEGORIAS_ORDEM.includes(link.categoria) ? link.categoria : "outro"}`;

  const conceptsHtml = (link.conceitos || [])
    .map((c) => {
      const ehWiki = !link._semPaginaSet.has(c);
      return `<button type="button" class="concept-tag ${ehWiki ? "wiki" : ""}" data-filter-concept="${escapeHtml(c)}">${escapeHtml(c)}${
        ehWiki ? "" : " · candidato"
      }</button>`;
    })
    .join("");

  const triageButtons = Object.entries(TRIAGENS_META)
    .map(([key, meta]) => {
      const atual = link.triagem === key;
      return `
        <button type="button" class="triage-btn ${atual ? "current" : ""}" data-triar="${escapeHtml(key)}" data-nota="${escapeHtml(link.nome)}">
          <span>${escapeHtml(meta.label)}</span>
          <kbd>${meta.key}</kbd>
        </button>
      `;
    })
    .join("");

  const notaAtual = link.nota != null ? Number(link.nota) : 0;
  const starButtons = [1, 2, 3, 4, 5]
    .map((i) => {
      const preenchida = i <= notaAtual;
      return `<button type="button" class="star-btn ${preenchida ? "filled" : ""}" data-avaliar="${i}" data-nota="${escapeHtml(link.nome)}" aria-label="Avaliar com ${i} estrela${i > 1 ? "s" : ""}" title="${i}/5 estrelas">${preenchida ? "★" : "☆"}</button>`;
    })
    .join("");

  const relacionados = encontrarRelacionados(link, state.allLinks, 5);
  const relacionadosHtml = relacionados
    .map(({ link: rel, motivos }) => {
      const relCat = catMeta(rel.categoria);
      const relCatCls = `cat-${CATEGORIAS_ORDEM.includes(rel.categoria) ? rel.categoria : "outro"}`;
      const chipsMotivos = (motivos || [])
        .slice(0, 3)
        .map((m) => `<span class="related-reason-chip">${escapeHtml(m)}</span>`)
        .join("");
      return `
        <button type="button" class="related-card" data-open-link="${escapeHtml(rel.nome)}">
          <div class="related-card-top">
            <span class="cat-badge ${relCatCls}">${relCat.icon}<span>${escapeHtml(relCat.label)}</span></span>
            <span class="kpi-sub">${escapeHtml(rel.dia || "sem data")}</span>
          </div>
          <strong class="related-card-title">${escapeHtml(rel.titulo || rel.nome)}</strong>
          ${chipsMotivos ? `<div class="related-reasons">${chipsMotivos}</div>` : ""}
        </button>
      `;
    })
    .join("");

  const catAtual = CATEGORIAS_ORDEM.includes(link.categoria) ? link.categoria : "outro";
  const catOptions = CATEGORIAS_ORDEM.map((cat) => {
    const label = CATEGORIAS_META[cat]?.label || cat;
    const sel = cat === catAtual ? " selected" : "";
    return `<option value="${escapeHtml(cat)}"${sel}>${escapeHtml(label)}</option>`;
  }).join("");

  const areasOficiais = Object.keys(AREAS_META);
  const areaAtual = String(link.area || "");
  const areaDesconhecida = areaAtual && !areasOficiais.includes(areaAtual);
  const areaOptions = [
    !areaAtual ? `<option value="" selected disabled>Sem área</option>` : "",
    areaDesconhecida
      ? `<option value="${escapeHtml(areaAtual)}" selected>${escapeHtml(am.full)}</option>`
      : "",
    ...areasOficiais.map((areaKey) => {
      const label = AREAS_META[areaKey]?.full || areaKey;
      const sel = areaKey === areaAtual ? " selected" : "";
      return `<option value="${escapeHtml(areaKey)}"${sel}>${escapeHtml(label)}</option>`;
    }),
  ]
    .filter(Boolean)
    .join("");

  return `
    <div class="inspector-head">
      <div>
        <span class="cat-badge ${catCls}">${cm.icon}<span>${escapeHtml(cm.label)}</span></span>
        <h2 class="inspector-title">${escapeHtml(link.titulo || link.nome)}</h2>
      </div>
      <button type="button" class="icon-btn" data-close-inspector="1" aria-label="Fechar painel">×</button>
    </div>

    <div class="inspector-url-box">
      <a class="inspector-url-link" href="${safeHref(link.url)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(link.url)}">${escapeHtml(link.url || "Sem URL")}</a>
      <div class="inspector-url-actions">
        <button type="button" class="micro-reset" data-copy-url="${escapeHtml(link.url || "")}">copiar</button>
        <a class="action-btn inspector-obsidian-btn" href="${obsidianHref(link.nome, state.vaultNome)}" title="Abrir nota diretamente no Obsidian">
          <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
          <span>Abrir no Obsidian</span>
        </a>
      </div>
    </div>

    <section class="inspector-block">
      <h4>Resumo</h4>
      <p>${escapeHtml(link.resumo || "Sem resumo registrado nesta nota.")}</p>
    </section>

    ${
      link.porque_importa
        ? `
          <section class="inspector-block">
            <h4>Por que importa</h4>
            <div class="card-why">${escapeHtml(link.porque_importa)}</div>
          </section>
        `
        : ""
    }

    <section class="inspector-block">
      <h4>Triagem rápida ${state.sourceMode === "live" ? "· salva direto em 50_LINKS/" : "· modo demo"}</h4>
      <div class="triage-action-grid">${triageButtons}</div>
    </section>

    <section class="inspector-block">
      <h4>Classificação (Categoria &amp; Área) ${state.sourceMode === "live" ? "· salva no frontmatter" : "· modo demo"}</h4>
      <div class="reclassify-grid">
        <label class="reclassify-field">
          <span>Categoria</span>
          <select class="sort-select" data-reclassificar="categoria" data-nota="${escapeHtml(link.nome)}">
            ${catOptions}
          </select>
        </label>
        <label class="reclassify-field">
          <span>Área</span>
          <select class="sort-select" data-reclassificar="area" data-nota="${escapeHtml(link.nome)}">
            ${areaOptions}
          </select>
        </label>
      </div>
    </section>

    <section class="inspector-block">
      <h4>Avaliação ${state.sourceMode === "live" ? "· salva no frontmatter" : "· modo demo"}</h4>
      <div class="star-picker">
        <div class="star-group" role="group" aria-label="Avaliação de 1 a 5 estrelas">
          ${starButtons}
        </div>
        <span class="kpi-sub">${link.nota != null ? `${link.nota}/5` : "Sem avaliação"}</span>
        ${
          link.nota != null
            ? `<button type="button" class="micro-reset" data-avaliar="" data-nota="${escapeHtml(link.nome)}">limpar</button>`
            : ""
        }
      </div>
    </section>

    <section class="inspector-block">
      <h4>## Minhas notas ${state.sourceMode === "live" ? "· preservadas em 50_LINKS/" : "· modo demo"}</h4>
      <textarea id="inspector-notes-input" class="notes-textarea" rows="4" placeholder="Suas anotações pessoais sobre este link (preservadas mesmo com --force no vault)...">${escapeHtml(link.minhas_notas || "")}</textarea>
      <div class="notes-actions">
        <span id="inspector-notes-status" class="kpi-sub">Ctrl+Enter para salvar</span>
        <button type="button" class="action-btn" data-save-notes="${escapeHtml(link.nome)}">Salvar notas</button>
      </div>
    </section>

    <section class="inspector-block">
      <h4>Conceitos (${(link.conceitos || []).length})</h4>
      <div class="card-concepts">
        ${conceptsHtml || `<span class="filters-empty">Nenhum conceito extraído.</span>`}
      </div>
    </section>

    <section class="inspector-block">
      <h4>Links Relacionados (${relacionados.length})</h4>
      <div class="related-list">
        ${relacionadosHtml || `<span class="filters-empty">Nenhum outro link semelhante encontrado no acervo.</span>`}
      </div>
    </section>

    <section class="inspector-block">
      <h4>Telemetria do Registro</h4>
      <div class="inspector-meta-grid">
        <div class="meta-cell">
          <span>CAPTURADO EM</span>
          <strong>${escapeHtml(link.dia || "—")} ${link.semana ? `(${escapeHtml(link.semana)})` : ""}</strong>
        </div>
        <div class="meta-cell">
          <span>DOMÍNIO</span>
          <strong>${escapeHtml(link.dominio || "—")}</strong>
        </div>
        <div class="meta-cell">
          <span>ÁREA DO VAULT</span>
          <strong>${escapeHtml(am.full)}</strong>
        </div>
        <div class="meta-cell">
          <span>AVALIAÇÃO</span>
          <strong>${link.nota != null ? `${"★".repeat(link.nota)} (${link.nota}/5)` : "Não avaliado"}</strong>
        </div>
        <div class="meta-cell">
          <span>AUTOR / CANAL</span>
          <strong>${escapeHtml(link.autor || "—")}</strong>
        </div>
        <div class="meta-cell">
          <span>ARQUIVO DA NOTA</span>
          <strong>${escapeHtml(link.nome)}</strong>
        </div>
      </div>
    </section>

    <div class="inspector-nav-row">
      <button type="button" class="action-btn ghost" data-step-inspector="-1" ${indexInfo.idx <= 0 ? "disabled" : ""}>← Anterior (K)</button>
      <span class="kpi-sub">${indexInfo.idx >= 0 ? `${indexInfo.idx + 1} de ${indexInfo.total}` : ""}</span>
      <button type="button" class="action-btn ghost" data-step-inspector="1" ${
        indexInfo.idx < 0 || indexInfo.idx >= indexInfo.total - 1 ? "disabled" : ""
      }>Próximo (J) →</button>
    </div>
  `;
}
