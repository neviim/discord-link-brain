/**
 * Módulos auxiliares do LinkBrain Observatory:
 *  1. Omnibox Autocomplete (`gerarSugestoesOmnibox`, `renderOmniboxDropdown`)
 *  2. Popover de Saúde do Pipeline (`renderPipelinePopover`)
 *  3. Card "Taxa de Valor por Fonte" (`renderDomainValueCard`)
 *
 * 100% escapado contra XSS, zero inline styles e zero inline event handlers.
 */

import {
  areaMeta,
  AREAS_META,
  catMeta,
  CATEGORIAS_ORDEM,
  triagemMeta,
  TRIAGENS_META,
} from "../data/taxonomy.js";
import { escapeHtml, normalizar } from "../state/searchEngine.js";

const ATALHOS_OPERADORES = [
  { token: "cat:", label: "cat:", meta: "Filtrar por categoria" },
  { token: "area:", label: "area:", meta: "Filtrar por área" },
  { token: "triagem:", label: "triagem:", meta: "Filtrar por estado de triagem" },
  { token: "dom:", label: "dom:", meta: "Filtrar por domínio" },
  { token: "conceito:", label: "conceito:", meta: "Filtrar por conceito" },
  { token: "nota:", label: "nota:", meta: "Avaliação mínima (1 a 5)" },
];

function formatarTokenValor(prefixoOp, valor) {
  const texto = String(valor || "").trim();
  if (!texto) return `${prefixoOp}:`;
  return /\s/.test(texto) ? `${prefixoOp}:"${texto}"` : `${prefixoOp}:${texto}`;
}

function extrairContagensFallback(allLinks, derivados) {
  const deriv = derivados || {};
  const links = Array.isArray(allLinks) ? allLinks : [];

  let catCounts = deriv.catCounts;
  let areaCounts = deriv.areaCounts;
  let triagemCounts = deriv.triagemCounts;
  let domainCounts = deriv.domainCounts;
  let conceptsList = deriv.conceptsList;

  if (!catCounts || !areaCounts || !triagemCounts || !domainCounts || !conceptsList) {
    const cats = {};
    const areas = {};
    const triagens = { inbox: 0, lido: 0, aplicado: 0, descartado: 0 };
    const doms = {};
    const conceptMap = new Map();

    for (const item of links) {
      if (!item) continue;
      if (item.categoria) cats[item.categoria] = (cats[item.categoria] || 0) + 1;
      if (item.area) areas[item.area] = (areas[item.area] || 0) + 1;
      const tri = item.triagem || "inbox";
      triagens[tri] = (triagens[tri] || 0) + 1;
      if (item.dominio) doms[item.dominio] = (doms[item.dominio] || 0) + 1;

      for (const c of item.conceitos || []) {
        const k = normalizar(c);
        if (!k) continue;
        if (!conceptMap.has(k)) {
          conceptMap.set(k, { nome: c, key: k, total: 0 });
        }
        conceptMap.get(k).total += 1;
      }
    }

    if (!catCounts) catCounts = cats;
    if (!areaCounts) areaCounts = areas;
    if (!triagemCounts) triagemCounts = triagens;
    if (!domainCounts) domainCounts = doms;
    if (!conceptsList) {
      conceptsList = Array.from(conceptMap.values()).sort(
        (a, b) => b.total - a.total || a.nome.localeCompare(b.nome, "pt-BR")
      );
    }
  }

  return { catCounts, areaCounts, triagemCounts, domainCounts, conceptsList };
}

function ordenarMatchPrefixo(lista, prefixoNorm, extrairChaves) {
  if (!prefixoNorm) return lista;
  const comPrioridade = [];
  for (const item of lista) {
    const chaves = extrairChaves(item).map(normalizar).filter(Boolean);
    const exato = chaves.some((k) => k === prefixoNorm);
    const comeca = chaves.some((k) => k.startsWith(prefixoNorm));
    const contem = chaves.some((k) => k.includes(prefixoNorm));
    if (!contem) continue;
    const rank = exato ? 0 : comeca ? 1 : 2;
    comPrioridade.push({ item, rank });
  }
  comPrioridade.sort((a, b) => a.rank - b.rank || (b.item.count || 0) - (a.item.count || 0));
  return comPrioridade.map((x) => x.item);
}

