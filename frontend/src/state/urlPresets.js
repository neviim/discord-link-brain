/**
 * Sincronização de estado de filtros/visão com a URL (deep-linking via querystring)
 * e persistência local de buscas favoritas (`localStorage`).
 */

import { CATEGORIAS_ORDEM } from "../data/taxonomy.js";

export const VIEWS_VALIDAS = [
  "explorer",
  "categories",
  "timeline",
  "concepts",
  "assistant",
  "triage",
  "rediscover",
];

export const LAYOUTS_VALIDOS = ["grid", "table"];

export const SORTS_VALIDOS = ["recent", "oldest", "rating", "title", "domain"];

export const RANGES_VALIDOS = ["all", "7", "30", "90", "365"];

export const TRIAGENS_VALIDAS = ["inbox", "lido", "aplicado", "descartado"];

export const SAVED_SEARCHES_KEY = "dlb_saved_searches_v1";

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function lerListaParam(params, chave, { separarVirgula = true } = {}) {
  const brutos = params.getAll(chave);
  const saida = [];
  const vistos = new Set();

  for (const bruto of brutos) {
    const partes = separarVirgula ? String(bruto).split(",") : [String(bruto)];
    for (const parte of partes) {
      const limpo = parte.trim();
      if (limpo && !vistos.has(limpo)) {
        vistos.add(limpo);
        saida.push(limpo);
      }
    }
  }
  return saida;
}

function sanitizarAreas(lista) {
  const saida = [];
  const vistos = new Set();
  for (const item of lista) {
    const limpo = String(item || "").trim().toLowerCase();
    if (!limpo) continue;
    const normalizada = limpo.includes("/") ? limpo : `area/${limpo}`;
    if (!vistos.has(normalizada)) {
      vistos.add(normalizada);
      saida.push(normalizada);
    }
  }
  return saida;
}

/**
 * Lê parâmetros da querystring e devolve um patch sanitizado pronto para hidratar o store.
 */
export function lerEstadoDaUrl(search = "") {
  const params = new URLSearchParams(typeof search === "string" ? search : "");

  const viewRaw = (params.get("view") || "").trim();
  const layoutRaw = (params.get("layout") || "").trim();
  const sortRaw = (params.get("sort") || "").trim();
  const rangeRaw = (params.get("range") || "").trim();
  const deRaw = (params.get("de") || "").trim();
  const ateRaw = (params.get("ate") || "").trim();
  const notaRaw = Number(params.get("nota"));
  const candRaw = (params.get("cand") || "").trim().toLowerCase();

  const categories = lerListaParam(params, "cat")
    .map((c) => c.toLowerCase())
    .filter((c) => CATEGORIAS_ORDEM.includes(c));

  const triagens = lerListaParam(params, "triagem")
    .map((t) => t.toLowerCase())
    .filter((t) => TRIAGENS_VALIDAS.includes(t));

  const areas = sanitizarAreas(lerListaParam(params, "area"));

  const concepts = lerListaParam(params, "c", { separarVirgula: true });

  const minRating =
    Number.isFinite(notaRaw) && notaRaw >= 1 && notaRaw <= 5 ? Math.floor(notaRaw) : 0;

  return {
    query: params.get("q") || "",
    view: VIEWS_VALIDAS.includes(viewRaw) ? viewRaw : "explorer",
    layout: LAYOUTS_VALIDOS.includes(layoutRaw) ? layoutRaw : "grid",
    sort: SORTS_VALIDOS.includes(sortRaw) ? sortRaw : "recent",
    categories,
    areas,
    triagens,
    domain: (params.get("dom") || "").trim(),
    concepts,
    timeRange: RANGES_VALIDOS.includes(rangeRaw) ? rangeRaw : "all",
    dateFrom: ISO_DATE_RE.test(deRaw) ? deRaw : "",
    dateTo: ISO_DATE_RE.test(ateRaw) ? ateRaw : "",
    minRating,
    onlyCandidates: candRaw === "1" || candRaw === "true",
  };
}

/**
 * Serializa o estado atual para uma querystring limpa (sem "?" inicial),
 * omitindo valores padrão para manter a URL legível e compartilhável.
 */
