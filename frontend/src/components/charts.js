/**
 * Visualizações SVG artesanais e interativas:
 *  1. Radar Temporal (barras clicáveis por mês ou por dia)
 *  2. Constelação Interativa de Conceitos (grafo radial de coocorrências)
 */

import { escapeHtml, normalizar } from "../state/searchEngine.js";

const MESES_CURTOS = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];

export function formatarMesCurto(ym) {
  const [ano, mes] = (ym || "").split("-");
  const idx = Number(mes) - 1;
  if (!ano || idx < 0 || idx > 11) return ym;
  return `${MESES_CURTOS[idx]} ${ano.slice(2)}`;
}

export function formatarMesLongo(ym) {
  const nomes = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
  ];
  const [ano, mes] = (ym || "").split("-");
  const idx = Number(mes) - 1;
  if (!ano || idx < 0 || idx > 11) return ym;
  return `${nomes[idx]} de ${ano}`;
}

/**
 * Gera sequência contínua de meses YYYY-MM entre `inicio` e `fim` (inclusive).
 */
function gerarMesesContinuos(inicioYm, fimYm, maxMeses = 18) {
  const [y1, m1] = inicioYm.split("-").map(Number);
  const [y2, m2] = fimYm.split("-").map(Number);
  const out = [];
  let y = y1;
  let m = m1;
  while (y < y2 || (y === y2 && m <= m2)) {
    out.push(`${y}-${String(m).padStart(2, "0")}`);
    m += 1;
    if (m > 12) {
      m = 1;
      y += 1;
    }
    if (out.length > 240) break;
  }
  return out.slice(-maxMeses);
}

/**
 * Gera sequência contínua de dias YYYY-MM-DD terminando em `fimIso` com `qtd` dias.
 */
function gerarDiasContinuos(fimIso, qtd) {
  const out = [];
  const base = new Date(`${fimIso}T12:00:00Z`);
  for (let i = qtd - 1; i >= 0; i--) {
    const d = new Date(base);
    d.setUTCDate(base.getUTCDate() - i);
    out.push(d.toISOString().slice(0, 10));
  }
  return out;
}

function formatarDiaCurto(iso) {
  const [, m, d] = (iso || "").split("-");
  if (!m || !d) return iso;
  return `${d}/${m}`;
}

/**
 * Monta o Radar Temporal em SVG.
 * - Série contínua sem buracos (meses ou dias com 0 capturas aparecem na linha de base).
 * - Adapta granularidade automaticamente para 7d / 30d (diário) ou histórico longo (mensal).
 * - Eixo Y com escala limpa, trilha clicável por coluna, gradiente vertical e destaque do recorte ativo.
 */
