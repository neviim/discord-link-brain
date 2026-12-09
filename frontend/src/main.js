/**
 * Orquestrador principal do LinkBrain Observatory.
 * Conecta o store reativo, os filtros de facetas, o radar temporal clicável,
 * o grafo de conceitos, o inspetor com triagem ao vivo, o chat IA e SSE.
 */

import { DEMO_LINKS, DEMO_SINTESES } from "./data/demoData.js";
import { areaMeta, catMeta, CATEGORIAS_ORDEM, TRIAGENS_META } from "./data/taxonomy.js";
import {
  avaliarNotaLive,
  carregarEstadoLive,
  carregarRessurgirLive,
  carregarTudoLive,
  conectarPulsoAoVivo,
  executarComandoLive,
  perguntarChatLive,
  reclassificarNotaLive,
  salvarNotasLive,
  triarLoteLive,
  triarNotaLive,
} from "./state/api.js";
import { escapeHtml, normalizar, sortearRedescobrirLocal } from "./state/searchEngine.js";
import { criarStore } from "./state/store.js";
import { escreverEstadoNaUrl, lerEstadoDaUrl } from "./state/urlPresets.js";
import { montarConstelacaoGravitacional, renderRadarTemporal } from "./components/charts.js";
import { exportarRecorte } from "./components/exporters.js";
import { renderInspector } from "./components/inspector.js";
import {
  gerarSugestoesOmnibox,
  renderOmniboxDropdown,
  renderPipelinePopover,
} from "./components/omniboxAndStatus.js";
import { renderRediscoverView, renderTriageView } from "./components/triageAndRediscover.js";
import {
  renderAssistantView,
  renderCategoriesView,
  renderConceptsView,
  renderExplorerView,
  renderTimelineView,
} from "./components/views.js";

const store = criarStore();
let pararSse = null;
let drawerRenderedNome = null;
let constelacaoCtrl = null;
let omniOpen = false;
let omniIdx = -1;
let omniSugestoes = [];
let pipelineOpen = false;
let lastBatchAnchor = null;

// Referências de DOM
const el = {
  omniboxWrap: document.querySelector(".omnibox-wrap"),
  omnibox: document.getElementById("omnibox-input"),
  omniboxClear: document.getElementById("omnibox-clear"),
  omniboxDropdown: document.getElementById("omnibox-dropdown"),
  sourcePill: document.getElementById("btn-source-pill"),
  sourceLabel: document.getElementById("source-label"),
  buildBadge: document.getElementById("build-version-badge"),
  sidebarBuildMeta: document.getElementById("sidebar-build-meta"),
  pipelinePopover: document.getElementById("pipeline-popover"),
  batchBar: document.getElementById("batch-bar"),
  batchCount: document.getElementById("batch-count"),
  btnBatchSelectVisible: document.getElementById("btn-batch-select-visible"),
  btnBatchClear: document.getElementById("btn-batch-clear"),
  modeBanner: document.getElementById("mode-banner"),
  modeBannerReason: document.getElementById("mode-banner-reason"),
  btnRetryLive: document.getElementById("btn-retry-live"),
  btnToggleDemo: document.getElementById("btn-toggle-demo"),
  btnTheme: document.getElementById("btn-theme"),
  sunIcon: document.getElementById("theme-icon-sun"),
  moonIcon: document.getElementById("theme-icon-moon"),
  btnSidebarToggle: document.getElementById("btn-sidebar-toggle"),
  sidebar: document.getElementById("sidebar"),
  modeNav: document.getElementById("mode-nav"),
  smartViews: document.getElementById("smart-views"),
  facetCategories: document.getElementById("facet-categories"),
  facetTriagem: document.getElementById("facet-triagem"),
  facetAreas: document.getElementById("facet-areas"),
  facetDomains: document.getElementById("facet-domains"),
  resetCategories: document.getElementById("reset-categories"),
  resetTriagem: document.getElementById("reset-triagem"),
  resetAreas: document.getElementById("reset-areas"),
  resetDomain: document.getElementById("reset-domain"),
  resetDates: document.getElementById("reset-dates"),
  kpiFiltered: document.getElementById("kpi-filtered"),
  kpiTotalOf: document.getElementById("kpi-total-of"),
  kpiRatioBar: document.getElementById("kpi-ratio-bar"),
  kpiInbox: document.getElementById("kpi-inbox"),
  kpiTriados: document.getElementById("kpi-triados"),
  kpiAplicado: document.getElementById("kpi-aplicado"),
  kpiLidos: document.getElementById("kpi-lidos"),
  kpiDomains: document.getElementById("kpi-domains"),
  kpiConcepts: document.getElementById("kpi-concepts"),
  temporalSummary: document.getElementById("temporal-summary"),
  temporalBody: document.getElementById("temporal-body"),
  temporalChart: document.getElementById("temporal-chart"),
  timePresetGroup: document.getElementById("time-preset-group"),
  btnToggleTelemetry: document.getElementById("btn-toggle-telemetry"),
  dateFrom: document.getElementById("date-from"),
  dateTo: document.getElementById("date-to"),
  activeFilters: document.getElementById("active-filters"),
  layoutSwitch: document.getElementById("layout-switch"),
  sortSelect: document.getElementById("sort-select"),
  btnToolbarSaveSearch: document.getElementById("btn-toolbar-save-search"),
  btnClearAll: document.getElementById("btn-clear-all"),
  btnOpenSaveSearch: document.getElementById("btn-open-save-search"),
  saveSearchForm: document.getElementById("save-search-form"),
  saveSearchName: document.getElementById("save-search-name"),
  btnCancelSaveSearch: document.getElementById("btn-cancel-save-search"),
  savedSearchesList: document.getElementById("saved-searches-list"),
  viewRoot: document.getElementById("view-root"),
  drawerBackdrop: document.getElementById("drawer-backdrop"),
  inspectorDrawer: document.getElementById("inspector-drawer"),
  inspectorContent: document.getElementById("inspector-content"),
  btnExportMenu: document.getElementById("btn-export-menu"),
  exportMenu: document.getElementById("export-menu"),
  btnSyntaxHelp: document.getElementById("btn-syntax-help"),
  helpModal: document.getElementById("help-modal"),
  btnCloseHelp: document.getElementById("btn-close-help"),
  toastStack: document.getElementById("toast-stack"),
  navCountAll: document.getElementById("nav-count-all"),
  navCountCats: document.getElementById("nav-count-cats"),
  navCountDays: document.getElementById("nav-count-days"),
  navCountConcepts: document.getElementById("nav-count-concepts"),
  navCountTriage: document.getElementById("nav-count-triage"),
  navCountRediscover: document.getElementById("nav-count-rediscover"),
  smartInbox: document.getElementById("smart-count-inbox"),
  smartAplicado: document.getElementById("smart-count-aplicado"),
  smartRecent7: document.getElementById("smart-count-recent7"),
  smartToprated: document.getElementById("smart-count-toprated"),
  smartCandidates: document.getElementById("smart-count-candidates"),
};

// --------------------------------------------------------------- Toast & Tema

function toast(msg, tipo = "info") {
  const div = document.createElement("div");
  div.className = `toast ${tipo}`;
  div.textContent = msg;
  el.toastStack.appendChild(div);
  setTimeout(() => div.remove(), 3400);
}

function aplicarTema(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("dlb_theme", theme);
  el.sunIcon.classList.toggle("hidden", theme === "light");
  el.moonIcon.classList.toggle("hidden", theme !== "light");
}

// --------------------------------------------------------------- Carregamento