export function serializarEstadoParaUrl(state) {
  if (!state || typeof state !== "object") return "";

  const params = new URLSearchParams();

  if (state.query && String(state.query).trim()) {
    params.set("q", String(state.query));
  }
  if (state.view && state.view !== "explorer" && VIEWS_VALIDAS.includes(state.view)) {
    params.set("view", state.view);
  }
  if (state.layout && state.layout !== "grid" && LAYOUTS_VALIDOS.includes(state.layout)) {
    params.set("layout", state.layout);
  }
  if (state.sort && state.sort !== "recent" && SORTS_VALIDOS.includes(state.sort)) {
    params.set("sort", state.sort);
  }
  if (Array.isArray(state.categories) && state.categories.length) {
    params.set("cat", state.categories.join(","));
  }
  if (Array.isArray(state.areas) && state.areas.length) {
    params.set("area", state.areas.join(","));
  }
  if (Array.isArray(state.triagens) && state.triagens.length) {
    params.set("triagem", state.triagens.join(","));
  }
  if (state.domain && String(state.domain).trim()) {
    params.set("dom", String(state.domain).trim());
  }
  if (Array.isArray(state.concepts) && state.concepts.length) {
    for (const c of state.concepts) {
      if (c && String(c).trim()) params.append("c", String(c).trim());
    }
  }
  if (
    state.timeRange &&
    state.timeRange !== "all" &&
    RANGES_VALIDOS.includes(String(state.timeRange))
  ) {
    params.set("range", String(state.timeRange));
  }
  if (state.dateFrom && ISO_DATE_RE.test(state.dateFrom)) {
    params.set("de", state.dateFrom);
  }
  if (state.dateTo && ISO_DATE_RE.test(state.dateTo)) {
    params.set("ate", state.dateTo);
  }
  if (Number(state.minRating) >= 1 && Number(state.minRating) <= 5) {
    params.set("nota", String(Math.floor(Number(state.minRating))));
  }
  if (state.onlyCandidates) {
    params.set("cand", "1");
  }

  return params.toString();
}

/**
 * Atualiza a URL atual via `history.replaceState` apenas se a querystring mudar,
 * evitando poluir o histórico do navegador a cada tecla digitada.
 */
export function escreverEstadoNaUrl(state) {
  if (typeof window === "undefined" || !window.history || !window.location) return;
  try {
    const qs = serializarEstadoParaUrl(state);
    const proxSearch = qs ? `?${qs}` : "";
    if (window.location.search === proxSearch) return;
    const novaUrl = `${window.location.pathname}${proxSearch}${window.location.hash || ""}`;
    window.history.replaceState(null, "", novaUrl);
  } catch {
    // ignora ambientes restritos (ex.: file:// ou sandbox)
  }
}

/**
 * Extrai o subconjunto serializável de filtros/visão para salvar em um preset.
 */
export function capturarFiltrosParaPreset(state) {
  return {
    query: String(state?.query || ""),
    categories: Array.isArray(state?.categories) ? [...state.categories] : [],
    areas: Array.isArray(state?.areas) ? [...state.areas] : [],
    triagens: Array.isArray(state?.triagens) ? [...state.triagens] : [],
    domain: String(state?.domain || ""),
    concepts: Array.isArray(state?.concepts) ? [...state.concepts] : [],
    timeRange: RANGES_VALIDOS.includes(String(state?.timeRange)) ? String(state.timeRange) : "all",
    dateFrom: ISO_DATE_RE.test(String(state?.dateFrom || "")) ? String(state.dateFrom) : "",
    dateTo: ISO_DATE_RE.test(String(state?.dateTo || "")) ? String(state.dateTo) : "",
    minRating:
      Number.isFinite(Number(state?.minRating)) && Number(state.minRating) > 0
        ? Math.min(5, Math.floor(Number(state.minRating)))
        : 0,
    onlyCandidates: Boolean(state?.onlyCandidates),
    view: VIEWS_VALIDAS.includes(state?.view) ? state.view : "explorer",
    layout: LAYOUTS_VALIDOS.includes(state?.layout) ? state.layout : "grid",
    sort: SORTS_VALIDOS.includes(state?.sort) ? state.sort : "recent",
  };
}

/**
 * Carrega a lista de buscas favoritas salvas no `localStorage`.
 */
export function carregarBuscasSalvas() {
  if (typeof localStorage === "undefined") return [];
  try {
    const raw = localStorage.getItem(SAVED_SEARCHES_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item) => item && typeof item === "object" && item.id && item.nome)
      .map((item) => ({
        id: String(item.id),
        nome: String(item.nome),
        criadoEm: String(item.criadoEm || ""),
        filtros: capturarFiltrosParaPreset(item.filtros || {}),
      }));
  } catch {
    return [];
  }
}

/**
 * Persiste a lista de buscas favoritas no `localStorage`.
 */
export function salvarBuscasSalvas(lista) {
  if (typeof localStorage === "undefined") return;
  try {
    const segura = Array.isArray(lista) ? lista : [];
    localStorage.setItem(SAVED_SEARCHES_KEY, JSON.stringify(segura));
  } catch {
    // ignora quota excedida ou storage indisponível
  }
}