export function renderRadarTemporal(allLinks, state) {
  const comDia = allLinks.filter((l) => l.dia && /^\d{4}-\d{2}-\d{2}$/.test(l.dia));
  if (!comDia.length) {
    return `<div class="filters-empty">Sem datas registradas para o radar temporal.</div>`;
  }

  const datasOrdenadas = comDia.map((l) => l.dia).sort();
  const primeiroDia = datasOrdenadas[0];
  const ultimoDia = datasOrdenadas[datasOrdenadas.length - 1];
  const mesesUnicos = new Set(datasOrdenadas.map((d) => d.slice(0, 7)));

  const forcarDiario = state.timeRange === "7" || state.timeRange === "30";
  const usarMeses = !forcarDiario && mesesUnicos.size >= 3;

  // Calcula intervalo efetivo para destacar barras dentro do recorte
  let effFrom = state.dateFrom || "";
  const effTo = state.dateTo || "";
  if (!effFrom && state.timeRange !== "all") {
    const dias = Number(state.timeRange);
    if (dias > 0) {
      const base = new Date(`${ultimoDia}T12:00:00Z`);
      base.setUTCDate(base.getUTCDate() - (dias - 1));
      effFrom = base.toISOString().slice(0, 10);
    }
  }
  const temFiltroData = Boolean(effFrom || effTo);

  const bucketsMap = new Map();
  for (const l of comDia) {
    const key = usarMeses ? l.dia.slice(0, 7) : l.dia;
    bucketsMap.set(key, (bucketsMap.get(key) || 0) + 1);
  }

  let keys;
  if (usarMeses) {
    keys = gerarMesesContinuos(primeiroDia.slice(0, 7), ultimoDia.slice(0, 7), 18);
  } else {
    const qtdDias = state.timeRange === "7" ? 7 : 30;
    keys = gerarDiasContinuos(ultimoDia, qtdDias);
  }

  const serie = keys.map((k) => {
    const count = bucketsMap.get(k) || 0;
    const from = usarMeses ? `${k}-01` : k;
    const to = usarMeses ? ultimoDiaDoMes(k) : k;
    const selecionado = state.dateFrom === from && state.dateTo === to;
    const noRecorte =
      !temFiltroData ||
      ((!effFrom || to >= effFrom) && (!effTo || from <= effTo));

    return {
      key: k,
      label: usarMeses ? formatarMesCurto(k) : formatarDiaCurto(k),
      fullLabel: usarMeses ? formatarMesLongo(k) : k,
      count,
      from,
      to,
      selecionado,
      noRecorte,
    };
  });

  const maxRaw = Math.max(...serie.map((b) => b.count), 1);
  // Teto arredondado para ticks limpos no eixo Y
  const maxTick = maxRaw <= 4 ? maxRaw : Math.ceil(maxRaw / 2) * 2;
  const midTick = Math.round(maxTick / 2);

  const W = 760;
  const H = 152;
  const padL = 34;
  const padR = 14;
  const padT = 26;
  const padB = 28;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;
  const baseY = padT + innerH;

  const step = innerW / Math.max(serie.length, 1);
  const barW = Math.max(10, Math.min(54, step * 0.56));
  const trackW = Math.max(barW + 8, Math.min(step - 4, barW + 18));

  const ticks = [
    { val: 0, y: baseY, solid: true },
    ...(midTick > 0 && midTick < maxTick ? [{ val: midTick, y: padT + innerH * (1 - midTick / maxTick), solid: false }] : []),
    { val: maxTick, y: padT, solid: false },
  ];

  const gridLines = ticks
    .map((t) => {
      const yStr = t.y.toFixed(1);
      return `
        <line
          class="${t.solid ? "radar-baseline" : "radar-gridline"}"
          x1="${padL}"
          y1="${yStr}"
          x2="${W - padR}"
          y2="${yStr}"
        />
        <text class="radar-axis-y" x="${padL - 8}" y="${(t.y + 3).toFixed(1)}" text-anchor="end">${t.val}</text>
      `;
    })
    .join("");

  const labelStep =
    serie.length <= 10 ? 1 : serie.length <= 18 ? 2 : 5;

  const bars = serie
    .map((b, i) => {
      const cx = padL + i * step + step / 2;
      const x = cx - barW / 2;
      const trackX = cx - trackW / 2;
      const h = b.count > 0 ? Math.max(6, (b.count / maxTick) * innerH) : 0;
      const y = baseY - h;
      const showLabel = i === 0 || i === serie.length - 1 || i % labelStep === 0;
      const showCount = b.count > 0 && (serie.length <= 18 || b.count === maxRaw || b.selecionado);

      const cls = [
        "temporal-bar",
        b.selecionado ? "is-selected" : "",
        !b.noRecorte ? "is-muted" : "",
        b.count === 0 ? "is-zero" : "",
      ]
        .filter(Boolean)
        .join(" ");

      const barRects =
        b.count > 0
          ? `
            <rect
              class="radar-bar-body"
              x="${x.toFixed(1)}"
              y="${y.toFixed(1)}"
              width="${barW.toFixed(1)}"
              height="${h.toFixed(1)}"
              rx="4"
              fill="${b.selecionado ? "url(#radar-grad-selected)" : "url(#radar-grad-primary)"}"
            />
            <rect
              class="radar-bar-cap"
              x="${x.toFixed(1)}"
              y="${y.toFixed(1)}"
              width="${barW.toFixed(1)}"
              height="2.5"
              rx="1.2"
            />
          `
          : `<line class="radar-zero-tick" x1="${(cx - Math.min(8, barW / 3)).toFixed(1)}" y1="${(baseY - 1.5).toFixed(1)}" x2="${(cx + Math.min(8, barW / 3)).toFixed(1)}" y2="${(baseY - 1.5).toFixed(1)}"/>`;

      return `
        <g class="${cls}" data-from="${escapeHtml(b.from)}" data-to="${escapeHtml(b.to)}" role="button" tabindex="0">
          <title>${escapeHtml(b.fullLabel)}: ${b.count} registro(s) — clique para filtrar</title>
          <rect class="radar-bar-track" x="${trackX.toFixed(1)}" y="${padT}" width="${trackW.toFixed(1)}" height="${innerH}" rx="6"/>
          ${barRects}
          ${
            showCount
              ? `<text class="radar-bar-value" x="${cx.toFixed(1)}" y="${(y - 6).toFixed(1)}" text-anchor="middle">${b.count}</text>`
              : ""
          }
          ${
            showLabel
              ? `<text class="radar-axis-x" x="${cx.toFixed(1)}" y="${H - 8}" text-anchor="middle">${escapeHtml(b.label)}</text>`
              : ""
          }
        </g>
      `;
    })
    .join("");

  const modoTexto = usarMeses
    ? `Visão mensal · ${serie.length} meses · pico ${maxRaw}`
    : `Visão diária · ${serie.length} dias · pico ${maxRaw}`;

  return `
    <svg class="temporal-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" aria-label="Histograma interativo de capturas no tempo">
      <defs>
        <linearGradient id="radar-grad-primary" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--accent-primary)" stop-opacity="0.95"/>
          <stop offset="100%" stop-color="var(--accent-primary)" stop-opacity="0.32"/>
        </linearGradient>
        <linearGradient id="radar-grad-selected" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--accent-warm)" stop-opacity="1"/>
          <stop offset="100%" stop-color="var(--accent-warm)" stop-opacity="0.4"/>
        </linearGradient>
      </defs>
      <text class="radar-caption" x="${W - padR}" y="12" text-anchor="end">${escapeHtml(modoTexto)}</text>
      ${gridLines}
      ${bars}
    </svg>
  `;
}

function ultimoDiaDoMes(ym) {
  const [ano, mes] = ym.split("-").map(Number);
  const d = new Date(Date.UTC(ano, mes, 0));
  return d.toISOString().slice(0, 10);
}