async function carregarDados({ silencioso = false } = {}) {
  try {
    const { acervo, meta, temas, sinteses } = await carregarTudoLive();
    const links = Array.isArray(acervo?.links) ? acervo.links : [];

    if (links.length === 0) {
      store.setLinks(DEMO_LINKS, {
        sourceMode: "demo",
        liveAvailable: true,
        csrf: meta?.csrf || "",
        vaultPath: meta?.vault || "",
        vaultNome: meta?.vault_nome || "",
        build: meta?.build || null,
        temasApi: temas,
        sinteses: DEMO_SINTESES,
        demoReason:
          "Painel conectado, mas 50_LINKS/ ainda está vazio. Exibindo acervo de demonstração para explorar os recursos.",
      });
    } else {
      store.setLinks(links, {
        sourceMode: "live",
        liveAvailable: true,
        csrf: meta?.csrf || "",
        vaultPath: meta?.vault || "",
        vaultNome: meta?.vault_nome || "",
        build: meta?.build || null,
        temasApi: temas,
        sinteses: sinteses || { mensais: [], semanais: [] },
        demoReason: "",
      });
      if (!pararSse) {
        pararSse = conectarPulsoAoVivo(() => {
          carregarDados({ silencioso: true });
          toast("Acervo atualizado automaticamente a partir do vault.", "success");
        });
      }
      if (!silencioso) {
        toast(`Conectado ao vault · ${links.length} registro(s) carregado(s).`, "success");
      }
    }
  } catch (err) {
    const motivo =
      err.status === 401
        ? "Painel protegido por token — faça login na página inicial (/) para carregar o vault real."
        : "Backend `dlb painel` offline neste momento. Suba com `python3 -m dlb painel` ou explore o Modo Demonstração.";
    store.setLinks(DEMO_LINKS, {
      sourceMode: "demo",
      liveAvailable: false,
      sinteses: DEMO_SINTESES,
      demoReason: motivo,
    });
  }

  if (store.state.view === "rediscover") {
    carregarRedescobrir();
  }
}

// --------------------------------------------------------------- Renderização

function renderSidebarFacets(state, derivados) {
  const { total, catCounts, triagemCounts, areaCounts, topDomains, smartCounts } = derivados;

  // Contadores de navegação
  el.navCountAll.textContent = String(total);
  el.navCountCats.textContent = String(derivados.activeCategoriesCount);
  el.navCountDays.textContent = `${derivados.daysCount}d`;
  el.navCountConcepts.textContent = String(derivados.conceptsList.length);
  el.navCountTriage.textContent = String(smartCounts.inbox);
  el.navCountRediscover.textContent = state.rediscover.carregado
    ? String(state.rediscover.elegiveis)
    : "30d+";

  el.smartInbox.textContent = String(smartCounts.inbox);
  el.smartAplicado.textContent = String(smartCounts.aplicado);
  el.smartRecent7.textContent = String(smartCounts.recent7);
  el.smartToprated.textContent = String(smartCounts.toprated);
  el.smartCandidates.textContent = String(smartCounts.candidates);

  // Buscas Favoritas
  el.savedSearchesList.innerHTML = state.savedSearches.length
    ? state.savedSearches
        .map(
          (preset) => `
            <div class="saved-search-row">
              <button type="button" class="saved-search-apply" data-apply-saved-search="${escapeHtml(preset.id)}" title="Aplicar busca: ${escapeHtml(preset.nome)}">
                ${escapeHtml(preset.nome)}
              </button>
              <button type="button" class="saved-search-remove" data-remove-saved-search="${escapeHtml(preset.id)}" aria-label="Remover busca favorita ${escapeHtml(preset.nome)}" title="Remover busca">×</button>
            </div>
          `
        )
        .join("")
    : `<span class="filters-empty">Nenhuma busca salva ainda.</span>`;

  // Botões de modo ativos
  el.modeNav.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === state.view);
  });

  el.smartViews.querySelectorAll(".smart-chip").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.smart === state.activeSmart);
  });

  // Categorias (10 oficiais)
  el.resetCategories.classList.toggle("hidden", state.categories.length === 0);
  const maxCat = Math.max(...Object.values(catCounts), 1);
  el.facetCategories.innerHTML = CATEGORIAS_ORDEM.map((cat) => {
    const cm = catMeta(cat);
    const count = catCounts[cat] || 0;
    const active = state.categories.includes(cat);
    return `
      <button type="button" class="cat-row cat-${cat} ${active ? "active" : ""}" data-toggle-cat="${cat}">
        <span class="cat-row-icon">${cm.icon}</span>
        <span class="cat-row-name">${escapeHtml(cm.label)}</span>
        <span class="cat-row-count">${count}</span>
        <progress class="cat-meter" value="${count}" max="${maxCat}" aria-hidden="true"></progress>
      </button>
    `;
  }).join("");

  // Triagem
  el.resetTriagem.classList.toggle("hidden", state.triagens.length === 0);
  el.facetTriagem.innerHTML = Object.entries(TRIAGENS_META)
    .map(([key, meta]) => {
      const active = state.triagens.includes(key);
      return `
        <button type="button" class="facet-pill tri-${key} ${active ? "active" : ""}" data-toggle-triagem="${key}">
          <span class="dot"></span>
          <span>${escapeHtml(meta.label)}</span>
          <span class="num">${triagemCounts[key] || 0}</span>
        </button>
      `;
    })
    .join("");

  // Áreas
  const todasAreas = Array.from(new Set(["area/ia", "area/buzz", "area/pkm", "area/gestao", ...Object.keys(areaCounts)]));
  el.resetAreas.classList.toggle("hidden", state.areas.length === 0);
  el.facetAreas.innerHTML = todasAreas
    .map((area) => {
      const am = areaMeta(area);
      const slug = area.replace("area/", "");
      const active = state.areas.includes(area);
      return `
        <button type="button" class="facet-pill area-${escapeHtml(slug)} ${active ? "active" : ""}" data-toggle-area="${escapeHtml(area)}">
          <span class="dot"></span>
          <span>${escapeHtml(am.label)}</span>
          <span class="num">${areaCounts[area] || 0}</span>
        </button>
      `;
    })
    .join("");

  // Top Domínios
  el.resetDomain.classList.toggle("hidden", !state.domain);
  el.facetDomains.innerHTML = topDomains.length
    ? topDomains
        .map(([dom, count]) => {
          const active = normalizar(state.domain) === normalizar(dom);
          return `
            <button type="button" class="domain-btn ${active ? "active" : ""}" data-set-domain="${escapeHtml(dom)}">
              <span>${escapeHtml(dom)}</span>
              <span class="cat-row-count">${count}</span>
            </button>
          `;
        })
        .join("")
    : `<span class="filters-empty">Sem domínios</span>`;
}

function renderTelemetry(state, derivados) {
  const { total, filtered, triagemCounts, domainCounts, conceptsList } = derivados;

  el.kpiFiltered.textContent = String(filtered.length);
  el.kpiTotalOf.textContent = `de ${total} link${total === 1 ? "" : "s"}`;
  el.kpiRatioBar.max = Math.max(total, 1);
  el.kpiRatioBar.value = filtered.length;

  const triados = total - triagemCounts.inbox;
  const pctTriados = total ? Math.round((triados / total) * 100) : 0;
  el.kpiInbox.textContent = String(triagemCounts.inbox);
  el.kpiTriados.textContent = `${pctTriados}% triado`;
  el.kpiAplicado.textContent = String(triagemCounts.aplicado);
  el.kpiLidos.textContent = `${triagemCounts.lido} lido(s)`;
  el.kpiDomains.textContent = String(Object.keys(domainCounts).length);
  el.kpiConcepts.textContent = `${conceptsList.length} conceitos`;

  const datas = state.allLinks.map((l) => l.dia).filter(Boolean).sort();
  if (datas.length) {
    el.temporalSummary.textContent = `${datas[0]} → ${datas[datas.length - 1]} · ${derivados.daysCount} dia(s) com captura`;
  } else {
    el.temporalSummary.textContent = "Atividade cadastrada ao longo do tempo";
  }

  el.temporalBody.classList.toggle("collapsed", state.telemetryCollapsed);
  el.btnToggleTelemetry.setAttribute("aria-expanded", String(!state.telemetryCollapsed));
  el.btnToggleTelemetry.textContent = state.telemetryCollapsed ? "▸" : "▾";

  if (!state.telemetryCollapsed) {
    el.temporalChart.innerHTML = renderRadarTemporal(state.allLinks, state);
  }

  el.timePresetGroup.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.range === state.timeRange && !state.dateFrom && !state.dateTo);
  });

  if (el.dateFrom.value !== state.dateFrom) el.dateFrom.value = state.dateFrom;
  if (el.dateTo.value !== state.dateTo) el.dateTo.value = state.dateTo;
  el.resetDates.classList.toggle("hidden", !state.dateFrom && !state.dateTo);
}

