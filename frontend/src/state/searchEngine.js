/**
 * Motor de busca instantânea + parser de operadores da Omnibox + highlight seguro contra XSS.
 *
 * Operadores aceitos na barra de busca:
 *   cat:<categoria>      (ou categoria:)
 *   area:<area>          (ex.: area:ia ou area:area/ia)
 *   triagem:<estado>     (ou t:)
 *   dom:<dominio>        (ou dominio:)
 *   conceito:<termo>     (ou c:)
 *   de:<AAAA-MM-DD>      (data inicial)
 *   ate:<AAAA-MM-DD>     (data final)
 *   nota:<1-5>           (avaliação mínima)
 */

export function escapeHtml(valor) {
  return String(valor ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function normalizar(texto) {
  return String(texto || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

export function parseQuery(rawQuery) {
  const tokens = [];
  const regex = /(\w+):"([^"]+)"|(\w+):(\S+)|"([^"]+)"|(\S+)/g;
  const ops = {
    categories: [],
    areas: [],
    triagens: [],
    domains: [],
    concepts: [],
    dateFrom: "",
    dateTo: "",
    minRating: 0,
    terms: [],
  };

  let match;
  while ((match = regex.exec(rawQuery || "")) !== null) {
    const key = normalizar(match[1] || match[3] || "");
    const val = (match[2] || match[4] || "").trim();
    const free = (match[5] || match[6] || "").trim();

    if (key && val) {
      const nv = normalizar(val);
      if (key === "cat" || key === "categoria") ops.categories.push(nv);
      else if (key === "area" || key === "a") ops.areas.push(nv.startsWith("area/") ? nv : `area/${nv}`);
      else if (key === "triagem" || key === "t" || key === "status") ops.triagens.push(nv);
      else if (key === "dom" || key === "dominio" || key === "site") ops.domains.push(nv);
      else if (key === "conceito" || key === "c" || key === "tag") ops.concepts.push(nv);
      else if (key === "de" || key === "from" || key === "desde") ops.dateFrom = val;
      else if (key === "ate" || key === "to") ops.dateTo = val;
      else if (key === "nota" || key === "rating") ops.minRating = Math.max(ops.minRating, Number(val) || 0);
      else ops.terms.push(normalizar(`${key}:${val}`));
      tokens.push({ key, val });
    } else if (free) {
      ops.terms.push(normalizar(free));
    }
  }

  return ops;
}

export function prepararLink(link) {
  const conceitos = Array.isArray(link.conceitos) ? link.conceitos : [];
  const semPagina = new Set(Array.isArray(link.sem_pagina) ? link.sem_pagina : []);
  const minhasNotas = typeof link.minhas_notas === "string" ? link.minhas_notas : "";
  const blob = normalizar(
    [
      link.titulo,
      link.resumo,
      link.porque_importa,
      minhasNotas,
      link.url,
      link.dominio,
      link.autor,
      link.dia,
      link.semana,
      link.categoria,
      link.area,
      conceitos.join(" "),
    ].join(" ")
  );
  return {
    ...link,
    minhas_notas: minhasNotas,
    triagem: link.triagem || "inbox",
    categoria: link.categoria || "outro",
    conceitos,
    sem_pagina: Array.from(semPagina),
    _semPaginaSet: semPagina,
    _blob: blob,
    _conceitosNorm: conceitos.map(normalizar),
    _dominioNorm: normalizar(link.dominio),
    _tituloNorm: normalizar(link.titulo),
  };
}

export function filtrarLinks(links, state) {
  const q = parseQuery(state.query);
  const hojeRef = maxDateOf(links) || new Date().toISOString().slice(0, 10);

  let effectiveFrom = state.dateFrom || q.dateFrom || "";
  const effectiveTo = state.dateTo || q.dateTo || "";

  if (!effectiveFrom && state.timeRange !== "all") {
    const dias = Number(state.timeRange);
    if (dias > 0) {
      const base = new Date(`${hojeRef}T12:00:00Z`);
      base.setUTCDate(base.getUTCDate() - (dias - 1));
      effectiveFrom = base.toISOString().slice(0, 10);
    }
  }

  const cats = new Set([...state.categories, ...q.categories]);
  const areas = new Set([...state.areas, ...q.areas]);
  const triagens = new Set([...state.triagens, ...q.triagens]);
  const concepts = new Set([...state.concepts.map(normalizar), ...q.concepts]);
  const domains = [...(state.domain ? [normalizar(state.domain)] : []), ...q.domains];
  const minRating = Math.max(state.minRating || 0, q.minRating || 0);

  const filtrados = links.filter((item) => {
    if (cats.size && !cats.has(normalizar(item.categoria))) return false;
    if (areas.size && !areas.has(normalizar(item.area))) return false;
    if (triagens.size && !triagens.has(normalizar(item.triagem))) return false;

    if (domains.length) {
      const okDom = domains.some((d) => item._dominioNorm.includes(d));
      if (!okDom) return false;
    }

    if (concepts.size) {
      for (const c of concepts) {
        const hit = item._conceitosNorm.some((ic) => ic === c || ic.includes(c));
        if (!hit) return false;
      }
    }

    if (state.onlyCandidates && item.sem_pagina.length === 0) return false;
    if (minRating > 0 && (item.nota == null || item.nota < minRating)) return false;

    if (effectiveFrom && item.dia && item.dia < effectiveFrom) return false;
    if (effectiveTo && item.dia && item.dia > effectiveTo) return false;

    if (q.terms.length) {
      for (const term of q.terms) {
        if (!item._blob.includes(term)) return false;
      }
    }
    return true;
  });

  return ordenarLinks(filtrados, state.sort);
}

export function ordenarLinks(links, sort) {
  const copia = [...links];
  if (sort === "oldest") {
    copia.sort((a, b) => (a.dia || "").localeCompare(b.dia || "") || a.titulo.localeCompare(b.titulo));
  } else if (sort === "rating") {
    copia.sort((a, b) => (b.nota ?? -1) - (a.nota ?? -1) || (b.dia || "").localeCompare(a.dia || ""));
  } else if (sort === "title") {
    copia.sort((a, b) => a.titulo.localeCompare(b.titulo, "pt-BR"));
  } else if (sort === "domain") {
    copia.sort((a, b) => (a.dominio || "").localeCompare(b.dominio || "") || (b.dia || "").localeCompare(a.dia || ""));
  } else {
    copia.sort((a, b) => (b.dia || "").localeCompare(a.dia || "") || a.titulo.localeCompare(b.titulo));
  }
  return copia;
}

export function maxDateOf(links) {
  let max = "";
  for (const l of links) {
    if (l.dia && l.dia > max) max = l.dia;
  }
  return max;
}

/**
 * Destaca termos livres da consulta em um texto já escapado de forma segura contra XSS.
 */
export function highlightText(texto, rawQuery) {
  const seguro = escapeHtml(texto);
  const { terms } = parseQuery(rawQuery);
  if (!terms.length || !seguro) return seguro;

  const validos = terms.filter((t) => t.length >= 2).slice(0, 5);
  if (!validos.length) return seguro;

  // Destaque preservando acentos: mapeia posição no texto normalizado
  const normTexto = normalizar(seguro);
  if (normTexto.length !== seguro.length) {
    // Fallback direto case-insensitive se o tamanho divergir por entidades HTML
    const pattern = validos.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
    return seguro.replace(new RegExp(`(${pattern})`, "gi"), "<mark>$1</mark>");
  }

  const intervalos = [];
  for (const termo of validos) {
    let idx = normTexto.indexOf(termo);
    while (idx !== -1) {
      intervalos.push([idx, idx + termo.length]);
      idx = normTexto.indexOf(termo, idx + termo.length);
    }
  }
  if (!intervalos.length) return seguro;

  intervalos.sort((a, b) => a[0] - b[0]);
  const mesclados = [intervalos[0]];
  for (let i = 1; i < intervalos.length; i++) {
    const prev = mesclados[mesclados.length - 1];
    if (intervalos[i][0] <= prev[1]) {
      prev[1] = Math.max(prev[1], intervalos[i][1]);
    } else {
      mesclados.push(intervalos[i]);
    }
  }

  let out = "";
  let pos = 0;
  for (const [ini, fim] of mesclados) {
    out += seguro.slice(pos, ini) + "<mark>" + seguro.slice(ini, fim) + "</mark>";
    pos = fim;
  }
  out += seguro.slice(pos);
  return out;
}

/**
 * Encontra links relacionados no acervo por similaridade determinística
 * (conceitos em comum, categoria, área e domínio).
 */
export function encontrarRelacionados(link, allLinks, limite = 5) {
  if (!link || !Array.isArray(allLinks) || !allLinks.length) return [];

  const baseConceitos = new Map();
  const conceitosBase = Array.isArray(link.conceitos) ? link.conceitos : [];
  for (const c of conceitosBase) {
    const norm = normalizar(c);
    if (norm && !baseConceitos.has(norm)) baseConceitos.set(norm, c);
  }

  const baseCat = normalizar(link.categoria);
  const baseArea = normalizar(link.area);
  const baseDom = normalizar(link.dominio);

  const resultados = [];

  for (const item of allLinks) {
    if (!item || item.nome === link.nome) continue;

    let score = 0;
    const motivos = [];
    const vistos = new Set();

    const itemConceitos = Array.isArray(item.conceitos) ? item.conceitos : [];
    for (const c of itemConceitos) {
      const norm = normalizar(c);
      if (norm && baseConceitos.has(norm) && !vistos.has(norm)) {
        vistos.add(norm);
        score += 3.0;
        motivos.push(`Conceito: ${baseConceitos.get(norm)}`);
      }
    }

    const itemCat = normalizar(item.categoria);
    if (baseCat && itemCat && baseCat === itemCat) {
      score += 1.5;
      motivos.push(`Mesma categoria (${item.categoria})`);
    }

    const itemArea = normalizar(item.area);
    if (baseArea && itemArea && baseArea === itemArea) {
      score += 1.0;
      motivos.push(`Mesma área (${item.area})`);
    }

    const itemDom = normalizar(item.dominio);
    if (baseDom && itemDom && baseDom === itemDom) {
      score += 1.2;
      motivos.push(`Mesmo domínio (${item.dominio})`);
    }

    if (score >= 1.5) {
      resultados.push({
        link: item,
        score: Math.round(score * 10) / 10,
        motivos,
      });
    }
  }

  resultados.sort(
    (a, b) =>
      b.score - a.score ||
      (b.link.nota ?? 0) - (a.link.nota ?? 0) ||
      (b.link.dia || "").localeCompare(a.link.dia || "")
  );

  return resultados.slice(0, Math.max(0, Number(limite) || 0));
}

function hashString32(str) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function mulberry32(seedInt) {
  let a = seedInt >>> 0;
  return function next() {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function embaralharDeterministico(lista, rng) {
  const copia = [...lista];
  for (let i = copia.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [copia[i], copia[j]] = [copia[j], copia[i]];
  }
  return copia;
}

function diferencaEmDias(dataMaisRecente, dataAntiga) {
  if (!dataMaisRecente || !dataAntiga) return NaN;
  const t1 = Date.parse(`${dataMaisRecente}T12:00:00Z`);
  const t2 = Date.parse(`${dataAntiga}T12:00:00Z`);
  if (Number.isNaN(t1) || Number.isNaN(t2)) return NaN;
  return Math.round((t1 - t2) / 86400000);
}

/**
 * Replica no cliente a lógica determinística de `dlb/ressurgir.py` para o modo demo.
 * Filtra links não descartados com idade mínima em dias, prioriza itens com
 * `porque_importa` e embaralha deterministicamente via mulberry32.
 */
export function sortearRedescobrirLocal(allLinks, { dias = 30, n = 5, seed = "" } = {}) {
  const lista = Array.isArray(allLinks) ? allLinks : [];
  const hoje = maxDateOf(lista) || new Date().toISOString().slice(0, 10);
  const diasNum = Number.isFinite(Number(dias)) ? Math.max(0, Number(dias)) : 30;
  const nNum = Number.isFinite(Number(n)) ? Math.max(0, Number(n)) : 5;
  const seedFinal = seed ? String(seed) : "demo";

  const candidatos = [];
  for (const item of lista) {
    if (!item || item.triagem === "descartado") continue;
    const idade = diferencaEmDias(hoje, item.dia);
    if (Number.isNaN(idade) || idade < diasNum) continue;
    candidatos.push({ item, idade_dias: idade });
  }

  const comPorque = candidatos.filter(({ item }) => Boolean(String(item.porque_importa || "").trim()));
  const semPorque = candidatos.filter(({ item }) => !String(item.porque_importa || "").trim());

  const rng = mulberry32(hashString32(`${hoje}|${seedFinal}`));
  const ordenados = [
    ...embaralharDeterministico(comPorque, rng),
    ...embaralharDeterministico(semPorque, rng),
  ];

  const escolhidos = ordenados.slice(0, nNum);

  return {
    hoje,
    dias: diasNum,
    seed: seedFinal,
    elegiveis: candidatos.length,
    itens: escolhidos.map(({ item, idade_dias }) => ({ ...item, idade_dias })),
  };
}