/**
 * Motor matemático gravitacional e elástico da Constelação de Conceitos.
 *
 * Física aplicada em cada tick:
 *  1. Elasticidade relacional (Lei de Hooke):
 *       restLength = 168 - 96 * afinidade      (mais relacionados ficam mais próximos)
 *       stiffness  = 0.012 + 0.068 * afinidade^1.6 (mola mais forte para elos próximos)
 *  2. Repulsão de Coulomb + barreira anti-colisão entre todos os pares.
 *  3. Gravidade central proporcional à massa (+ poço gravitacional para conceitos ativos).
 *  4. Amortecimento elástico (damping) que produz rebote suave até o equilíbrio.
 */

const CONSTELLATION_W = 720;
const CONSTELLATION_H = 460;
const CONSTELLATION_MIN_ZOOM = 0.65;
const CONSTELLATION_MAX_ZOOM = 2.6;

// Preserva posições entre re-renders para o grafo reagir organicamente ao clicar num conceito
const cachePosicoesConstelacao = new Map();

export function criarModeloConstelacao(
  conceptsList,
  links,
  activeConcepts = [],
  opts = {}
) {
  const minAffinityRaw = Number(opts?.minAffinity ?? 0);
  const minAffinity = Number.isFinite(minAffinityRaw) ? Math.max(0, minAffinityRaw) : 0;
  const limitRaw = opts?.limit !== undefined ? Number(opts.limit) : 26;
  const maxNodes = Number.isFinite(limitRaw) && limitRaw > 0 ? Math.floor(limitRaw) : 0; // 0 = todos
  const filterNorm = normalizar(opts?.filterText || "");
  const hasFilter = Boolean(filterNorm);

  const listaNormalizada = (conceptsList || []).map((c) => {
    const key = c.key || normalizar(c.nome);
    const nomeNorm = normalizar(c.nome);
    const matchesFilter = Boolean(
      hasFilter && (nomeNorm.includes(filterNorm) || key.includes(filterNorm))
    );
    return {
      ...c,
      key,
      matchesFilter,
    };
  });

  let ordenados = listaNormalizada;
  if (hasFilter) {
    const casam = listaNormalizada.filter((c) => c.matchesFilter);
    const demais = listaNormalizada.filter((c) => !c.matchesFilter);
    ordenados = [...casam, ...demais];
  }
  const top = maxNodes > 0 ? ordenados.slice(0, maxNodes) : ordenados;

  const cx = CONSTELLATION_W / 2;
  const cy = CONSTELLATION_H / 2;
  const activeSet = new Set((activeConcepts || []).map(normalizar));
  const maxTotal = Math.max(...top.map((c) => c.total || 0), 1);
  const denso = top.length > 40;

  const nodes = top.map((c, idx) => {
    const salvo = cachePosicoesConstelacao.get(c.key);
    let x;
    let y;
    if (salvo) {
      x = salvo.x;
      y = salvo.y;
    } else if (idx === 0) {
      x = cx;
      y = cy;
    } else {
      // Espiral áurea determinística como ponto de partida limpo
      const ang = idx * 2.399963229728653;
      const escala = denso ? 30 : 44;
      const raio = (denso ? 32 : 48) + Math.sqrt(idx) * escala;
      x = cx + Math.cos(ang) * Math.min(raio, cx - 42);
      y = cy + Math.sin(ang) * Math.min(raio * 0.78, cy - 38);
    }
    const r = denso
      ? 9 + ((c.total || 0) / maxTotal) * 13
      : 13 + ((c.total || 0) / maxTotal) * 17;
    const mass = 1 + (c.total || 0) * 0.35;
    return {
      ...c,
      x,
      y,
      vx: salvo ? salvo.vx * 0.4 : 0,
      vy: salvo ? salvo.vy * 0.4 : 0,
      r,
      mass,
      active: activeSet.has(c.key),
      matchesFilter: c.matchesFilter,
    };
  });

  const byKey = new Map(nodes.map((n) => [n.key, n]));

  // 1. Coocorrência direta: quantos links compartilham os dois conceitos
  const pairCooc = new Map();
  for (const link of links || []) {
    const unicos = Array.from(new Set((link.conceitos || []).map(normalizar).filter((k) => byKey.has(k))));
    for (let i = 0; i < unicos.length; i++) {
      for (let j = i + 1; j < unicos.length; j++) {
        const pair = unicos[i] < unicos[j] ? `${unicos[i]}|${unicos[j]}` : `${unicos[j]}|${unicos[i]}`;
        pairCooc.set(pair, (pairCooc.get(pair) || 0) + 1);
      }
    }
  }

  const maxCooc = Math.max(...pairCooc.values(), 1);
  const grau = new Map(nodes.map((n) => [n.key, 0]));
  const todasEdges = [];

  for (const [pair, weight] of pairCooc.entries()) {
    const [k1, k2] = pair.split("|");
    const a = byKey.get(k1);
    const b = byKey.get(k2);
    if (!a || !b) continue;

    // Afinidade relacional [0.22..1.0]: combina peso absoluto e cosseno de coocorrência
    const normMax = weight / maxCooc;
    const cosine = weight / Math.sqrt(Math.max(1, (a.total || 1) * (b.total || 1)));
    const afinidade = Math.max(0.22, Math.min(1, normMax * 0.55 + cosine * 0.45));

    // Mais próximos relacionalmente => menor comprimento de repouso e mola muito mais forte
    const restLength = 166 - 94 * afinidade;
    const stiffness = 0.012 + 0.068 * Math.pow(afinidade, 1.6);

    todasEdges.push({
      id: pair,
      source: a,
      target: b,
      weight,
      afinidade,
      restLength,
      stiffness,
      tipo: afinidade >= 0.58 ? "strong" : "medium",
    });
    grau.set(k1, (grau.get(k1) || 0) + 1);
    grau.set(k2, (grau.get(k2) || 0) + 1);
  }

  // 2. Elo suave secundário para nós sem coocorrência direta no top 26 (mesma categoria)
  for (const node of nodes) {
    if ((grau.get(node.key) || 0) > 0 || nodes.length < 2) continue;
    const catsA = new Set(node.categorias || []);
    let melhor = null;
    for (const outro of nodes) {
      if (outro.key === node.key) continue;
      const comum = (outro.categorias || []).some((cat) => catsA.has(cat));
      if (comum && (!melhor || outro.total > melhor.total)) melhor = outro;
    }
    if (!melhor) melhor = nodes[0].key === node.key ? nodes[1] : nodes[0];
    const pair = node.key < melhor.key ? `${node.key}|${melhor.key}` : `${melhor.key}|${node.key}`;
    if (pairCooc.has(pair)) continue;

    todasEdges.push({
      id: pair,
      source: node,
      target: melhor,
      weight: 0.4,
      afinidade: 0.14,
      restLength: 174,
      stiffness: 0.0085,
      tipo: "weak",
    });
    grau.set(node.key, 1);
  }

  // Filtra arestas abaixo da afinidade mínima mantendo todos os nós no palco
  const edges =
    minAffinity > 0
      ? todasEdges.filter((e) => e.afinidade >= minAffinity)
      : todasEdges;

  return {
    width: CONSTELLATION_W,
    height: CONSTELLATION_H,
    cx,
    cy,
    nodes,
    byKey,
    edges,
    activeSet,
    minAffinity,
    hasFilter,
    filterText: opts?.filterText || "",
  };
}