function renderActiveChips(state) {
  const chips = [];
  if (state.query.trim()) {
    chips.push({ label: `busca: "${state.query.trim()}"`, type: "query" });
  }
  for (const c of state.categories) {
    chips.push({ label: `cat: ${catMeta(c).label}`, type: "cat", value: c });
  }
  for (const t of state.triagens) {
    chips.push({ label: `triagem: ${TRIAGENS_META[t]?.label || t}`, type: "triagem", value: t });
  }
  for (const a of state.areas) {
    chips.push({ label: `área: ${areaMeta(a).label}`, type: "area", value: a });
  }
  if (state.domain) {
    chips.push({ label: `domínio: ${state.domain}`, type: "domain" });
  }
  for (const c of state.concepts) {
    chips.push({ label: `conceito: ${c}`, type: "concept", value: c });
  }
  if (state.timeRange !== "all" && !state.dateFrom && !state.dateTo) {
    chips.push({ label: `janela: últimos ${state.timeRange}d`, type: "timeRange" });
  }
  if (state.dateFrom || state.dateTo) {
    chips.push({ label: `datas: ${state.dateFrom || "…"} → ${state.dateTo || "…"}`, type: "dates" });
  }
  if (state.minRating > 0) {
    chips.push({ label: `nota ≥ ${state.minRating}★`, type: "minRating" });
  }
  if (state.onlyCandidates) {
    chips.push({ label: "com conceito candidato", type: "onlyCandidates" });
  }

  el.btnClearAll.classList.toggle("hidden", chips.length === 0);
  el.btnToolbarSaveSearch.classList.toggle("hidden", !store.temFiltrosAtivos());

  if (!chips.length) {
    el.activeFilters.innerHTML = `<span class="filters-empty">Mostrando todo o acervo cadastrado · clique em qualquer categoria, data ou conceito para refinar</span>`;
    return;
  }

  el.activeFilters.innerHTML = chips
    .map(
      (ch) => `
        <span class="filter-chip">
          <span>${escapeHtml(ch.label)}</span>
          <button type="button" data-remove-chip="${escapeHtml(ch.type)}" data-chip-value="${escapeHtml(ch.value || "")}" aria-label="Remover filtro">×</button>
        </span>
      `
    )
    .join("");
}

function renderStatusHeader(state) {
  const live = state.sourceMode === "live";
  el.sourcePill.classList.toggle("live", live);
  el.sourcePill.classList.toggle("demo", !live);
  el.sourceLabel.textContent = live ? "Vault ao Vivo" : "Modo Demo";

  el.modeBanner.classList.toggle("hidden", live);
  if (!live) {
    el.modeBannerReason.textContent = state.demoReason || "Exibindo acervo de exemplo.";
    el.btnToggleDemo.classList.toggle("hidden", !state.liveAvailable);
  }

  const buildRotulo = state.buildInfo?.rotulo || (live ? "v2.0.0" : "v2.0.0 · local");
  const buildTip = state.buildInfo?.build_em
    ? `Versão ${buildRotulo} · build em ${state.buildInfo.build_em}`
    : `Versão ${buildRotulo}`;
  if (el.buildBadge) {
    el.buildBadge.textContent = buildRotulo;
    el.buildBadge.title = buildTip;
  }
  if (el.sidebarBuildMeta) {
    el.sidebarBuildMeta.textContent = buildRotulo;
    el.sidebarBuildMeta.title = buildTip;
  }
}

function renderPipeline(state) {
  if (!el.pipelinePopover) return;
  el.pipelinePopover.classList.toggle("hidden", !pipelineOpen);
  el.sourcePill.setAttribute("aria-expanded", String(pipelineOpen));
  if (pipelineOpen) {
    el.pipelinePopover.innerHTML = renderPipelinePopover(state);
  }
}

function renderBatchBar(state) {
  if (!el.batchBar || !el.batchCount) return;
  const count = state.selectedBatch.length;
  el.batchBar.classList.toggle("hidden", count === 0);
  el.batchCount.textContent = `${count} selecionado${count === 1 ? "" : "s"}`;
}

function renderOmniboxMenu() {
  if (!el.omniboxDropdown) return;
  if (!omniOpen || !omniSugestoes.length) {
    el.omniboxDropdown.classList.add("hidden");
    el.omniboxDropdown.innerHTML = "";
    return;
  }
  el.omniboxDropdown.innerHTML = renderOmniboxDropdown(omniSugestoes, omniIdx);
  el.omniboxDropdown.classList.remove("hidden");
}

function fecharOmniboxDropdown() {
  omniOpen = false;
  omniIdx = -1;
  renderOmniboxMenu();
}

function atualizarOmniboxDropdown({ abrir = true } = {}) {
  if (!el.omnibox || !el.omniboxDropdown) return;
  omniSugestoes = gerarSugestoesOmnibox(
    el.omnibox.value,
    store.state.allLinks,
    store.getDerivados()
  );
  if (!abrir || !omniSugestoes.length) {
    fecharOmniboxDropdown();
    return;
  }
  if (omniIdx >= omniSugestoes.length) omniIdx = -1;
  omniOpen = true;
  renderOmniboxMenu();
}

function aplicarSugestaoOmnibox(sug) {
  if (!sug) return;
  if (sug.tipo === "link") {
    fecharOmniboxDropdown();
    abrirNota(sug.nome);
    return;
  }
  const raw = el.omnibox.value || "";
  const token = String(sug.insertToken || "");
  if (!token) return;
  const terminaEspaco = raw.length === 0 || /\s$/.test(raw);
  const precisaEspaco = !token.endsWith(":");
  const novaQuery = terminaEspaco
    ? `${raw}${token}${precisaEspaco ? " " : ""}`
    : `${raw.replace(/\S+$/, token)}${precisaEspaco ? " " : ""}`;

  el.omnibox.value = novaQuery;
  store.setState({ query: novaQuery, activeSmart: "" });
  el.omnibox.focus();
  try {
    el.omnibox.setSelectionRange(novaQuery.length, novaQuery.length);
  } catch {
    // ignora se o input não suportar seleção
  }
  omniIdx = -1;
  if (!precisaEspaco) {
    atualizarOmniboxDropdown({ abrir: true });
  } else {
    fecharOmniboxDropdown();
  }
}

function renderMainStage(state, derivados) {
  // Sincroniza layout switch & sort
  el.layoutSwitch.classList.toggle("hidden", state.view !== "explorer");
  el.layoutSwitch.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.layout === state.layout);
  });
  if (el.sortSelect.value !== state.sort) el.sortSelect.value = state.sort;

  // Preserva foco e posição do cursor ao digitar no filtro da constelação
  const ativoAntes = document.activeElement;
  const eraFiltroConstelacao = Boolean(
    ativoAntes && ativoAntes.id === "constellation-filter-input"
  );
  const selStartConst = eraFiltroConstelacao ? ativoAntes.selectionStart : null;
  const selEndConst = eraFiltroConstelacao ? ativoAntes.selectionEnd : null;

  // Encerra simulação gravitacional anterior antes de trocar o DOM do palco
  if (constelacaoCtrl) {
    constelacaoCtrl.destruir();
    constelacaoCtrl = null;
  }

  // Renderiza a visão ativa
  if (state.view === "explorer") {
    el.viewRoot.innerHTML = renderExplorerView(derivados.filtered, state);
  } else if (state.view === "categories") {
    el.viewRoot.innerHTML = renderCategoriesView(derivados.filtered, state, derivados);
  } else if (state.view === "timeline") {
    el.viewRoot.innerHTML = renderTimelineView(derivados.filtered, state);
  } else if (state.view === "concepts") {
    el.viewRoot.innerHTML = renderConceptsView(derivados, state);
    const svgEl = document.getElementById("constellation-svg");
    if (svgEl) {
      constelacaoCtrl = montarConstelacaoGravitacional(
        svgEl,
        derivados.constellationConcepts || derivados.conceptsList,
        derivados.constellationLinks || state.allLinks,
        state.concepts,
        {
          onSelectConcept: (nome) => store.toggleInArray("concepts", nome),
          minAffinity: state.constellationMinAffinity,
          filterText: state.constellationFilter,
          limit: state.constellationLimit,
        }
      );
    }
    if (eraFiltroConstelacao) {
      const novoInput = document.getElementById("constellation-filter-input");
      if (novoInput) {
        novoInput.focus();
        if (selStartConst !== null && selEndConst !== null) {
          try {
            novoInput.setSelectionRange(selStartConst, selEndConst);
          } catch {
            // ignora se o tipo de input não suportar seleção
          }
        }
      }
    }
  } else if (state.view === "assistant") {
    el.viewRoot.innerHTML = renderAssistantView(state);
  } else if (state.view === "triage") {
    el.viewRoot.innerHTML = renderTriageView(state, derivados);
  } else if (state.view === "rediscover") {
    el.viewRoot.innerHTML = renderRediscoverView(state, derivados);
  }
}

