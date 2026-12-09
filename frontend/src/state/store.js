/**
 * Store reativo centralizado do LinkBrain Observatory.
 */

import { CATEGORIAS_ORDEM } from "../data/taxonomy.js";
import {
  filtrarLinks,
  maxDateOf,
  normalizar,
  ordenarLinks,
  prepararLink,
} from "./searchEngine.js";
import {
  capturarFiltrosParaPreset,
  carregarBuscasSalvas,
  lerEstadoDaUrl,
  salvarBuscasSalvas,
} from "./urlPresets.js";

const DEFAULT_VISIBLE_COUNT = 48;

const FILTER_RESET_KEYS = [
  "query",
  "categories",
  "areas",
  "triagens",
  "domain",
  "concepts",
  "timeRange",
  "dateFrom",
  "dateTo",
  "minRating",
  "onlyCandidates",
  "sort",
  "activeSmart",
];

const URL_PATCH_KEYS = [
  "query",
  "view",
  "layout",
  "sort",
  "categories",
  "areas",
  "triagens",
  "domain",
  "concepts",
  "timeRange",
  "dateFrom",
  "dateTo",
  "minRating",
  "onlyCandidates",
];

function resolverTema(valor) {
  if (valor === "light" || valor === "dark") return valor;
  if (valor === "system") {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }
    return "dark";
  }
  return "dark";
}

function lerTemaInicial() {
  if (typeof localStorage === "undefined") return "dark";
  try {
    return resolverTema(localStorage.getItem("dlb_theme"));
  } catch {
    return "dark";
  }
}

function criarStatsTriagemVazio() {
  return { inbox: 0, lido: 0, aplicado: 0, descartado: 0, pulados: 0 };
}