/**
 * Executa um passo matemático de física gravitacional + elasticidade de Hooke.
 * Retorna a energia cinética média do sistema (para saber quando estabilizou).
 */
export function passoFisicaConstelacao(modelo, { draggedKey = null, damping = 0.87 } = {}) {
  const { nodes, edges, cx, cy, width, height } = modelo;
  const n = nodes.length;
  if (!n) return 0;

  const fx = new Float64Array(n);
  const fy = new Float64Array(n);
  const idxMap = new Map();
  for (let i = 0; i < n; i++) idxMap.set(nodes[i].key, i);

  // 1. Repulsão gravitacional inversa (Coulomb) + anti-colisão suave
  for (let i = 0; i < n; i++) {
    const a = nodes[i];
    for (let j = i + 1; j < n; j++) {
      const b = nodes[j];
      let dx = b.x - a.x;
      let dy = b.y - a.y;
      let distSq = dx * dx + dy * dy;
      if (distSq < 1) {
        dx = ((i + 1) * 0.37 - 0.5) * 2;
        dy = ((j + 1) * 0.29 - 0.5) * 2;
        distSq = dx * dx + dy * dy + 1;
      }
      const dist = Math.sqrt(distSq);
      const ux = dx / dist;
      const uy = dy / dist;

      // Repulsão base proporcional aos raios
      const repBase = (2100 + (a.r + b.r) * 32) / (distSq + 110);
      // Barreira extra quando estão próximos demais de se tocar
      const minGap = a.r + b.r + 22;
      const overlap = dist < minGap ? (minGap - dist) * 0.18 : 0;
      const force = repBase + overlap;

      fx[i] -= ux * force;
      fy[i] -= uy * force;
      fx[j] += ux * force;
      fy[j] += uy * force;
    }
  }

  // 2. Elasticidade relacional (Lei de Hooke: F = k * (d - L0))
  for (const edge of edges) {
    const ia = idxMap.get(edge.source.key);
    const ib = idxMap.get(edge.target.key);
    if (ia === undefined || ib === undefined) continue;

    const a = edge.source;
    const b = edge.target;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const dist = Math.sqrt(dx * dx + dy * dy) || 0.001;
    const ux = dx / dist;
    const uy = dy / dist;

    // Arestas conectadas a um nó ativo ou arrastado ganham leve boost elástico
    const boost = a.active || b.active || a.key === draggedKey || b.key === draggedKey ? 1.28 : 1.0;
    const stretch = dist - edge.restLength;
    const springForce = stretch * edge.stiffness * boost;

    fx[ia] += ux * springForce;
    fy[ia] += uy * springForce;
    fx[ib] -= ux * springForce;
    fy[ib] -= uy * springForce;
  }

  // 3. Gravidade central + poço gravitacional para conceitos selecionados
  for (let i = 0; i < n; i++) {
    const node = nodes[i];
    const gFactor = node.active ? 0.024 : 0.0046 * (0.75 + node.mass * 0.22);
    fx[i] += (cx - node.x) * gFactor;
    fy[i] += (cy - node.y) * gFactor;
  }

  // 4. Integração semi-implícita com massa, damping elástico e confinamento suave
  let energia = 0;
  for (let i = 0; i < n; i++) {
    const node = nodes[i];
    if (node.key === draggedKey) {
      node.vx = 0;
      node.vy = 0;
      continue;
    }
    const invMass = 1 / Math.max(0.8, Math.sqrt(node.mass));
    node.vx = (node.vx + fx[i] * invMass) * damping;
    node.vy = (node.vy + fy[i] * invMass) * damping;

    // Limita velocidade máxima para manter o movimento sempre orgânico e estável
    const speed = Math.sqrt(node.vx * node.vx + node.vy * node.vy);
    if (speed > 18) {
      node.vx = (node.vx / speed) * 18;
      node.vy = (node.vy / speed) * 18;
    }

    node.x += node.vx;
    node.y += node.vy;

    // Borda elástica do palco SVG (mantém os rótulos dentro do quadro)
    const padX = node.r + 36;
    const padTop = node.r + 20;
    const padBottom = node.r + 28;
    if (node.x < padX) {
      node.x = padX;
      node.vx *= -0.45;
    } else if (node.x > width - padX) {
      node.x = width - padX;
      node.vx *= -0.45;
    }
    if (node.y < padTop) {
      node.y = padTop;
      node.vy *= -0.45;
    } else if (node.y > height - padBottom) {
      node.y = height - padBottom;
      node.vy *= -0.45;
    }

    energia += node.vx * node.vx + node.vy * node.vy;
  }

  return energia / n;
}