function renderDrawer(state, derivados) {
  const link = state.selectedNome
    ? state.allLinks.find((l) => l.nome === state.selectedNome) || null
    : null;
  const aberto = Boolean(link);
  el.inspectorDrawer.classList.toggle("open", aberto);
  el.inspectorDrawer.setAttribute("aria-hidden", String(!aberto));
  el.drawerBackdrop.classList.toggle("hidden", !aberto);

  if (!aberto) {
    drawerRenderedNome = null;
    return;
  }

  // Preserva o foco e rascunho enquanto o usuário digita em ## Minhas notas
  const ativo = document.activeElement;
  if (
    drawerRenderedNome === link.nome &&
    ativo &&
    ativo.id === "inspector-notes-input"
  ) {
    return;
  }

  const idx = derivados.filtered.findIndex((l) => l.nome === link.nome);
  el.inspectorContent.innerHTML = renderInspector(link, state, {
    idx,
    total: derivados.filtered.length,
  });
  drawerRenderedNome = link.nome;
}

function renderApp() {
  const state = store.state;
  const derivados = store.getDerivados();

  if (el.omnibox.value !== state.query) el.omnibox.value = state.query;
  el.omniboxClear.classList.toggle("hidden", !state.query);

  escreverEstadoNaUrl(state);

  renderStatusHeader(state);
  renderPipeline(state);
  renderSidebarFacets(state, derivados);
  renderTelemetry(state, derivados);
  renderActiveChips(state);
  renderMainStage(state, derivados);
  renderDrawer(state, derivados);
  renderBatchBar(state);
}

// --------------------------------------------------------------- Ações

async function executarTriagem(nota, para) {
  const atual = store.state.allLinks.find((l) => l.nome === nota);
  if (!atual) return false;
  if (atual.triagem === para) return true;

  if (store.state.sourceMode === "live") {
    try {
      const res = await triarNotaLive({ nota, para, csrf: store.state.csrf });
      store.atualizarTriagemLocal(nota, para);
      toast(`Triagem salva no vault: ${res.de} → ${res.para}`, "success");
      return true;
    } catch (err) {
      toast(`Não foi possível salvar a triagem: ${err.message}`, "error");
      return false;
    }
  } else {
    store.atualizarTriagemLocal(nota, para);
    toast(`Triagem atualizada (modo demo): ${atual.triagem} → ${para}`, "success");
    return true;
  }
}

async function executarAvaliacao(nota, valorBruto) {
  const atual = store.state.allLinks.find((l) => l.nome === nota);
  if (!atual) return;

  const valor =
    valorBruto === "" || valorBruto === null || valorBruto === undefined
      ? null
      : Math.max(1, Math.min(5, Math.round(Number(valorBruto))));

  if ((atual.nota ?? null) === valor) return;

  if (store.state.sourceMode === "live") {
    try {
      await avaliarNotaLive({ nota, valor, csrf: store.state.csrf });
      store.atualizarNotaLocal(nota, valor);
      toast(
        valor != null ? `Avaliação salva no vault: ${valor}/5 ★` : "Avaliação removida do vault.",
        "success"
      );
    } catch (err) {
      toast(`Não foi possível salvar a avaliação: ${err.message}`, "error");
    }
  } else {
    store.atualizarNotaLocal(nota, valor);
    toast(
      valor != null ? `Avaliação atualizada (modo demo): ${valor}/5 ★` : "Avaliação removida (modo demo).",
      "success"
    );
  }
}

async function executarSalvarNotas(nota, texto) {
  const atual = store.state.allLinks.find((l) => l.nome === nota);
  if (!atual) return;

  const statusEl = document.getElementById("inspector-notes-status");
  if (statusEl) {
    statusEl.textContent = "Salvando…";
    statusEl.classList.remove("notes-status-dirty");
  }

  if (store.state.sourceMode === "live") {
    try {
      await salvarNotasLive({ nota, texto, csrf: store.state.csrf });
      store.atualizarMinhasNotasLocal(nota, texto);
      if (statusEl && document.body.contains(statusEl)) {
        statusEl.textContent = "Salvo no vault ✓ · Ctrl+Enter para salvar";
        statusEl.classList.remove("notes-status-dirty");
      }
      toast("Minhas notas salvas em 50_LINKS/.", "success");
    } catch (err) {
      if (statusEl && document.body.contains(statusEl)) {
        statusEl.textContent = "Erro ao salvar · tente novamente";
        statusEl.classList.add("notes-status-dirty");
      }
      toast(`Não foi possível salvar as notas: ${err.message}`, "error");
    }
  } else {
    store.atualizarMinhasNotasLocal(nota, texto);
    if (statusEl && document.body.contains(statusEl)) {
      statusEl.textContent = "Salvo (modo demo) ✓ · Ctrl+Enter para salvar";
      statusEl.classList.remove("notes-status-dirty");
    }
    toast("Minhas notas atualizadas (modo demo).", "success");
  }
}

async function executarReclassificacao(nota, campo, valor) {
  const atual = store.state.allLinks.find((l) => l.nome === nota);
  if (!atual || !valor) return;
  if (campo !== "categoria" && campo !== "area") return;
  if (atual[campo] === valor) return;

  const payload =
    campo === "categoria" ? { categoria: valor } : { area: valor };

  if (store.state.sourceMode === "live") {
    try {
      await reclassificarNotaLive({ nota, ...payload, csrf: store.state.csrf });
      store.atualizarClassificacaoLocal(nota, payload);
      toast(
        campo === "categoria"
          ? `Categoria atualizada no vault: ${catMeta(valor).label}`
          : `Área atualizada no vault: ${areaMeta(valor).full}`,
        "success"
      );
    } catch (err) {
      toast(`Não foi possível reclassificar: ${err.message}`, "error");
      renderApp();
    }
  } else {
    store.atualizarClassificacaoLocal(nota, payload);
    toast(
      campo === "categoria"
        ? `Categoria atualizada (modo demo): ${catMeta(valor).label}`
        : `Área atualizada (modo demo): ${areaMeta(valor).full}`,
      "success"
    );
  }
}

async function executarTriagemLote(para) {
  const nomes = [...store.state.selectedBatch];
  if (!nomes.length) return;

  if (store.state.sourceMode === "live") {
    try {
      const res = await triarLoteLive({
        notas: nomes,
        para,
        csrf: store.state.csrf,
      });
      const atualizadas = Array.isArray(res?.atualizadas) ? res.atualizadas : nomes;
      const ignoradas = Array.isArray(res?.ignoradas) ? res.ignoradas : [];
      store.atualizarTriagemLoteLocal(atualizadas, para);
      lastBatchAnchor = null;
      const extra = ignoradas.length ? ` (${ignoradas.length} ignorada(s))` : "";
      toast(
        `Lote salvo no vault: ${atualizadas.length} item(ns) → ${para}${extra}`,
        "success"
      );
    } catch (err) {
      toast(`Não foi possível atualizar o lote: ${err.message}`, "error");
    }
  } else {
    store.atualizarTriagemLoteLocal(nomes, para);
    lastBatchAnchor = null;
    toast(
      `Lote atualizado (modo demo): ${nomes.length} item(ns) → ${para}`,
      "success"
    );
  }
}

async function carregarEstadoPipeline() {
  if (store.state.sourceMode !== "live") return;
  store.setState({ pipelineLoading: true });
  try {
    const estado = await carregarEstadoLive();
    store.setState({ pipelineEstado: estado, pipelineLoading: false });
  } catch (err) {
    store.setState({ pipelineLoading: false });
    toast(`Não foi possível consultar a saúde do pipeline: ${err.message}`, "error");
  }
}