export function criarStore() {
  const listeners = new Set();

  const urlInicial = lerEstadoDaUrl(
    typeof window !== "undefined" && window.location ? window.location.search : ""
  );

  const state = {
    sourceMode: "loading", // "live" | "demo" | "loading"
    demoReason: "",
    liveAvailable: false,
    csrf: "",
    vaultPath: "",
    vaultNome: "",
    buildInfo: null,

    // Saúde do pipeline (/api/estado + /api/executar)
    pipelineEstado: null,
    pipelineLoading: false,
    pipelineRunningCmd: "",

    allLinks: [],
    temasApi: null,
    sinteses: { mensais: [], semanais: [] },

    // Redescobrir (/api/ressurgir ou sorteio local demo)
    rediscover: {
      loading: false,
      itens: [],
      elegiveis: 0,
      dias: 30,
      n: 5,
      seed: "",
      hoje: "",
      carregado: false,
    },

    // Ritual de triagem (queue guarda `nome` de cada link para nunca ficar stale)
    triage: {
      scope: "inbox",
      queue: [],
      index: 0,
      done: 0,
      stats: criarStatsTriagemVazio(),
      history: [],
    },

    // Filtros & navegação (hidratados pela URL)
    view: urlInicial.view, // "explorer" | "categories" | "timeline" | "concepts" | "assistant" | "triage" | "rediscover"
    layout: urlInicial.layout, // "grid" | "table"
    sort: urlInicial.sort, // "recent" | "oldest" | "rating" | "title" | "domain"
    query: urlInicial.query,
    categories: urlInicial.categories,
    areas: urlInicial.areas,
    triagens: urlInicial.triagens,
    domain: urlInicial.domain,
    concepts: urlInicial.concepts,
    timeRange: urlInicial.timeRange, // "all" | "7" | "30" | "90" | "365"
    dateFrom: urlInicial.dateFrom,
    dateTo: urlInicial.dateTo,
    minRating: urlInicial.minRating,
    onlyCandidates: urlInicial.onlyCandidates,
    activeSmart: "",

    // Paginação incremental & buscas favoritas
    visibleCount: DEFAULT_VISIBLE_COUNT,
    savedSearches: carregarBuscasSalvas(),

    // Seleção & UI
    selectedNome: null,
    selectedBatch: [],
    focusedIndex: -1,
    telemetryCollapsed: false,
    theme: lerTemaInicial(),

    // Controles da Constelação de Conceitos
    constellationMinAffinity: 0, // 0 = todos, 0.35 = médios+, 0.58 = só fortes
    constellationFilter: "",
    constellationLimit: 26, // 26 | 50 | 100 | 0 (todos)
    constellationScope: "all", // "all" | "filtered"

    // Assistente IA
    chatLoading: false,
    chatHistory: [],
    chatQuota: null,
  };

  function emit() {
    for (const fn of listeners) fn(state);
  }

  function sincronizarItemEmRediscover(nome, patch) {
    if (!state.rediscover.itens.length) return;
    let mudou = false;
    const proxItens = state.rediscover.itens.map((item) => {
      if (item.nome !== nome) return item;
      mudou = true;
      return { ...item, ...patch };
    });
    if (mudou) {
      state.rediscover = { ...state.rediscover, itens: proxItens };
    }
  }

  function setState(patch) {
    if (!patch || typeof patch !== "object") return;
    const mudouFiltro =
      !("visibleCount" in patch) && FILTER_RESET_KEYS.some((k) => k in patch);
    Object.assign(state, patch);
    if ("theme" in patch) {
      state.theme = resolverTema(patch.theme);
    }
    if (mudouFiltro) {
      state.visibleCount = DEFAULT_VISIBLE_COUNT;
    }
    emit();
  }

  function setLinks(rawLinks, meta = {}) {
    state.allLinks = (rawLinks || []).map(prepararLink);
    if (meta.sourceMode) state.sourceMode = meta.sourceMode;
    if (meta.demoReason !== undefined) state.demoReason = meta.demoReason;
    if (meta.liveAvailable !== undefined) state.liveAvailable = meta.liveAvailable;
    if (meta.csrf !== undefined) state.csrf = meta.csrf;
    if (meta.vaultPath !== undefined) state.vaultPath = meta.vaultPath;
    if (meta.vault_nome !== undefined) state.vaultNome = meta.vault_nome;
    else if (meta.vaultNome !== undefined) state.vaultNome = meta.vaultNome;
    if (meta.build !== undefined) state.buildInfo = meta.build;
    else if (meta.buildInfo !== undefined) state.buildInfo = meta.buildInfo;
    if (meta.temasApi !== undefined) state.temasApi = meta.temasApi;
    if (meta.sinteses !== undefined) {
      state.sinteses = {
        mensais: Array.isArray(meta.sinteses?.mensais) ? meta.sinteses.mensais : [],
        semanais: Array.isArray(meta.sinteses?.semanais) ? meta.sinteses.semanais : [],
      };
    }
    if (state.selectedBatch.length) {
      const validos = new Set(state.allLinks.map((item) => item.nome));
      state.selectedBatch = state.selectedBatch.filter((n) => validos.has(n));
    }
    emit();
  }

  function toggleInArray(field, value) {
    const arr = state[field];
    const exists = arr.includes(value);
    state[field] = exists ? arr.filter((v) => v !== value) : [...arr, value];
    state.activeSmart = "";
    state.visibleCount = DEFAULT_VISIBLE_COUNT;
    emit();
  }

  function aplicarSmartView(smart) {
    if (state.activeSmart === smart) {
      limparFiltros();
      return;
    }
    state.categories = [];
    state.areas = [];
    state.triagens = [];
    state.domain = "";
    state.concepts = [];
    state.dateFrom = "";
    state.dateTo = "";
    state.timeRange = "all";
    state.minRating = 0;
    state.onlyCandidates = false;
    state.activeSmart = smart;
    state.visibleCount = DEFAULT_VISIBLE_COUNT;

    if (smart === "inbox") state.triagens = ["inbox"];
    else if (smart === "aplicado") state.triagens = ["aplicado"];
    else if (smart === "recent7") state.timeRange = "7";
    else if (smart === "toprated") state.minRating = 4;
    else if (smart === "candidates") state.onlyCandidates = true;

    if (
      state.view === "assistant" ||
      state.view === "triage" ||
      state.view === "rediscover"
    ) {
      state.view = "explorer";
    }
    emit();
  }

  function limparFiltros() {
    state.query = "";
    state.categories = [];
    state.areas = [];
    state.triagens = [];
    state.domain = "";
    state.concepts = [];
    state.timeRange = "all";
    state.dateFrom = "";
    state.dateTo = "";
    state.minRating = 0;
    state.onlyCandidates = false;
    state.activeSmart = "";
    state.focusedIndex = -1;
    state.visibleCount = DEFAULT_VISIBLE_COUNT;
    emit();
  }

  function atualizarTriagemLocal(nome, para) {
    state.allLinks = state.allLinks.map((item) =>
      item.nome === nome ? prepararLink({ ...item, triagem: para }) : item
    );
    sincronizarItemEmRediscover(nome, { triagem: para });
    emit();
  }

  function atualizarNotaLocal(nome, valor) {
    const notaNormalizada =
      valor === null || valor === undefined || valor === ""
        ? null
        : Math.max(1, Math.min(5, Math.round(Number(valor))));
    state.allLinks = state.allLinks.map((item) =>
      item.nome === nome ? prepararLink({ ...item, nota: notaNormalizada }) : item
    );
    sincronizarItemEmRediscover(nome, { nota: notaNormalizada });
    emit();
  }

  function atualizarMinhasNotasLocal(nome, texto) {
    const notas = typeof texto === "string" ? texto : String(texto ?? "");
    state.allLinks = state.allLinks.map((item) =>
      item.nome === nome ? prepararLink({ ...item, minhas_notas: notas }) : item
    );
    sincronizarItemEmRediscover(nome, { minhas_notas: notas });
    emit();
  }

  function atualizarClassificacaoLocal(nome, { categoria, area } = {}) {
    if (!nome) return;
    const patch = {};
    if (categoria !== undefined && categoria !== null && categoria !== "") {
      patch.categoria = categoria;
    }
    if (area !== undefined && area !== null) {
      patch.area = area;
    }
    if (!Object.keys(patch).length) return;

    state.allLinks = state.allLinks.map((item) =>
      item.nome === nome ? prepararLink({ ...item, ...patch }) : item
    );
    sincronizarItemEmRediscover(nome, patch);
    emit();
  }

  function atualizarTriagemLoteLocal(nomes, para) {
    const conjunto = new Set((Array.isArray(nomes) ? nomes : []).filter(Boolean));
    if (conjunto.size && para) {
      state.allLinks = state.allLinks.map((item) =>
        conjunto.has(item.nome) ? prepararLink({ ...item, triagem: para }) : item
      );
      if (state.rediscover.itens.length) {
        let mudou = false;
        const proxItens = state.rediscover.itens.map((item) => {
          if (!conjunto.has(item.nome)) return item;
          mudou = true;
          return { ...item, triagem: para };
        });
        if (mudou) {
          state.rediscover = { ...state.rediscover, itens: proxItens };
        }
      }
    }
    state.selectedBatch = [];
    emit();
  }

  function toggleBatchSelect(nome) {
    if (!nome) return;
    const existe = state.selectedBatch.includes(nome);
    state.selectedBatch = existe
      ? state.selectedBatch.filter((n) => n !== nome)
      : [...state.selectedBatch, nome];
    emit();
  }

  function selectBatchRange(nomes) {
    const lista = Array.isArray(nomes) ? nomes.filter(Boolean) : [];
    if (!lista.length) return;
    const atuais = new Set(state.selectedBatch);
    const prox = [...state.selectedBatch];
    for (const nome of lista) {
      if (!atuais.has(nome)) {
        atuais.add(nome);
        prox.push(nome);
      }
    }
    state.selectedBatch = prox;
    emit();
  }

  function clearBatch() {
    state.selectedBatch = [];
    emit();
  }

  function carregarMais(step = DEFAULT_VISIBLE_COUNT) {
    const inc = Math.max(1, Number(step) || DEFAULT_VISIBLE_COUNT);
    state.visibleCount += inc;
    emit();
  }

  function mostrarTodos(total) {
    const alvo = Math.max(
      Number(total) || state.allLinks.length,
      DEFAULT_VISIBLE_COUNT
    );
    state.visibleCount = alvo;
    emit();
  }

  function iniciarRitualTriagem(scope = "inbox") {
    const escopo = scope === "filtered" ? "filtered" : "inbox";
    const base =
      escopo === "filtered"
        ? filtrarLinks(state.allLinks, state)
        : ordenarLinks(
            state.allLinks.filter((item) => item.triagem === "inbox"),
            "recent"
          );

    state.triage = {
      scope: escopo,
      queue: base.map((item) => item.nome),
      index: 0,
      done: 0,
      stats: criarStatsTriagemVazio(),
      history: [],
    };
    emit();
  }

  function avancarRitualTriagem(destino) {
    const { queue, index, done, stats, history } = state.triage;
    if (index >= queue.length) return null;

    const atual = queue[index];
    const nome = typeof atual === "string" ? atual : atual?.nome || "";
    const dest = destino === "pular" ? "pulados" : String(destino || "pulados");
    const chaveStat = dest in stats ? dest : "pulados";

    const registro = { nome, destino: chaveStat };
    state.triage = {
      ...state.triage,
      index: index + 1,
      done: chaveStat === "pulados" ? done : done + 1,
      stats: {
        ...stats,
        [chaveStat]: (stats[chaveStat] || 0) + 1,
      },
      history: [...history, registro],
    };
    emit();
    return registro;
  }

  function voltarRitualTriagem() {
    const { index, done, stats, history } = state.triage;
    if (index <= 0) return null;

    const ultimo = history.length ? history[history.length - 1] : null;
    const proxStats = { ...stats };
    let proxDone = done;

    if (ultimo && ultimo.destino) {
      if (ultimo.destino in proxStats) {
        proxStats[ultimo.destino] = Math.max(0, (proxStats[ultimo.destino] || 0) - 1);
      }
      if (ultimo.destino !== "pulados") {
        proxDone = Math.max(0, done - 1);
      }
    }

    state.triage = {
      ...state.triage,
      index: index - 1,
      done: proxDone,
      stats: proxStats,
      history: history.length ? history.slice(0, -1) : [],
    };
    emit();
    return ultimo;
  }

  function salvarBuscaAtual(nome) {
    const limpo = String(nome || "").trim();
    if (!limpo) return null;

    const preset = {
      id: `preset_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`,
      nome: limpo,
      criadoEm: new Date().toISOString(),
      filtros: capturarFiltrosParaPreset(state),
    };
    state.savedSearches = [preset, ...state.savedSearches];
    salvarBuscasSalvas(state.savedSearches);
    emit();
    return preset;
  }

  function removerBuscaSalva(id) {
    state.savedSearches = state.savedSearches.filter((p) => p.id !== id);
    salvarBuscasSalvas(state.savedSearches);
    emit();
  }

  function aplicarBuscaSalva(id) {
    const preset = state.savedSearches.find((p) => p.id === id);
    if (!preset || !preset.filtros) return false;

    const f = capturarFiltrosParaPreset(preset.filtros);
    state.query = f.query;
    state.categories = [...f.categories];
    state.areas = [...f.areas];
    state.triagens = [...f.triagens];
    state.domain = f.domain;
    state.concepts = [...f.concepts];
    state.timeRange = f.timeRange;
    state.dateFrom = f.dateFrom;
    state.dateTo = f.dateTo;
    state.minRating = f.minRating;
    state.onlyCandidates = f.onlyCandidates;
    state.view = f.view;
    state.layout = f.layout;
    state.sort = f.sort;
    state.activeSmart = "";
    state.focusedIndex = -1;
    state.visibleCount = DEFAULT_VISIBLE_COUNT;
    emit();
    return true;
  }

  function substituirEstadoPorUrl(patch) {
    if (!patch || typeof patch !== "object") return;
    for (const chave of URL_PATCH_KEYS) {
      if (!(chave in patch)) continue;
      const val = patch[chave];
      state[chave] = Array.isArray(val) ? [...val] : val;
    }
    state.activeSmart = "";
    state.focusedIndex = -1;
    state.visibleCount = DEFAULT_VISIBLE_COUNT;
    emit();
  }

  function temFiltrosAtivos() {
    return Boolean(
      state.query.trim() ||
        state.categories.length ||
        state.areas.length ||
        state.triagens.length ||
        state.domain ||
        state.concepts.length ||
        state.timeRange !== "all" ||
        state.dateFrom ||
        state.dateTo ||
        state.minRating > 0 ||
        state.onlyCandidates
    );
  }

  function getDerivados() {
    const filtered = filtrarLinks(state.allLinks, state);
    const total = state.allLinks.length;

    const catCounts = Object.fromEntries(CATEGORIAS_ORDEM.map((c) => [c, 0]));
    const triagemCounts = { inbox: 0, lido: 0, aplicado: 0, descartado: 0 };
    const areaCounts = {};
    const domainCounts = {};
    const domainStatsMap = new Map();
    const conceptMap = new Map();
    const daysSet = new Set();

    const hojeRef = maxDateOf(state.allLinks) || new Date().toISOString().slice(0, 10);
    const d7 = new Date(`${hojeRef}T12:00:00Z`);
    d7.setUTCDate(d7.getUTCDate() - 6);
    const lim7 = d7.toISOString().slice(0, 10);

    let recent7Count = 0;
    let topRatedCount = 0;
    let candidatesLinksCount = 0;

    for (const item of state.allLinks) {
      catCounts[item.categoria] = (catCounts[item.categoria] || 0) + 1;
      triagemCounts[item.triagem] = (triagemCounts[item.triagem] || 0) + 1;
      if (item.area) areaCounts[item.area] = (areaCounts[item.area] || 0) + 1;
      if (item.dominio) {
        domainCounts[item.dominio] = (domainCounts[item.dominio] || 0) + 1;
        if (!domainStatsMap.has(item.dominio)) {
          domainStatsMap.set(item.dominio, {
            dominio: item.dominio,
            total: 0,
            aplicado: 0,
            lido: 0,
            inbox: 0,
            descartado: 0,
          });
        }
        const ds = domainStatsMap.get(item.dominio);
        ds.total += 1;
        if (item.triagem === "aplicado") ds.aplicado += 1;
        else if (item.triagem === "lido") ds.lido += 1;
        else if (item.triagem === "descartado") ds.descartado += 1;
        else ds.inbox += 1;
      }
      if (item.dia) {
        daysSet.add(item.dia);
        if (item.dia >= lim7) recent7Count += 1;
      }
      if (item.nota != null && item.nota >= 4) topRatedCount += 1;
      if (item.sem_pagina.length > 0) candidatesLinksCount += 1;

      for (const c of item.conceitos) {
        const k = normalizar(c);
        if (!k) continue;
        const ehCandidato = item._semPaginaSet.has(c);
        if (!conceptMap.has(k)) {
          conceptMap.set(k, {
            nome: c,
            key: k,
            total: 0,
            temPagina: !ehCandidato,
            dias: new Set(),
            links: [],
            categorias: new Set(),
          });
        }
        const entry = conceptMap.get(k);
        entry.total += 1;
        if (!ehCandidato) entry.temPagina = true;
        if (item.dia) entry.dias.add(item.dia);
        entry.links.push(item.nome);
        entry.categorias.add(item.categoria);
      }
    }

    const conceptsList = Array.from(conceptMap.values())
      .map((c) => ({
        ...c,
        diasCount: c.dias.size,
        categorias: Array.from(c.categorias),
      }))
      .sort((a, b) => b.total - a.total || a.nome.localeCompare(b.nome, "pt-BR"));

    // Escopo da Constelação: acervo inteiro ou apenas o recorte filtrado atual
    let constellationLinks = state.allLinks;
    let constellationConcepts = conceptsList;
    if (state.constellationScope === "filtered") {
      constellationLinks = filtered;
      const filtMap = new Map();
      for (const item of filtered) {
        for (const c of item.conceitos) {
          const k = normalizar(c);
          if (!k) continue;
          const ehCandidato = item._semPaginaSet.has(c);
          if (!filtMap.has(k)) {
            filtMap.set(k, {
              nome: c,
              key: k,
              total: 0,
              temPagina: !ehCandidato,
              dias: new Set(),
              links: [],
              categorias: new Set(),
            });
          }
          const entry = filtMap.get(k);
          entry.total += 1;
          if (!ehCandidato) entry.temPagina = true;
          if (item.dia) entry.dias.add(item.dia);
          entry.links.push(item.nome);
          entry.categorias.add(item.categoria);
        }
      }
      constellationConcepts = Array.from(filtMap.values())
        .map((c) => ({
          ...c,
          diasCount: c.dias.size,
          categorias: Array.from(c.categorias),
        }))
        .sort((a, b) => b.total - a.total || a.nome.localeCompare(b.nome, "pt-BR"));
    }

    const topDomains = Object.entries(domainCounts)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 10);

    const domainValueStats = Array.from(domainStatsMap.values())
      .map((ds) => {
        const triados = ds.aplicado + ds.lido + ds.descartado;
        const taxaValor =
          triados > 0
            ? Math.round(((ds.aplicado * 1 + ds.lido * 0.5) / triados) * 100)
            : 0;
        const taxaDescarte =
          triados > 0 ? Math.round((ds.descartado / triados) * 100) : 0;
        return {
          dominio: ds.dominio,
          total: ds.total,
          aplicado: ds.aplicado,
          lido: ds.lido,
          inbox: ds.inbox,
          descartado: ds.descartado,
          taxaValor,
          taxaDescarte,
        };
      })
      .sort(
        (a, b) =>
          b.taxaValor - a.taxaValor ||
          b.total - a.total ||
          a.dominio.localeCompare(b.dominio)
      )
      .slice(0, 10);

    const activeCategoriesCount = Object.values(catCounts).filter((v) => v > 0).length;

    return {
      total,
      filtered,
      catCounts,
      triagemCounts,
      areaCounts,
      domainCounts,
      topDomains,
      domainValueStats,
      conceptsList,
      constellationLinks,
      constellationConcepts,
      daysCount: daysSet.size,
      activeCategoriesCount,
      smartCounts: {
        inbox: triagemCounts.inbox,
        aplicado: triagemCounts.aplicado,
        recent7: recent7Count,
        toprated: topRatedCount,
        candidates: candidatesLinksCount,
      },
    };
  }

  return {
    state,
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    setState,
    setLinks,
    toggleInArray,
    aplicarSmartView,
    limparFiltros,
    atualizarTriagemLocal,
    atualizarNotaLocal,
    atualizarMinhasNotasLocal,
    atualizarClassificacaoLocal,
    atualizarTriagemLoteLocal,
    toggleBatchSelect,
    selectBatchRange,
    clearBatch,
    carregarMais,
    mostrarTodos,
    iniciarRitualTriagem,
    avancarRitualTriagem,
    voltarRitualTriagem,
    salvarBuscaAtual,
    removerBuscaSalva,
    aplicarBuscaSalva,
    substituirEstadoPorUrl,
    temFiltrosAtivos,
    getDerivados,
  };
}