/**
 * Renderiza o HTML inicial da Constelação SVG (já pré-assentada fisicamente).
 * A simulação contínua, o zoom/pan e o arraste elástico são acoplados por `montarConstelacaoGravitacional`.
 */
export function renderConstelacaoConceitos(conceptsList, links, activeConcepts, opts = {}) {
  if (!Array.isArray(conceptsList) || !conceptsList.length) {
    return `<div class="empty-state"><h3>Sem conceitos ainda</h3><p>Os conceitos extraídos aparecerão conectados aqui.</p></div>`;
  }

  const modelo = criarModeloConstelacao(conceptsList, links, activeConcepts, opts);
  if (!modelo.nodes.length) {
    return `<div class="empty-state"><h3>Sem conceitos ainda</h3><p>Os conceitos extraídos aparecerão conectados aqui.</p></div>`;
  }

  // Se ainda não havia posições cacheadas, pré-assenta para já nascer harmonioso
  const jaTinhaCache = modelo.nodes.some((c) => cachePosicoesConstelacao.has(c.key));
  const passosIniciais = jaTinhaCache ? 4 : modelo.nodes.length > 60 ? 22 : 42;
  for (let i = 0; i < passosIniciais; i++) {
    passoFisicaConstelacao(modelo, { damping: 0.84 });
  }

  const { width: W, height: H, cx, cy, nodes, edges, hasFilter } = modelo;

  const orbits = `
    <g class="constellation-orbits" aria-hidden="true">
      <circle cx="${cx}" cy="${cy}" r="88" fill="none" stroke="currentColor" stroke-opacity="0.06" stroke-dasharray="3 6"/>
      <ellipse cx="${cx}" cy="${cy}" rx="180" ry="136" fill="none" stroke="currentColor" stroke-opacity="0.055" stroke-dasharray="4 7"/>
      <ellipse cx="${cx}" cy="${cy}" rx="295" ry="196" fill="none" stroke="currentColor" stroke-opacity="0.04" stroke-dasharray="4 8"/>
    </g>
  `;

  const edgesSvg = edges
    .map((e) => {
      const matchEdge = Boolean(hasFilter && (e.source.matchesFilter || e.target.matchesFilter));
      const highlight = e.source.active || e.target.active || matchEdge;
      const dimmed = Boolean(hasFilter && !matchEdge);
      const cls = [
        "graph-edge",
        `is-${e.tipo}`,
        highlight ? "is-highlighted" : "",
        dimmed ? "is-dimmed" : "",
      ]
        .filter(Boolean)
        .join(" ");
      const strokeW = (0.9 + e.afinidade * 2.8).toFixed(2);
      const opacity = highlight
        ? "0.9"
        : (0.2 + e.afinidade * 0.52).toFixed(2);
      return `<line class="${cls}" data-edge="${escapeHtml(e.id)}" data-source="${escapeHtml(e.source.key)}" data-target="${escapeHtml(e.target.key)}" x1="${e.source.x.toFixed(1)}" y1="${e.source.y.toFixed(1)}" x2="${e.target.x.toFixed(1)}" y2="${e.target.y.toFixed(1)}" stroke-width="${strokeW}" stroke-opacity="${opacity}"><title>${escapeHtml(e.source.nome)} ↔ ${escapeHtml(e.target.nome)} · afinidade ${Math.round(e.afinidade * 100)}%</title></line>`;
    })
    .join("");

  const nodesSvg = nodes
    .map((n) => {
      const cls = [
        "graph-node",
        n.active ? "is-active" : n.temPagina ? "is-wiki" : "is-cand",
        n.matchesFilter ? "is-match" : "",
        hasFilter && !n.matchesFilter ? "is-dimmed" : "",
      ]
        .filter(Boolean)
        .join(" ");
      const label = n.nome.length > 18 ? `${n.nome.slice(0, 17)}…` : n.nome;
      return `
        <g class="${cls}" data-key="${escapeHtml(n.key)}" data-concept="${escapeHtml(n.nome)}" transform="translate(${n.x.toFixed(1)}, ${n.y.toFixed(1)})" role="button" tabindex="0">
          <title>${escapeHtml(n.nome)} · ${n.total} link(s) · ${n.temPagina ? "Página no Wiki" : "Conceito candidato"} · Arraste para testar a elasticidade ou clique para filtrar</title>
          <circle class="node-halo" cx="0" cy="0" r="${(n.r + 6).toFixed(1)}"/>
          <circle class="node-core" cx="0" cy="0" r="${n.r.toFixed(1)}"/>
          <text class="node-count" x="0" y="3.5" text-anchor="middle">${n.total}</text>
          <text class="node-label" x="0" y="${(n.r + 14).toFixed(1)}" text-anchor="middle">${escapeHtml(label)}</text>
        </g>
      `;
    })
    .join("");

  return `
    <svg class="constellation-svg" id="constellation-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" aria-label="Constelação gravitacional e elástica de conceitos">
      ${orbits}
      <g class="constellation-edges">${edgesSvg}</g>
      <g class="constellation-nodes">${nodesSvg}</g>
    </svg>
  `;
}