async function executarComandoPipeline(comando) {
  if (store.state.sourceMode !== "live" || store.state.pipelineRunningCmd) return;
  store.setState({ pipelineRunningCmd: comando });
  try {
    const res = await executarComandoLive({ comando, csrf: store.state.csrf });
    if (res?.recusado) {
      toast(
        res.saida || `Comando "${comando}" recusado: outra execução em andamento.`,
        "error"
      );
    } else if (res?.ok) {
      toast(`Comando "${comando}" concluído com sucesso.`, "success");
      if (comando === "sync" || comando === "sintese" || comando === "temas") {
        await carregarDados({ silencioso: true });
      }
      await carregarEstadoPipeline();
    } else {
      const detalhe = String(res?.saida || "").trim().slice(0, 140);
      toast(
        `Falha ao executar "${comando}": ${detalhe || `código ${res?.codigo ?? "?"}`}`,
        "error"
      );
    }
  } catch (err) {
    toast(`Erro ao executar "${comando}": ${err.message}`, "error");
  } finally {
    store.setState({ pipelineRunningCmd: "" });
  }
}

async function executarDecisaoTriagem(destino) {
  const triage = store.state.triage;
  if (!triage.queue.length || triage.index >= triage.queue.length) return;

  const nome = triage.queue[triage.index];
  const atual = store.state.allLinks.find((l) => l.nome === nome);

  // Regra crítica: manter em inbox quando já está em inbox não dispara POST redundante
  if (destino === "inbox" && atual?.triagem === "inbox") {
    store.avancarRitualTriagem("inbox");
    return;
  }

  const ok = await executarTriagem(nome, destino);
  if (ok) {
    store.avancarRitualTriagem(destino);
  }
}