function sugerirParaOperador(opNorm, valRaw, contagens) {
  const prefixo = normalizar(String(valRaw || "").replace(/^"|"$/g, ""));

  if (opNorm === "cat" || opNorm === "categoria") {
    const itens = CATEGORIAS_ORDEM.map((cat) => {
      const cm = catMeta(cat);
      return {
        cat,
        label: cm.label,
        count: contagens.catCounts[cat] || 0,
      };
    }).sort((a, b) => b.count - a.count || a.cat.localeCompare(b.cat));

    return ordenarMatchPrefixo(itens, prefixo, (x) => [x.cat, x.label])
      .slice(0, 6)
      .map((x) => ({
        tipo: "operator",
        label: `${x.label} (cat:${x.cat})`,
        meta: `${x.count} link${x.count === 1 ? "" : "s"}`,
        insertToken: `cat:${x.cat}`,
      }));
  }

  if (opNorm === "area" || opNorm === "a") {
    const chavesAreas = Array.from(
      new Set([...Object.keys(AREAS_META), ...Object.keys(contagens.areaCounts || {})])
    );
    const itens = chavesAreas
      .map((area) => {
        const am = areaMeta(area);
        const slug = area.replace(/^area\//, "");
        return {
          area,
          slug,
          label: am.label,
          full: am.full,
          count: contagens.areaCounts[area] || 0,
        };
      })
      .sort((a, b) => b.count - a.count || a.slug.localeCompare(b.slug));

    return ordenarMatchPrefixo(itens, prefixo, (x) => [x.slug, x.area, x.label, x.full])
      .slice(0, 6)
      .map((x) => ({
        tipo: "operator",
        label: `${x.full} (area:${x.slug})`,
        meta: `${x.count} link${x.count === 1 ? "" : "s"}`,
        insertToken: `area:${x.slug}`,
      }));
  }

  if (opNorm === "triagem" || opNorm === "t" || opNorm === "status") {
    const itens = Object.entries(TRIAGENS_META)
      .map(([key, tm]) => ({
        key,
        label: tm.label,
        count: contagens.triagemCounts[key] || 0,
      }))
      .sort((a, b) => b.count - a.count || a.key.localeCompare(b.key));

    return ordenarMatchPrefixo(itens, prefixo, (x) => [x.key, x.label])
      .slice(0, 6)
      .map((x) => ({
        tipo: "operator",
        label: `${x.label} (triagem:${x.key})`,
        meta: `${x.count} link${x.count === 1 ? "" : "s"}`,
        insertToken: `triagem:${x.key}`,
      }));
  }

  if (opNorm === "dom" || opNorm === "dominio" || opNorm === "site") {
    const itens = Object.entries(contagens.domainCounts || {})
      .map(([dominio, count]) => ({ dominio, count }))
      .sort((a, b) => b.count - a.count || a.dominio.localeCompare(b.dominio));

    return ordenarMatchPrefixo(itens, prefixo, (x) => [x.dominio])
      .slice(0, 6)
      .map((x) => ({
        tipo: "operator",
        label: x.dominio,
        meta: `${x.count} link${x.count === 1 ? "" : "s"}`,
        insertToken: `dom:${x.dominio}`,
      }));
  }

  if (opNorm === "conceito" || opNorm === "c" || opNorm === "tag") {
    const itens = (contagens.conceptsList || []).map((c) => ({
      nome: c.nome,
      key: c.key || normalizar(c.nome),
      count: c.total || 0,
    }));

    return ordenarMatchPrefixo(itens, prefixo, (x) => [x.nome, x.key])
      .slice(0, 6)
      .map((x) => ({
        tipo: "operator",
        label: x.nome,
        meta: `${x.count} link${x.count === 1 ? "" : "s"}`,
        insertToken: formatarTokenValor("conceito", x.nome),
      }));
  }

  if (opNorm === "nota" || opNorm === "rating") {
    const notas = [5, 4, 3, 2, 1].filter(
      (n) => !prefixo || String(n).startsWith(prefixo)
    );
    return notas.slice(0, 6).map((n) => ({
      tipo: "operator",
      label: `Avaliação mínima ${n}★`,
      meta: `nota:${n}`,
      insertToken: `nota:${n}`,
    }));
  }

  return [];
}

/**
 * Gera sugestões determinísticas para o autocomplete da Omnibox (máx. 8 itens).
 * - Detecta operador em digitação (`cat:`, `area:`, `triagem:`, `dom:`, `conceito:`, `nota:`).
 * - Quando vazio/curto, oferece atalhos de operadores + top conceitos do acervo.
 * - Quando há texto livre (>= 2 chars), inclui até 5 links correspondentes para abertura direta.
 */
export function gerarSugestoesOmnibox(rawQuery, allLinks, derivados) {
  const raw = String(rawQuery || "");
  const trimmed = raw.trim();
  const links = Array.isArray(allLinks) ? allLinks : [];
  const contagens = extrairContagensFallback(links, derivados);

  const terminaComEspaco = /\s$/.test(raw);
  const tokens = trimmed ? trimmed.split(/\s+/) : [];
  const ultimoToken = terminaComEspaco ? "" : tokens[tokens.length - 1] || "";

  // 1. Autocomplete de operador específico no último token
  const matchOp = ultimoToken.match(
    /^(cat|categoria|area|a|triagem|t|status|dom|dominio|site|conceito|c|tag|nota|rating):(.*)$/i
  );
  if (matchOp) {
    const opNorm = normalizar(matchOp[1]);
    const valRaw = matchOp[2] || "";
    return sugerirParaOperador(opNorm, valRaw, contagens).slice(0, 8);
  }

  // 2. Query vazia ou muito curta (< 2 chars): atalhos de operadores + top conceitos
  if (trimmed.length < 2) {
    const filtroCurto = normalizar(trimmed);
    const opsFiltrados = filtroCurto
      ? ATALHOS_OPERADORES.filter((o) => o.token.startsWith(filtroCurto))
      : ATALHOS_OPERADORES;
    const opsBase = opsFiltrados.length ? opsFiltrados : ATALHOS_OPERADORES;

    const sugestoes = opsBase.map((o) => ({
      tipo: "operator",
      label: o.label,
      meta: o.meta,
      insertToken: o.token,
    }));

    const vagasConceitos = Math.max(0, 8 - sugestoes.length);
    const topConceitos = (contagens.conceptsList || [])
      .filter((c) => !filtroCurto || normalizar(c.nome).includes(filtroCurto))
      .slice(0, vagasConceitos);

    for (const c of topConceitos) {
      sugestoes.push({
        tipo: "operator",
        label: c.nome,
        meta: `Conceito · ${c.total} link${c.total === 1 ? "" : "s"}`,
        insertToken: formatarTokenValor("conceito", c.nome),
      });
    }

    return sugestoes.slice(0, 8);
  }

  // 3. Texto livre (>= 2 chars): links correspondentes (até 5) + sugestões de operadores/conceitos/domínios
  const termoLivre = normalizar(ultimoToken || trimmed);
  const termosTodos = trimmed
    .split(/\s+/)
    .filter((t) => t && !t.includes(":"))
    .map(normalizar)
    .filter(Boolean);
  const termosBusca = termosTodos.length ? termosTodos : [termoLivre];

  const linksRanqueados = [];
  for (const item of links) {
    if (!item) continue;
    const tituloNorm = item._tituloNorm || normalizar(item.titulo || item.nome);
    const domNorm = item._dominioNorm || normalizar(item.dominio || "");
    const conceitosNorm = item._conceitosNorm || (item.conceitos || []).map(normalizar);
    const blob =
      item._blob ||
      normalizar(
        [item.titulo, item.resumo, item.dominio, item.categoria, ...(item.conceitos || [])].join(" ")
      );

    if (!termosBusca.every((t) => blob.includes(t))) continue;

    let score = 0;
    for (const t of termosBusca) {
      if (tituloNorm.startsWith(t)) score += 6;
      else if (tituloNorm.includes(t)) score += 4;
      if (conceitosNorm.some((c) => c === t || c.includes(t))) score += 3;
      if (domNorm.includes(t)) score += 2;
      else score += 1;
    }

    linksRanqueados.push({ item, score });
  }

  linksRanqueados.sort(
    (a, b) =>
      b.score - a.score ||
      (b.item.nota ?? 0) - (a.item.nota ?? 0) ||
      (b.item.dia || "").localeCompare(a.item.dia || "")
  );

  const sugestoesLinks = linksRanqueados.slice(0, 5).map(({ item }) => ({
    tipo: "link",
    nome: item.nome,
    titulo: item.titulo || item.nome,
    categoria: item.categoria || "outro",
    dia: item.dia || "",
    dominio: item.dominio || "",
  }));

  // Completa até 8 com operadores/conceitos/domínios relevantes ao último token
  const sugestoesOps = [];
  const vistosTokens = new Set();

  const pushOp = (s) => {
    if (vistosTokens.has(s.insertToken)) return;
    vistosTokens.add(s.insertToken);
    sugestoesOps.push(s);
  };

  if (termoLivre) {
    for (const o of ATALHOS_OPERADORES) {
      if (o.token.startsWith(termoLivre)) {
        pushOp({
          tipo: "operator",
          label: o.label,
          meta: o.meta,
          insertToken: o.token,
        });
      }
    }

    for (const c of contagens.conceptsList || []) {
      const k = c.key || normalizar(c.nome);
      if (k.includes(termoLivre)) {
        pushOp({
          tipo: "operator",
          label: c.nome,
          meta: `Conceito · ${c.total} link${c.total === 1 ? "" : "s"}`,
          insertToken: formatarTokenValor("conceito", c.nome),
        });
      }
      if (sugestoesOps.length >= 4) break;
    }

    if (sugestoesOps.length < 4) {
      for (const [dom, count] of Object.entries(contagens.domainCounts || {}).sort(
        (a, b) => b[1] - a[1]
      )) {
        if (normalizar(dom).includes(termoLivre)) {
          pushOp({
            tipo: "operator",
            label: dom,
            meta: `Domínio · ${count} link${count === 1 ? "" : "s"}`,
            insertToken: `dom:${dom}`,
          });
        }
        if (sugestoesOps.length >= 4) break;
      }
    }
  }

  const maxOps = Math.max(0, 8 - sugestoesLinks.length);
  return [...sugestoesOps.slice(0, maxOps), ...sugestoesLinks].slice(0, 8);
}

/**
 * Renderiza o HTML do dropdown de sugestões da Omnibox.
 * 100% escapado contra XSS, zero inline styles, com `data-omni-idx`.
 */
export function renderOmniboxDropdown(sugestoes, activeIdx = -1) {
  if (!Array.isArray(sugestoes) || !sugestoes.length) return "";

  const itensHtml = sugestoes
    .map((s, idx) => {
      const ativo = idx === activeIdx;
      const clsBase = `omni-item is-${s.tipo === "link" ? "link" : "operator"}${ativo ? " is-active" : ""}`;

      if (s.tipo === "link") {
        const cm = catMeta(s.categoria);
        const catSlug = CATEGORIAS_ORDEM.includes(s.categoria) ? s.categoria : "outro";
        const metaPartes = [s.dominio, s.dia].filter(Boolean).join(" · ");
        return `
          <button
            type="button"
            class="${clsBase}"
            role="option"
            aria-selected="${ativo ? "true" : "false"}"
            data-omni-idx="${idx}"
            data-omni-open="${escapeHtml(s.nome)}"
          >
            <span class="omni-item-main">
              <span class="cat-badge cat-${escapeHtml(catSlug)}">${escapeHtml(cm.label)}</span>
              <span class="omni-item-label">${escapeHtml(s.titulo || s.nome)}</span>
            </span>
            <span class="omni-item-meta">${escapeHtml(metaPartes || "Abrir no inspetor")}</span>
          </button>
        `;
      }

      return `
        <button
          type="button"
          class="${clsBase}"
          role="option"
          aria-selected="${ativo ? "true" : "false"}"
          data-omni-idx="${idx}"
          data-omni-insert="${escapeHtml(s.insertToken)}"
        >
          <span class="omni-item-main">
            <span class="omni-op-badge">OP</span>
            <span class="omni-item-label">${escapeHtml(s.label)}</span>
          </span>
          <span class="omni-item-meta">${escapeHtml(s.meta || s.insertToken)}</span>
        </button>
      `;
    })
    .join("");

  return `
    <div class="omni-dropdown-list" role="listbox" aria-label="Sugestões da busca">
      ${itensHtml}
    </div>
    <div class="omni-dropdown-footer" aria-hidden="true">
      <span>↑↓ navegar</span>
      <span>Enter aplicar</span>
      <span>Esc fechar</span>
    </div>
  `;
}

function formatarIdadeSegundos(segundos) {
  if (segundos === null || segundos === undefined) return "sem registro";
  const num = Number(segundos);
  if (!Number.isFinite(num) || num < 0) return "sem registro";
  if (num < 60) return `${Math.round(num)}s atrás`;
  if (num < 3600) return `${Math.round(num / 60)}min atrás`;
  if (num < 86400) {
    const h = (num / 3600).toFixed(1).replace(/\.0$/, "");
    return `${h}h atrás`;
  }
  const d = (num / 86400).toFixed(1).replace(/\.0$/, "");
  return `${d}d atrás`;
}

function classeSaudeHeartbeat(idade, tolerancia) {
  if (idade === null || idade === undefined || !Number.isFinite(Number(idade))) {
    return "is-unknown";
  }
  const tol = Number(tolerancia) > 0 ? Number(tolerancia) : 3600;
  return Number(idade) <= tol ? "is-ok" : "is-warn";
}

function formatarUltimaSync(estado) {
  const ultSync =
    estado?.ultimos?.sync ||
    (Array.isArray(estado?.ultimas_execucoes)
      ? estado.ultimas_execucoes.find((ex) => ex && ex.comando === "sync")
      : null);

  if (!ultSync) {
    return {
      status: "desconhecido",
      resumo: "Nenhuma execução de sync registrada ainda.",
    };
  }

  const status = String(ultSync.status || "ok");
  const quando = ultSync.fim || ultSync.inicio || "";
  const dur =
    ultSync.duracao_s != null && Number.isFinite(Number(ultSync.duracao_s))
      ? ` · ${Number(ultSync.duracao_s).toFixed(1)}s`
      : "";
  const horarioLimpo = quando ? quando.replace("T", " ").replace("+00:00", " UTC") : "horário indisponível";

  return {
    status,
    resumo: `${status.toUpperCase()} · ${horarioLimpo}${dur}`,
  };
}

/**
 * Renderiza o popover de Saúde do Pipeline e Disparo de Comandos.
 * - Modo demo: explica contexto e oferece botão `Conectar ao Vault` (`data-pipeline-action="reconnect"`).
 * - Modo live: heartbeats `sync` e `responder`, alertas do gestor, última execução de `sync`
 *   e botões de execução (`sync`, `sintese`, `temas`) com estado de loading.
 */
export function renderPipelinePopover(state) {
  const st = state || {};

  if (st.sourceMode !== "live") {
    const motivo =
      st.demoReason ||
      "O painel está exibindo o acervo de demonstração local porque o backend `dlb painel` não está conectado ao vault.";
    return `
      <div class="pipeline-popover-body is-demo">
        <div class="pipeline-header">
          <div>
            <span class="pipeline-eyebrow">MODO DEMONSTRAÇÃO</span>
            <h4 class="pipeline-title">Vault desconectado</h4>
          </div>
          <span class="pipeline-badge is-demo">Demo</span>
        </div>
        <p class="pipeline-desc">${escapeHtml(motivo)}</p>
        <div class="pipeline-actions">
          <button type="button" class="action-btn pipeline-btn-primary" data-pipeline-action="reconnect">
            Conectar ao Vault
          </button>
        </div>
      </div>
    `;
  }

  const estado = st.pipelineEstado;
  const carregando = Boolean(st.pipelineLoading);
  const runningCmd = String(st.pipelineRunningCmd || "");
  const vaultRotulo =
    st.vaultNome ||
    (st.vaultPath ? String(st.vaultPath).split(/[\\/]/).filter(Boolean).pop() : "") ||
    "Vault conectado";

  const hbSync = estado?.heartbeats?.sync ?? null;
  const hbResp = estado?.heartbeats?.responder ?? null;
  const tolSync = estado?.tolerancia_s?.sync ?? 3600;
  const tolResp = estado?.tolerancia_s?.responder ?? 3600;

  const clsSync = classeSaudeHeartbeat(hbSync, tolSync);
  const clsResp = classeSaudeHeartbeat(hbResp, tolResp);

  const alertas = Array.isArray(estado?.alertas) ? estado.alertas : [];
  const ultSync = formatarUltimaSync(estado);

  const alertasHtml = alertas.length
    ? `<ul class="pipeline-alerts-list">${alertas
        .map((a) => {
          const nivel = normalizar(a.nivel || "aviso") || "aviso";
          return `
            <li class="pipeline-alert is-${escapeHtml(nivel)}">
              <strong class="pipeline-alert-title">${escapeHtml(a.titulo || "Alerta")}</strong>
              ${a.evidencia ? `<span class="pipeline-alert-ev">${escapeHtml(a.evidencia)}</span>` : ""}
              ${a.acao ? `<span class="pipeline-alert-act">${escapeHtml(a.acao)}</span>` : ""}
            </li>
          `;
        })
        .join("")}</ul>`
    : `<div class="pipeline-healthy">Tudo saudável — nenhum alerta ativo</div>`;

  const comandos = [
    { id: "sync", label: "Sincronizar", busy: "Executando sync…" },
    { id: "sintese", label: "Gerar síntese", busy: "Gerando síntese…" },
    { id: "temas", label: "Atualizar temas", busy: "Atualizando temas…" },
  ];

  const botoesHtml = comandos
    .map((cmd) => {
      const ativo = runningCmd === cmd.id;
      const disabledAttr = runningCmd ? " disabled" : "";
      return `
        <button
          type="button"
          class="action-btn pipeline-cmd-btn${ativo ? " is-loading" : ""}"
          data-run-cmd="${escapeHtml(cmd.id)}"
          aria-busy="${ativo ? "true" : "false"}"${disabledAttr}
        >
          ${escapeHtml(ativo ? cmd.busy : cmd.label)}
        </button>
      `;
    })
    .join("");

  const corpoEstadoHtml =
    carregando && !estado
      ? `<div class="pipeline-loading">Consultando estado do pipeline…</div>`
      : `
        <div class="pipeline-heartbeats">
          <div class="pipeline-hb-item ${clsSync}">
            <span class="pipeline-hb-dot" aria-hidden="true"></span>
            <span class="pipeline-hb-name">sync</span>
            <span class="pipeline-hb-age">${escapeHtml(formatarIdadeSegundos(hbSync))}</span>
          </div>
          <div class="pipeline-hb-item ${clsResp}">
            <span class="pipeline-hb-dot" aria-hidden="true"></span>
            <span class="pipeline-hb-name">responder</span>
            <span class="pipeline-hb-age">${escapeHtml(formatarIdadeSegundos(hbResp))}</span>
          </div>
        </div>

        <div class="pipeline-last-run">
          <span class="pipeline-section-label">Última execução de sync</span>
          <span class="pipeline-last-run-val is-${escapeHtml(normalizar(ultSync.status))}">${escapeHtml(ultSync.resumo)}</span>
        </div>

        <div class="pipeline-alerts-section">
          <span class="pipeline-section-label">Alertas do gestor</span>
          ${alertasHtml}
        </div>
      `;

  return `
    <div class="pipeline-popover-body is-live">
      <div class="pipeline-header">
        <div>
          <span class="pipeline-eyebrow">SAÚDE DO PIPELINE</span>
          <h4 class="pipeline-title">${escapeHtml(vaultRotulo)}</h4>
        </div>
        <button
          type="button"
          class="micro-reset"
          data-pipeline-action="refresh"
          ${carregando ? "disabled" : ""}
        >
          ${carregando ? "Atualizando…" : "Atualizar"}
        </button>
      </div>

      ${corpoEstadoHtml}

      <div class="pipeline-commands">
        <span class="pipeline-section-label">Executar comando</span>
        <div class="pipeline-cmd-grid">
          ${botoesHtml}
        </div>
      </div>
    </div>
  `;
}

/**
 * Renderiza o card "Taxa de Valor por Fonte" (determinístico, zero LLM).
 * Mostra para cada domínio com >= 1 link: nome clicável (`data-set-domain`),
 * total, contagens aplicado/lido/descartado, barra `<progress class="ratio-meter">`
 * e percentual de aproveitamento.
 */
export function renderDomainValueCard(domainValueStats) {
  const lista = Array.isArray(domainValueStats)
    ? domainValueStats.filter((d) => d && d.dominio && Number(d.total) >= 1)
    : [];

  const corpo = lista.length
    ? `<div class="domain-value-list">${lista
        .map((d) => {
          const pct = Math.max(0, Math.min(100, Math.round(Number(d.taxaValor) || 0)));
          const total = Number(d.total) || 0;
          const aplicado = Number(d.aplicado) || 0;
          const lido = Number(d.lido) || 0;
          const descartado = Number(d.descartado) || 0;
          const triados = aplicado + lido + descartado;
          const pctLabel = triados > 0 ? `${pct}%` : "0%";
          return `
            <div class="domain-value-row">
              <div class="domain-value-top">
                <button
                  type="button"
                  class="domain-value-name"
                  data-set-domain="${escapeHtml(d.dominio)}"
                  title="Filtrar acervo por ${escapeHtml(d.dominio)}"
                >
                  ${escapeHtml(d.dominio)}
                </button>
                <span class="domain-value-pct">${escapeHtml(pctLabel)}</span>
              </div>
              <progress
                class="ratio-meter"
                value="${pct}"
                max="100"
                aria-label="Taxa de valor de ${escapeHtml(d.dominio)}: ${pct}%"
              ></progress>
              <div class="domain-value-meta">
                <span>${total} link${total === 1 ? "" : "s"}</span>
                <span>${aplicado} aplicado · ${lido} lido · ${descartado} descartado</span>
              </div>
            </div>
          `;
        })
        .join("")}</div>`
    : `<div class="filters-empty">Ainda não há domínios suficientes para calcular a taxa de valor.</div>`;

  return `
    <section class="domain-value-card" aria-label="Taxa de Valor por Fonte">
      <div class="domain-value-header">
        <div>
          <span class="temporal-eyebrow">CURADORIA DETERMINÍSTICA</span>
          <h3 class="temporal-title">Taxa de Valor por Fonte</h3>
        </div>
        <span class="kpi-sub">Aplicado 100% · Lido 50% · Descartado 0%</span>
      </div>
      ${corpo}
    </section>
  `;
}