/**
 * Acopla a física gravitacional em tempo real (requestAnimationFrame),
 * o arraste elástico de nós e zoom/pan nativos via viewBox ao SVG.
 */
export function montarConstelacaoGravitacional(
  svgEl,
  conceptsList,
  links,
  activeConcepts,
  opts = {}
) {
  if (!svgEl) return null;

  const { onSelectConcept, minAffinity = 0, filterText = "", limit = 26 } = opts || {};

  const modelo = criarModeloConstelacao(conceptsList, links, activeConcepts, {
    minAffinity,
    filterText,
    limit,
  });
  const nodeEls = new Map();
  const edgeEls = new Map();

  svgEl.querySelectorAll(".graph-node[data-key]").forEach((g) => {
    nodeEls.set(g.dataset.key, g);
  });
  svgEl.querySelectorAll(".graph-edge[data-edge]").forEach((line) => {
    edgeEls.set(line.dataset.edge, line);
  });

  // Vizinhança por nó para destaque no hover/arraste
  const vizinhos = new Map(modelo.nodes.map((n) => [n.key, new Set([n.key])]));
  for (const e of modelo.edges) {
    vizinhos.get(e.source.key)?.add(e.target.key);
    vizinhos.get(e.target.key)?.add(e.source.key);
  }

  // Câmera nativa via viewBox dinâmico (zero inline styles)
  const cam = {
    x: 0,
    y: 0,
    w: CONSTELLATION_W,
    h: CONSTELLATION_H,
    zoom: 1,
  };

  let rafId = null;
  let destruido = false;
  let draggedKey = null;
  let hoveredKey = null;
  let pointerId = null;
  let dragStart = null;
  let dragMoved = false;
  let lastPointerSvg = null;
  let isPanning = false;
  let panStartClient = null;
  let panStartCam = null;
  let framesAtivos = 90;

  function aplicarCamera() {
    cam.zoom = Math.max(CONSTELLATION_MIN_ZOOM, Math.min(CONSTELLATION_MAX_ZOOM, cam.zoom));
    cam.w = CONSTELLATION_W / cam.zoom;
    cam.h = CONSTELLATION_H / cam.zoom;

    const minX = -CONSTELLATION_W * 0.45;
    const maxX = CONSTELLATION_W * 1.45 - cam.w;
    if (minX <= maxX) {
      cam.x = Math.max(minX, Math.min(maxX, cam.x));
    } else {
      cam.x = (CONSTELLATION_W - cam.w) / 2;
    }

    const minY = -CONSTELLATION_H * 0.45;
    const maxY = CONSTELLATION_H * 1.45 - cam.h;
    if (minY <= maxY) {
      cam.y = Math.max(minY, Math.min(maxY, cam.y));
    } else {
      cam.y = (CONSTELLATION_H - cam.h) / 2;
    }

    svgEl.setAttribute(
      "viewBox",
      `${cam.x.toFixed(2)} ${cam.y.toFixed(2)} ${cam.w.toFixed(2)} ${cam.h.toFixed(2)}`
    );
  }

  function aplicarZoomEm(novoZoom, pivotSvgX, pivotSvgY) {
    const alvoZoom = Math.max(CONSTELLATION_MIN_ZOOM, Math.min(CONSTELLATION_MAX_ZOOM, novoZoom));
    if (Math.abs(alvoZoom - cam.zoom) < 0.0005) return;

    const rx = cam.w > 0 ? (pivotSvgX - cam.x) / cam.w : 0.5;
    const ry = cam.h > 0 ? (pivotSvgY - cam.y) / cam.h : 0.5;
    const newW = CONSTELLATION_W / alvoZoom;
    const newH = CONSTELLATION_H / alvoZoom;

    cam.zoom = alvoZoom;
    cam.w = newW;
    cam.h = newH;
    cam.x = pivotSvgX - rx * newW;
    cam.y = pivotSvgY - ry * newH;
    aplicarCamera();
  }

  function clientToSvg(clientX, clientY) {
    const ctm = svgEl.getScreenCTM();
    if (!ctm) return { x: modelo.cx, y: modelo.cy };
    const pt = svgEl.createSVGPoint();
    pt.x = clientX;
    pt.y = clientY;
    const inv = pt.matrixTransform(ctm.inverse());
    return { x: inv.x, y: inv.y };
  }

  function aplicarDestaqueFoco(focoKey) {
    const setViz = focoKey ? vizinhos.get(focoKey) : null;
    for (const node of modelo.nodes) {
      const g = nodeEls.get(node.key);
      if (!g) continue;
      const ehFoco = focoKey === node.key;
      const ehVizinho = Boolean(setViz && setViz.has(node.key));
      const dimmedPorFiltro = Boolean(!focoKey && modelo.hasFilter && !node.matchesFilter);
      g.classList.toggle("is-hovered", ehFoco);
      g.classList.toggle("is-neighbor", Boolean(focoKey && ehVizinho && !ehFoco));
      g.classList.toggle("is-dimmed", Boolean(focoKey ? !ehVizinho : dimmedPorFiltro));
      g.classList.toggle("is-dragging", draggedKey === node.key);
      g.classList.toggle("is-match", Boolean(node.matchesFilter));
    }

    for (const edge of modelo.edges) {
      const line = edgeEls.get(edge.id);
      if (!line) continue;
      const conectadaFoco = Boolean(
        focoKey && (edge.source.key === focoKey || edge.target.key === focoKey)
      );
      const conectadaMatch = Boolean(
        modelo.hasFilter && (edge.source.matchesFilter || edge.target.matchesFilter)
      );
      const conectadaAtivo = edge.source.active || edge.target.active;
      line.classList.toggle("is-highlighted", conectadaFoco || conectadaAtivo || conectadaMatch);
      line.classList.toggle(
        "is-dimmed",
        Boolean(focoKey ? !conectadaFoco : modelo.hasFilter && !conectadaMatch)
      );
    }
  }

  function sincronizarDom() {
    for (const node of modelo.nodes) {
      const g = nodeEls.get(node.key);
      if (g) {
        g.setAttribute("transform", `translate(${node.x.toFixed(1)}, ${node.y.toFixed(1)})`);
      }
      cachePosicoesConstelacao.set(node.key, {
        x: node.x,
        y: node.y,
        vx: node.vx,
        vy: node.vy,
      });
    }

    for (const edge of modelo.edges) {
      const line = edgeEls.get(edge.id);
      if (!line) continue;
      line.setAttribute("x1", edge.source.x.toFixed(1));
      line.setAttribute("y1", edge.source.y.toFixed(1));
      line.setAttribute("x2", edge.target.x.toFixed(1));
      line.setAttribute("y2", edge.target.y.toFixed(1));

      // Feedback visual de tensão elástica quando a mola estica além do repouso
      const dx = edge.target.x - edge.source.x;
      const dy = edge.target.y - edge.source.y;
      const dist = Math.sqrt(dx * dx + dy * dy);
      const esticada = dist > edge.restLength * 1.24;
      line.classList.toggle("is-stretched", esticada);
    }
  }

  function acordar(frames = 140) {
    framesAtivos = Math.max(framesAtivos, frames);
    if (!rafId && !destruido) {
      rafId = requestAnimationFrame(loop);
    }
  }

  function loop() {
    rafId = null;
    if (destruido) return;

    const energia = passoFisicaConstelacao(modelo, {
      draggedKey,
      damping: draggedKey ? 0.89 : 0.87,
    });
    sincronizarDom();

    framesAtivos -= 1;
    if (draggedKey || energia > 0.015 || framesAtivos > 0) {
      rafId = requestAnimationFrame(loop);
    }
  }

  function onPointerDown(ev) {
    const g = ev.target.closest(".graph-node[data-key]");
    if (!g) {
      // Arraste no fundo vazio do SVG => Pan suave da câmera
      if (ev.pointerType === "mouse" && ev.button !== 0) return;
      ev.preventDefault();
      isPanning = true;
      pointerId = ev.pointerId;
      panStartClient = { x: ev.clientX, y: ev.clientY };
      panStartCam = { x: cam.x, y: cam.y };
      svgEl.classList.add("is-grabbing", "is-panning");
      if (svgEl.setPointerCapture) {
        try {
          svgEl.setPointerCapture(ev.pointerId);
        } catch {
          // fallback sem pointer capture
        }
      }
      return;
    }

    const key = g.dataset.key;
    const node = modelo.byKey.get(key);
    if (!node) return;

    ev.preventDefault();
    draggedKey = key;
    pointerId = ev.pointerId;
    dragStart = { x: ev.clientX, y: ev.clientY };
    dragMoved = false;
    lastPointerSvg = clientToSvg(ev.clientX, ev.clientY);

    svgEl.classList.add("is-grabbing");
    if (svgEl.setPointerCapture) {
      try {
        svgEl.setPointerCapture(ev.pointerId);
      } catch {
        // fallback sem pointer capture
      }
    }
    aplicarDestaqueFoco(key);
    acordar(180);
  }

  function onPointerMove(ev) {
    if (isPanning && panStartClient && panStartCam) {
      const rect = svgEl.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        const scale = Math.max(cam.w / rect.width, cam.h / rect.height);
        const dx = (ev.clientX - panStartClient.x) * scale;
        const dy = (ev.clientY - panStartClient.y) * scale;
        cam.x = panStartCam.x - dx;
        cam.y = panStartCam.y - dy;
        aplicarCamera();
      }
      return;
    }

    if (!draggedKey) {
      const g = ev.target.closest(".graph-node[data-key]");
      const novoHover = g ? g.dataset.key : null;
      if (novoHover !== hoveredKey) {
        hoveredKey = novoHover;
        aplicarDestaqueFoco(hoveredKey);
      }
      return;
    }

    const distClick = Math.hypot(ev.clientX - dragStart.x, ev.clientY - dragStart.y);
    if (distClick >= 6) dragMoved = true;

    const node = modelo.byKey.get(draggedKey);
    if (!node) return;

    const pos = clientToSvg(ev.clientX, ev.clientY);
    const padX = node.r + 28;
    const padY = node.r + 22;
    const clampedX = Math.max(padX, Math.min(modelo.width - padX, pos.x));
    const clampedY = Math.max(padY, Math.min(modelo.height - padY, pos.y));

    // Velocidade instantânea do arraste para um rebote elástico natural ao soltar
    if (lastPointerSvg) {
      node.vx = (clampedX - lastPointerSvg.x) * 0.45;
      node.vy = (clampedY - lastPointerSvg.y) * 0.45;
    }
    node.x = clampedX;
    node.y = clampedY;
    lastPointerSvg = { x: clampedX, y: clampedY };
    acordar(160);
  }

  function finalizarArraste(ev) {
    if (isPanning) {
      if (pointerId !== null && svgEl.releasePointerCapture) {
        try {
          svgEl.releasePointerCapture(pointerId);
        } catch {
          // ignora se já solto
        }
      }
      isPanning = false;
      pointerId = null;
      panStartClient = null;
      panStartCam = null;
      svgEl.classList.remove("is-grabbing", "is-panning");
      return;
    }

    if (!draggedKey) return;
    const keySolto = draggedKey;
    const foiClique = !dragMoved;
    const node = modelo.byKey.get(keySolto);

    if (pointerId !== null && svgEl.releasePointerCapture) {
      try {
        svgEl.releasePointerCapture(pointerId);
      } catch {
        // ignora se já solto
      }
    }

    draggedKey = null;
    pointerId = null;
    svgEl.classList.remove("is-grabbing");

    if (foiClique && node && onSelectConcept) {
      onSelectConcept(node.nome);
    } else {
      aplicarDestaqueFoco(hoveredKey);
      acordar(180);
    }
    if (ev && ev.type === "pointercancel") {
      aplicarDestaqueFoco(null);
    }
  }

  function onWheel(ev) {
    ev.preventDefault();
    const pos = clientToSvg(ev.clientX, ev.clientY);
    const fator = Math.max(0.84, Math.min(1.18, Math.exp(-ev.deltaY * 0.0014)));
    aplicarZoomEm(cam.zoom * fator, pos.x, pos.y);
  }

  function onPointerLeave() {
    if (!draggedKey && !isPanning && hoveredKey !== null) {
      hoveredKey = null;
      aplicarDestaqueFoco(null);
    }
  }

  function onKeyDown(ev) {
    if (ev.key !== "Enter" && ev.key !== " ") return;
    const g = ev.target.closest(".graph-node[data-concept]");
    if (!g || !onSelectConcept) return;
    ev.preventDefault();
    onSelectConcept(g.dataset.concept);
  }

  svgEl.addEventListener("pointerdown", onPointerDown);
  svgEl.addEventListener("pointermove", onPointerMove);
  svgEl.addEventListener("pointerup", finalizarArraste);
  svgEl.addEventListener("pointercancel", finalizarArraste);
  svgEl.addEventListener("pointerleave", onPointerLeave);
  svgEl.addEventListener("wheel", onWheel, { passive: false });
  svgEl.addEventListener("keydown", onKeyDown);

  aplicarCamera();
  aplicarDestaqueFoco(null);
  sincronizarDom();
  acordar(120);

  return {
    pulsar() {
      // Perturbação radial suave para assistir as molas e a gravidade reorganizarem o grafo
      for (let i = 0; i < modelo.nodes.length; i++) {
        const node = modelo.nodes[i];
        const ang = (i / Math.max(1, modelo.nodes.length)) * Math.PI * 2 + Math.random() * 0.6;
        const kick = 5.5 + Math.random() * 4.5;
        node.vx += Math.cos(ang) * kick;
        node.vy += Math.sin(ang) * kick;
      }
      acordar(200);
    },
    zoomIn() {
      aplicarZoomEm(cam.zoom * 1.22, cam.x + cam.w / 2, cam.y + cam.h / 2);
    },
    zoomOut() {
      aplicarZoomEm(cam.zoom / 1.22, cam.x + cam.w / 2, cam.y + cam.h / 2);
    },
    resetCamera() {
      cam.x = 0;
      cam.y = 0;
      cam.w = CONSTELLATION_W;
      cam.h = CONSTELLATION_H;
      cam.zoom = 1;
      aplicarCamera();
    },
    destruir() {
      destruido = true;
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      svgEl.removeEventListener("pointerdown", onPointerDown);
      svgEl.removeEventListener("pointermove", onPointerMove);
      svgEl.removeEventListener("pointerup", finalizarArraste);
      svgEl.removeEventListener("pointercancel", finalizarArraste);
      svgEl.removeEventListener("pointerleave", onPointerLeave);
      svgEl.removeEventListener("wheel", onWheel);
      svgEl.removeEventListener("keydown", onKeyDown);
    },
  };
}