async function carregarRedescobrir({ reroll = false, dias, n } = {}) {
  const rd = store.state.rediscover;
  const proxDias = dias !== undefined ? Number(dias) : rd.dias;
  const proxN = n !== undefined ? Number(n) : rd.n;
  const proxSeed = reroll
    ? `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
    : rd.seed;

  if (store.state.sourceMode === "live") {
    store.setState({
      rediscover: {
        ...rd,
        loading: true,
        dias: proxDias,
        n: proxN,
        seed: proxSeed,
      },
    });
    try {
      const res = await carregarRessurgirLive({
        dias: proxDias,
        n: proxN,
        seed: proxSeed,
      });
      const itens = Array.isArray(res?.itens) ? res.itens : [];
      store.setState({
        rediscover: {
          loading: false,
          itens,
          elegiveis: Number(res?.elegiveis) || 0,
          dias: Number(res?.dias) || proxDias,
          n: proxN,
          seed: String(res?.seed ?? proxSeed),
          hoje: String(res?.hoje || ""),
          carregado: true,
        },
      });
    } catch (err) {
      store.setState({
        rediscover: {
          ...store.state.rediscover,
          loading: false,
          carregado: true,
        },
      });
      toast(`Não foi possível sortear links antigos: ${err.message}`, "error");
    }
  } else {
    const res = sortearRedescobrirLocal(store.state.allLinks, {
      dias: proxDias,
      n: proxN,
      seed: proxSeed,
    });
    store.setState({
      rediscover: {
        loading: false,
        itens: res.itens,
        elegiveis: res.elegiveis,
        dias: res.dias,
        n: proxN,
        seed: res.seed,
        hoje: res.hoje,
        carregado: true,
      },
    });
  }
}

function respostaLocalDemo(pergunta) {
  const termos = normalizar(pergunta)
    .split(/[^a-z0-9]+/)
    .filter((w) => w.length >= 3 && !["como", "quais", "sobre", "para", "com", "que", "dos", "das", "meu", "meus", "salvei", "guardei"].includes(w));

  const pontuados = store.state.allLinks
    .map((l) => {
      let score = 0;
      for (const t of termos) {
        if (l._tituloNorm.includes(t)) score += 3;
        if (l._conceitosNorm.some((c) => c.includes(t))) score += 2.5;
        if (l._blob.includes(t)) score += 1;
      }
      return { link: l, score };
    })
    .filter((x) => x.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 5);

  if (!pontuados.length) {
    return {
      texto:
        "Não encontrei registros correspondentes no acervo de demonstração para esses termos. Tente perguntar sobre Obsidian, Agentes de IA, Tailscale, n8n, Docker ou SQLite.",
      citacoes: [],
    };
  }

  const linhas = [
    `Encontrei ${pontuados.length} referência(s) direta(s) no acervo relacionadas à sua pergunta:`,
    "",
    ...pontuados.map(
      ({ link }, i) =>
        `${i + 1}. ${link.titulo} (${link.categoria}, ${link.dia}) — ${link.resumo}${
          link.porque_importa ? ` Destaque: ${link.porque_importa}` : ""
        }`
    ),
  ];

  return {
    texto: linhas.join("\n"),
    citacoes: pontuados.map(({ link }) => ({ nome: link.nome, titulo: link.titulo, dia: link.dia })),
  };
}

async function enviarPerguntaChat(pergunta) {
  const limpa = (pergunta || "").trim();
  if (!limpa || store.state.chatLoading) return;

  store.setState({ chatLoading: true });
  const quando = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });

  try {
    if (store.state.sourceMode === "live") {
      const dados = await perguntarChatLive(limpa);
      const resp = dados?.resposta || {};
      const citacoes = (resp.citados || []).map((c) => ({
        nome: c.nome || c,
        titulo: c.titulo || c.nome || c,
        dia: c.dia || "",
      }));
      store.setState({
        chatLoading: false,
        chatQuota: dados?.situacao || null,
        chatHistory: [
          {
            pergunta: limpa,
            quando,
            texto: resp.texto || resp.erro || "Sem resposta retornada pelo modelo.",
            citacoes,
          },
          ...store.state.chatHistory,
        ],
      });
    } else {
      const local = respostaLocalDemo(limpa);
      store.setState({
        chatLoading: false,
        chatHistory: [
          { pergunta: limpa, quando, texto: local.texto, citacoes: local.citacoes },
          ...store.state.chatHistory,
        ],
      });
    }
  } catch (err) {
    store.setState({ chatLoading: false });
    toast(`Erro na consulta IA: ${err.message}`, "error");
  }
}

function abrirNota(nome) {
  const filtered = store.getDerivados().filtered;
  const idx = filtered.findIndex((l) => l.nome === nome);
  store.setState({ selectedNome: nome, focusedIndex: idx });
}

function fecharInspector() {
  store.setState({ selectedNome: null });
}

function passoInspector(delta) {
  const filtered = store.getDerivados().filtered;
  if (!filtered.length) return;
  const atual = filtered.findIndex((l) => l.nome === store.state.selectedNome);
  const prox = Math.max(0, Math.min(filtered.length - 1, (atual === -1 ? 0 : atual) + delta));
  store.setState({ selectedNome: filtered[prox].nome, focusedIndex: prox });
}

// --------------------------------------------------------------- Listeners

function bindEvents() {
  // Omnibox & Autocomplete
  el.omnibox.addEventListener("focus", () => {
    atualizarOmniboxDropdown({ abrir: true });
  });
  el.omnibox.addEventListener("input", () => {
    store.setState({ query: el.omnibox.value, activeSmart: "" });
    omniIdx = -1;
    atualizarOmniboxDropdown({ abrir: true });
  });
  el.omnibox.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") {
      ev.preventDefault();
      if (!omniOpen) {
        atualizarOmniboxDropdown({ abrir: true });
        if (omniSugestoes.length) {
          omniIdx = 0;
          renderOmniboxMenu();
        }
      } else if (omniSugestoes.length) {
        omniIdx = (omniIdx + 1) % omniSugestoes.length;
        renderOmniboxMenu();
      }
      return;
    }
    if (ev.key === "ArrowUp") {
      if (omniOpen && omniSugestoes.length) {
        ev.preventDefault();
        omniIdx = omniIdx <= 0 ? omniSugestoes.length - 1 : omniIdx - 1;
        renderOmniboxMenu();
      }
      return;
    }
    if (ev.key === "Enter" && omniOpen && omniIdx >= 0 && omniSugestoes[omniIdx]) {
      ev.preventDefault();
      aplicarSugestaoOmnibox(omniSugestoes[omniIdx]);
      return;
    }
    if (ev.key === "Escape" && omniOpen) {
      ev.preventDefault();
      ev.stopPropagation();
      fecharOmniboxDropdown();
    }
  });
  el.omniboxDropdown.addEventListener("mousedown", (ev) => {
    ev.preventDefault();
  });
  el.omniboxDropdown.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-omni-idx]");
    if (!btn) return;
    const idx = Number(btn.dataset.omniIdx);
    if (Number.isInteger(idx) && omniSugestoes[idx]) {
      aplicarSugestaoOmnibox(omniSugestoes[idx]);
    }
  });
  el.omniboxClear.addEventListener("click", () => {
    store.setState({ query: "" });
    el.omnibox.focus();
    atualizarOmniboxDropdown({ abrir: true });
  });

  // Tema
  el.btnTheme.addEventListener("click", () => {
    const next = store.state.theme === "dark" ? "light" : "dark";
    aplicarTema(next);
    store.setState({ theme: next });
  });

  // Sidebar mobile
  el.btnSidebarToggle.addEventListener("click", () => {
    el.sidebar.classList.toggle("open");
  });

  // Status / Reconexão & Popover de Saúde do Pipeline
  el.btnRetryLive.addEventListener("click", () => carregarDados());
  el.sourcePill.addEventListener("click", (ev) => {
    ev.stopPropagation();
    el.exportMenu.classList.add("hidden");
    el.btnExportMenu.setAttribute("aria-expanded", "false");
    pipelineOpen = !pipelineOpen;
    renderPipeline(store.state);
    if (pipelineOpen && store.state.sourceMode === "live") {
      carregarEstadoPipeline();
    }
  });
  el.pipelinePopover.addEventListener("click", (ev) => {
    ev.stopPropagation();
    const actionBtn = ev.target.closest("[data-pipeline-action]");
    if (actionBtn) {
      const acao = actionBtn.dataset.pipelineAction;
      if (acao === "reconnect") {
        carregarDados().then(() => {
          if (pipelineOpen && store.state.sourceMode === "live") {
            carregarEstadoPipeline();
          }
        });
      } else if (acao === "refresh") {
        carregarEstadoPipeline();
      }
      return;
    }
    const cmdBtn = ev.target.closest("[data-run-cmd]");
    if (cmdBtn) {
      executarComandoPipeline(cmdBtn.dataset.runCmd);
    }
  });
  el.btnToggleDemo.addEventListener("click", () => carregarDados());

  // Modos de visualização
  el.modeNav.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-view]");
    if (!btn) return;
    const proxView = btn.dataset.view;
    store.setState({ view: proxView });
    if (proxView === "rediscover" && !store.state.rediscover.carregado) {
      carregarRedescobrir();
    }
    el.sidebar.classList.remove("open");
  });

  // Navegação pelo histórico do navegador (popstate)
  window.addEventListener("popstate", () => {
    store.substituirEstadoPorUrl(lerEstadoDaUrl(window.location.search));
    if (store.state.view === "rediscover" && !store.state.rediscover.carregado) {
      carregarRedescobrir();
    }
  });

  // Buscas Favoritas (formulário inline, sem window.prompt)
  const abrirFormSalvarBusca = () => {
    el.saveSearchForm.classList.remove("hidden");
    el.sidebar.classList.add("open");
    el.saveSearchName.focus();
  };
  const fecharFormSalvarBusca = () => {
    el.saveSearchForm.classList.add("hidden");
    el.saveSearchName.value = "";
  };

  el.btnOpenSaveSearch.addEventListener("click", abrirFormSalvarBusca);
  el.btnToolbarSaveSearch.addEventListener("click", abrirFormSalvarBusca);
  el.btnCancelSaveSearch.addEventListener("click", fecharFormSalvarBusca);

  el.saveSearchForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const nome = el.saveSearchName.value.trim();
    if (!nome) {
      el.saveSearchName.focus();
      return;
    }
    const preset = store.salvarBuscaAtual(nome);
    fecharFormSalvarBusca();
    if (preset) {
      toast(`Busca favorita salva: "${preset.nome}"`, "success");
    }
  });

  el.savedSearchesList.addEventListener("click", (ev) => {
    const removeBtn = ev.target.closest("[data-remove-saved-search]");
    if (removeBtn) {
      store.removerBuscaSalva(removeBtn.dataset.removeSavedSearch);
      toast("Busca favorita removida.", "info");
      return;
    }
    const applyBtn = ev.target.closest("[data-apply-saved-search]");
    if (applyBtn) {
      const ok = store.aplicarBuscaSalva(applyBtn.dataset.applySavedSearch);
      if (ok) {
        if (store.state.view === "rediscover" && !store.state.rediscover.carregado) {
          carregarRedescobrir();
        }
        el.sidebar.classList.remove("open");
      }
    }
  });

  // Smart views
  el.smartViews.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-smart]");
    if (!btn) return;
    store.aplicarSmartView(btn.dataset.smart);
    el.sidebar.classList.remove("open");
  });

  // Facetas na sidebar
  el.sidebar.addEventListener("click", (ev) => {
    const catBtn = ev.target.closest("[data-toggle-cat]");
    if (catBtn) {
      store.toggleInArray("categories", catBtn.dataset.toggleCat);
      return;
    }
    const triBtn = ev.target.closest("[data-toggle-triagem]");
    if (triBtn) {
      store.toggleInArray("triagens", triBtn.dataset.toggleTriagem);
      return;
    }
    const areaBtn = ev.target.closest("[data-toggle-area]");
    if (areaBtn) {
      store.toggleInArray("areas", areaBtn.dataset.toggleArea);
      return;
    }
    const domBtn = ev.target.closest("[data-set-domain]");
    if (domBtn) {
      const dom = domBtn.dataset.setDomain;
      store.setState({ domain: store.state.domain === dom ? "" : dom, activeSmart: "" });
    }
  });

  el.resetCategories.addEventListener("click", () => store.setState({ categories: [] }));
  el.resetTriagem.addEventListener("click", () => store.setState({ triagens: [] }));
  el.resetAreas.addEventListener("click", () => store.setState({ areas: [] }));
  el.resetDomain.addEventListener("click", () => store.setState({ domain: "" }));
  el.resetDates.addEventListener("click", () => store.setState({ dateFrom: "", dateTo: "", timeRange: "all" }));

  // Radar temporal
  el.btnToggleTelemetry.addEventListener("click", () => {
    store.setState({ telemetryCollapsed: !store.state.telemetryCollapsed });
  });

  el.timePresetGroup.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-range]");
    if (!btn) return;
    store.setState({ timeRange: btn.dataset.range, dateFrom: "", dateTo: "", activeSmart: "" });
  });

  el.dateFrom.addEventListener("change", () => {
    store.setState({ dateFrom: el.dateFrom.value, timeRange: "all", activeSmart: "" });
  });

  el.dateTo.addEventListener("change", () => {
    store.setState({ dateTo: el.dateTo.value, timeRange: "all", activeSmart: "" });
  });

  el.temporalChart.addEventListener("click", (ev) => {
    const bar = ev.target.closest(".temporal-bar");
    if (!bar) return;
    const { from, to } = bar.dataset;
    if (store.state.dateFrom === from && store.state.dateTo === to) {
      store.setState({ dateFrom: "", dateTo: "", timeRange: "all" });
    } else {
      store.setState({ dateFrom: from, dateTo: to, timeRange: "all", activeSmart: "" });
    }
  });

  // Toolbar: chips, layout, ordenação, limpar
  el.activeFilters.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-remove-chip]");
    if (!btn) return;
    const { removeChip: type, chipValue: val } = btn.dataset;
    if (type === "query") store.setState({ query: "" });
    else if (type === "cat") store.toggleInArray("categories", val);
    else if (type === "triagem") store.toggleInArray("triagens", val);
    else if (type === "area") store.toggleInArray("areas", val);
    else if (type === "domain") store.setState({ domain: "" });
    else if (type === "concept") store.toggleInArray("concepts", val);
    else if (type === "timeRange") store.setState({ timeRange: "all" });
    else if (type === "dates") store.setState({ dateFrom: "", dateTo: "" });
    else if (type === "minRating") store.setState({ minRating: 0 });
    else if (type === "onlyCandidates") store.setState({ onlyCandidates: false });
  });

  el.layoutSwitch.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-layout]");
    if (btn) store.setState({ layout: btn.dataset.layout });
  });

  el.sortSelect.addEventListener("change", () => store.setState({ sort: el.sortSelect.value }));
  el.btnClearAll.addEventListener("click", () => store.limparFiltros());

  // Delegação de eventos no palco principal
  el.viewRoot.addEventListener("click", (ev) => {
    const batchBtn = ev.target.closest("[data-toggle-batch]");
    if (batchBtn) {
      ev.stopPropagation();
      const nome = batchBtn.dataset.toggleBatch;
      if (ev.shiftKey && lastBatchAnchor) {
        const todosBtns = Array.from(el.viewRoot.querySelectorAll("[data-toggle-batch]"));
        const nomesVisiveis = todosBtns.map((b) => b.dataset.toggleBatch).filter(Boolean);
        const idxA = nomesVisiveis.indexOf(lastBatchAnchor);
        const idxB = nomesVisiveis.indexOf(nome);
        if (idxA !== -1 && idxB !== -1) {
          const ini = Math.min(idxA, idxB);
          const fim = Math.max(idxA, idxB);
          store.selectBatchRange(nomesVisiveis.slice(ini, fim + 1));
          lastBatchAnchor = nome;
          return;
        }
      }
      store.toggleBatchSelect(nome);
      lastBatchAnchor = nome;
      return;
    }

    const zoomBtn = ev.target.closest("[data-constellation-zoom]");
    if (zoomBtn) {
      const dir = zoomBtn.dataset.constellationZoom;
      if (constelacaoCtrl) {
        if (dir === "in") constelacaoCtrl.zoomIn();
        else if (dir === "out") constelacaoCtrl.zoomOut();
        else if (dir === "reset") constelacaoCtrl.resetCamera();
      }
      return;
    }

    const affBtn = ev.target.closest("[data-constellation-affinity]");
    if (affBtn) {
      store.setState({
        constellationMinAffinity: Number(affBtn.dataset.constellationAffinity) || 0,
      });
      return;
    }

    const scopeBtn = ev.target.closest("[data-constellation-scope]");
    if (scopeBtn) {
      store.setState({
        constellationScope: scopeBtn.dataset.constellationScope === "filtered" ? "filtered" : "all",
      });
      return;
    }

    const limitBtn = ev.target.closest("[data-constellation-limit]");
    if (limitBtn) {
      store.setState({
        constellationLimit: Number(limitBtn.dataset.constellationLimit) || 0,
      });
      return;
    }

    const pulseBtn = ev.target.closest('[data-action="constellation-pulse"]');
    if (pulseBtn) {
      if (constelacaoCtrl) constelacaoCtrl.pulsar();
      return;
    }

    const domBtn = ev.target.closest("[data-set-domain]");
    if (domBtn) {
      const dom = domBtn.dataset.setDomain;
      if (dom) {
        store.setState({ domain: dom, view: "explorer", activeSmart: "" });
      }
      return;
    }

    const clearBtn = ev.target.closest('[data-action="clear-all"]');
    if (clearBtn) {
      store.limparFiltros();
      return;
    }

    const loadMoreBtn = ev.target.closest('[data-action="load-more"]');
    if (loadMoreBtn) {
      store.carregarMais(48);
      return;
    }

    const showAllBtn = ev.target.closest('[data-action="show-all"]');
    if (showAllBtn) {
      store.mostrarTodos(store.getDerivados().filtered.length);
      return;
    }

    const startTriageBtn = ev.target.closest("[data-start-triage]");
    if (startTriageBtn) {
      store.iniciarRitualTriagem(startTriageBtn.dataset.startTriage);
      return;
    }

    const triageDecideBtn = ev.target.closest("[data-triage-decide]");
    if (triageDecideBtn) {
      executarDecisaoTriagem(triageDecideBtn.dataset.triageDecide);
      return;
    }

    if (ev.target.closest("[data-triage-skip]")) {
      store.avancarRitualTriagem("pular");
      return;
    }

    if (ev.target.closest("[data-triage-undo]")) {
      store.voltarRitualTriagem();
      return;
    }

    if (ev.target.closest("[data-triage-exit]")) {
      store.setState({
        view: "explorer",
        triage: {
          scope: "inbox",
          queue: [],
          index: 0,
          done: 0,
          stats: { inbox: 0, lido: 0, aplicado: 0, descartado: 0, pulados: 0 },
          history: [],
        },
      });
      return;
    }

    const rdDiasBtn = ev.target.closest("[data-rediscover-dias]");
    if (rdDiasBtn) {
      carregarRedescobrir({ dias: Number(rdDiasBtn.dataset.rediscoverDias) });
      return;
    }

    const rdNBtn = ev.target.closest("[data-rediscover-n]");
    if (rdNBtn) {
      carregarRedescobrir({ n: Number(rdNBtn.dataset.rediscoverN) });
      return;
    }

    if (ev.target.closest("[data-rediscover-reroll]")) {
      carregarRedescobrir({ reroll: true });
      return;
    }

    const avaliarBtn = ev.target.closest("[data-avaliar]");
    if (avaliarBtn) {
      ev.stopPropagation();
      executarAvaliacao(avaliarBtn.dataset.nota, avaliarBtn.dataset.avaliar);
      return;
    }

    const triarBtn = ev.target.closest("[data-triar]");
    if (triarBtn) {
      ev.stopPropagation();
      executarTriagem(triarBtn.dataset.nota, triarBtn.dataset.triar);
      return;
    }

    const conceptBtn = ev.target.closest("[data-filter-concept]");
    if (conceptBtn) {
      ev.stopPropagation();
      const nome = conceptBtn.dataset.filterConcept;
      if (nome) store.toggleInArray("concepts", nome);
      return;
    }

    const catBtn = ev.target.closest("[data-filter-cat]");
    if (catBtn) {
      store.setState({ categories: [catBtn.dataset.filterCat], view: "explorer", activeSmart: "" });
      return;
    }

    const askBtn = ev.target.closest("[data-ask]");
    if (askBtn) {
      enviarPerguntaChat(askBtn.dataset.ask);
      return;
    }

    const openEl = ev.target.closest("[data-open-link]");
    if (openEl) {
      abrirNota(openEl.dataset.openLink);
    }
  });

  el.viewRoot.addEventListener("input", (ev) => {
    if (ev.target && ev.target.id === "constellation-filter-input") {
      store.setState({ constellationFilter: ev.target.value });
    }
  });

  el.viewRoot.addEventListener("submit", (ev) => {
    if (ev.target && ev.target.id === "assistant-form") {
      ev.preventDefault();
      const input = document.getElementById("assistant-input");
      if (input) enviarPerguntaChat(input.value);
    }
  });

  // Barra flutuante de seleção em lote
  el.batchBar.addEventListener("click", (ev) => {
    const triarLoteBtn = ev.target.closest("[data-batch-triar]");
    if (triarLoteBtn) {
      executarTriagemLote(triarLoteBtn.dataset.batchTriar);
      return;
    }
    const exportLoteBtn = ev.target.closest("[data-batch-export]");
    if (exportLoteBtn) {
      const formato = exportLoteBtn.dataset.batchExport || "md";
      const selecionadosSet = new Set(store.state.selectedBatch);
      const itens = store.state.allLinks.filter((l) => selecionadosSet.has(l.nome));
      if (itens.length) {
        exportarRecorte(itens, formato);
        toast(
          `Exportados ${itens.length} registro(s) selecionado(s) em .${formato}`,
          "success"
        );
      }
      return;
    }
    if (ev.target.closest("#btn-batch-select-visible")) {
      const todosBtns = Array.from(el.viewRoot.querySelectorAll("[data-toggle-batch]"));
      const nomes = todosBtns.map((b) => b.dataset.toggleBatch).filter(Boolean);
      if (nomes.length) {
        store.selectBatchRange(nomes);
      } else {
        const derivados = store.getDerivados();
        const vis = derivados.filtered
          .slice(0, store.state.visibleCount)
          .map((l) => l.nome);
        store.selectBatchRange(vis);
      }
      return;
    }
    if (ev.target.closest("#btn-batch-clear")) {
      lastBatchAnchor = null;
      store.clearBatch();
    }
  });

  // Inspector Drawer
  el.drawerBackdrop.addEventListener("click", fecharInspector);
  el.inspectorContent.addEventListener("click", async (ev) => {
    if (ev.target.closest("[data-close-inspector]")) {
      fecharInspector();
      return;
    }
    const copyBtn = ev.target.closest("[data-copy-url]");
    if (copyBtn) {
      const url = copyBtn.dataset.copyUrl;
      if (url && navigator.clipboard) {
        await navigator.clipboard.writeText(url).catch(() => {});
        toast("URL copiada para a área de transferência.", "success");
      }
      return;
    }
    const triarBtn = ev.target.closest("[data-triar]");
    if (triarBtn) {
      executarTriagem(triarBtn.dataset.nota, triarBtn.dataset.triar);
      return;
    }
    const avaliarBtn = ev.target.closest("[data-avaliar]");
    if (avaliarBtn) {
      executarAvaliacao(avaliarBtn.dataset.nota, avaliarBtn.dataset.avaliar);
      return;
    }
    const saveNotesBtn = ev.target.closest("[data-save-notes]");
    if (saveNotesBtn) {
      const textarea = document.getElementById("inspector-notes-input");
      if (textarea) {
        executarSalvarNotas(saveNotesBtn.dataset.saveNotes, textarea.value);
      }
      return;
    }
    const openLinkBtn = ev.target.closest("[data-open-link]");
    if (openLinkBtn) {
      abrirNota(openLinkBtn.dataset.openLink);
      return;
    }
    const conceptBtn = ev.target.closest("[data-filter-concept]");
    if (conceptBtn) {
      store.toggleInArray("concepts", conceptBtn.dataset.filterConcept);
      fecharInspector();
      return;
    }
    const stepBtn = ev.target.closest("[data-step-inspector]");
    if (stepBtn) {
      passoInspector(Number(stepBtn.dataset.stepInspector));
    }
  });

  // Notas pessoais no inspetor: NÃO dispara store.setState ao digitar para preservar foco
  el.inspectorContent.addEventListener("input", (ev) => {
    if (ev.target && ev.target.id === "inspector-notes-input") {
      const statusEl = document.getElementById("inspector-notes-status");
      if (statusEl) {
        statusEl.textContent = "Alterações não salvas · Ctrl+Enter para salvar";
        statusEl.classList.add("notes-status-dirty");
      }
    }
  });

  // Reclassificação (Categoria & Área) no inspetor
  el.inspectorContent.addEventListener("change", (ev) => {
    const sel = ev.target.closest("[data-reclassificar]");
    if (!sel) return;
    executarReclassificacao(sel.dataset.nota, sel.dataset.reclassificar, sel.value);
  });

  el.inspectorContent.addEventListener("keydown", (ev) => {
    if (
      ev.target &&
      ev.target.id === "inspector-notes-input" &&
      (ev.ctrlKey || ev.metaKey) &&
      ev.key === "Enter"
    ) {
      ev.preventDefault();
      if (store.state.selectedNome) {
        executarSalvarNotas(store.state.selectedNome, ev.target.value);
      }
    }
  });

  // Menu de exportação
  el.btnExportMenu.addEventListener("click", (ev) => {
    ev.stopPropagation();
    if (pipelineOpen) {
      pipelineOpen = false;
      renderPipeline(store.state);
    }
    const open = el.exportMenu.classList.toggle("hidden");
    el.btnExportMenu.setAttribute("aria-expanded", String(!open));
  });

  el.exportMenu.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-export]");
    if (!btn) return;
    const filtered = store.getDerivados().filtered;
    exportarRecorte(filtered, btn.dataset.export);
    el.exportMenu.classList.add("hidden");
    toast(`Exportados ${filtered.length} registro(s) em .${btn.dataset.export}`, "success");
  });

  document.addEventListener("click", (ev) => {
    el.exportMenu.classList.add("hidden");
    el.btnExportMenu.setAttribute("aria-expanded", "false");
    if (pipelineOpen && !ev.target.closest(".pipeline-dropdown")) {
      pipelineOpen = false;
      renderPipeline(store.state);
    }
    if (omniOpen && el.omniboxWrap && !el.omniboxWrap.contains(ev.target)) {
      fecharOmniboxDropdown();
    }
  });

  // Modal de ajuda
  const abrirAjuda = () => el.helpModal.classList.remove("hidden");
  const fecharAjuda = () => el.helpModal.classList.add("hidden");
  el.btnSyntaxHelp.addEventListener("click", abrirAjuda);
  el.btnCloseHelp.addEventListener("click", fecharAjuda);
  el.helpModal.addEventListener("click", (ev) => {
    if (ev.target === el.helpModal) fecharAjuda();
  });

  // Atalhos globais de teclado
  document.addEventListener("keydown", (ev) => {
    const tag = (ev.target && ev.target.tagName) || "";
    const digitando = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      el.omnibox.focus();
      el.omnibox.select();
      return;
    }

    if (ev.key === "Escape") {
      if (!el.helpModal.classList.contains("hidden")) fecharAjuda();
      else if (!el.saveSearchForm.classList.contains("hidden")) fecharFormSalvarBusca();
      else if (pipelineOpen) {
        pipelineOpen = false;
        renderPipeline(store.state);
      } else if (omniOpen) fecharOmniboxDropdown();
      else if (store.state.selectedNome) fecharInspector();
      else if (document.activeElement === el.omnibox) el.omnibox.blur();
      return;
    }

    if (digitando) return;

    if (ev.key === "/") {
      ev.preventDefault();
      el.omnibox.focus();
      return;
    }
    if (ev.key === "?") {
      ev.preventDefault();
      abrirAjuda();
      return;
    }

    if (store.state.selectedNome) {
      const mapaTriagem = { 1: "inbox", 2: "lido", 3: "aplicado", 4: "descartado" };
      if (mapaTriagem[ev.key]) {
        executarTriagem(store.state.selectedNome, mapaTriagem[ev.key]);
        return;
      }
      if (ev.key === "j" || ev.key === "ArrowDown") {
        ev.preventDefault();
        passoInspector(1);
        return;
      }
      if (ev.key === "k" || ev.key === "ArrowUp") {
        ev.preventDefault();
        passoInspector(-1);
        return;
      }
    } else if (
      store.state.view === "triage" &&
      store.state.triage.queue.length > 0 &&
      store.state.triage.index < store.state.triage.queue.length
    ) {
      const mapaTriagem = { 1: "inbox", 2: "lido", 3: "aplicado", 4: "descartado" };
      if (mapaTriagem[ev.key]) {
        ev.preventDefault();
        executarDecisaoTriagem(mapaTriagem[ev.key]);
        return;
      }
      const lower = ev.key.toLowerCase();
      if (lower === "s") {
        ev.preventDefault();
        store.avancarRitualTriagem("pular");
        return;
      }
      if (lower === "z") {
        ev.preventDefault();
        store.voltarRitualTriagem();
        return;
      }
    } else if (store.state.view === "explorer") {
      const filtered = store.getDerivados().filtered;
      if (!filtered.length) return;
      if (ev.key === "j" || ev.key === "ArrowDown") {
        ev.preventDefault();
        const prox = Math.min(filtered.length - 1, store.state.focusedIndex + 1);
        if (prox >= store.state.visibleCount) {
          store.setState({ focusedIndex: prox, visibleCount: prox + 48 });
        } else {
          store.setState({ focusedIndex: prox });
        }
      } else if (ev.key === "k" || ev.key === "ArrowUp") {
        ev.preventDefault();
        const ant = Math.max(0, store.state.focusedIndex - 1);
        store.setState({ focusedIndex: ant });
      } else if (ev.key === "Enter" && store.state.focusedIndex >= 0) {
        const item = filtered[store.state.focusedIndex];
        if (item) abrirNota(item.nome);
      }
    }
  });
}

// --------------------------------------------------------------- Bootstrap

aplicarTema(store.state.theme);
store.subscribe(renderApp);
bindEvents();
renderApp();
carregarDados();
