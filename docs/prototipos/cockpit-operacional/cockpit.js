/* Motor interativo do protótipo gráfico do Cockpit Operacional (/)
 * Zero dependências externas · Zero atributos inline · SVGs compatíveis com dlb/svg.py
 */
(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var estado = {
    view: "depois",
    cenarioId: "saudavel",
    tema: "dark",
    inspecionar: false,
    dados: window.DLB_DEMO.clonarCenario("saudavel"),
    t0: Date.now(),
    sseEventos: 0,
    reloadsEvitados: 0
  };

  function el(tag, attrs, texto) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (attrs[k] !== null && attrs[k] !== undefined) {
          node.setAttribute(k, String(attrs[k]));
        }
      });
    }
    if (texto !== undefined && texto !== null) {
      node.textContent = String(texto);
    }
    return node;
  }

  function svgEl(tag, attrs, texto) {
    var node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (attrs[k] !== null && attrs[k] !== undefined) {
          node.setAttribute(k, String(attrs[k]));
        }
      });
    }
    if (texto !== undefined && texto !== null) {
      node.textContent = String(texto);
    }
    return node;
  }

  function humano(seg) {
    if (seg < 90) return Math.round(seg) + " s";
    if (seg < 5400) return Math.floor(seg / 60) + " min";
    if (seg < 172800) return (seg / 3600).toFixed(1) + " h";
    return Math.floor(seg / 86400) + " d";
  }

  function fmtNum(n) {
    return Number(n).toLocaleString("pt-BR");
  }

  function limpar(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  /* ============================================================ SVGs (dlb/svg.py)
   * Invariantes preservados:
   * - colunas: exatamente N <rect>, largura <= 24, vão = 2, zero stroke=, <=2 .viz-val
   * - gridlines usam <line class="viz-grade"> (nunca <rect>, nunca stroke inline)
   * - empilhada: 4 segmentos ordinais, vão = 2, height = 22
   * - faixa_status: 24 células, vão = 2, sem bordas, <title> em cada célula
   */

  function criarGradiente(svg, id, corTopo, corBase, horizontal) {
    var defs = svgEl("defs");
    var grad = svgEl("linearGradient", {
      id: id,
      x1: "0%",
      y1: "0%",
      x2: horizontal ? "100%" : "0%",
      y2: horizontal ? "0%" : "100%"
    });
    grad.appendChild(svgEl("stop", { offset: "0%", "stop-color": corTopo }));
    grad.appendChild(svgEl("stop", { offset: "100%", "stop-color": corBase }));
    defs.appendChild(grad);
    svg.appendChild(defs);
  }

  function svgColunas(serie, idPrefixo, refinado) {
    var n = serie.length;
    var vao = 2;
    var passo = 18;
    var largBarra = Math.min(24, passo - vao);
    var padTop = 18;
    var padBot = 20;
    var altGraf = 104;
    var largura = n * passo - vao;
    var altura = padTop + altGraf + padBot;
    var maxVal = Math.max.apply(null, serie.map(function (d) { return d.valor; }).concat([1]));
    var idxMax = 0;
    serie.forEach(function (d, i) { if (d.valor > serie[idxMax].valor) idxMax = i; });

    var svg = svgEl("svg", {
      class: "viz",
      viewBox: "0 0 " + largura + " " + altura,
      role: "img",
      "aria-labelledby": idPrefixo + "-title"
    });
    svg.appendChild(svgEl("title", { id: idPrefixo + "-title" }, "Ritmo de captura nos últimos 30 dias"));

    if (refinado) {
      criarGradiente(svg, idPrefixo + "-grad", "var(--series-nominal-top)", "var(--series-nominal-bot)", false);
      // 2 gridlines discretas usando <line> (nunca <rect>!)
      [0.33, 0.66].forEach(function (f) {
        var y = Math.round(padTop + altGraf * f);
        svg.appendChild(svgEl("line", { x1: 0, y1: y, x2: largura, y2: y, class: "viz-grade" }));
      });
    }

    // Linha de base
    svg.appendChild(svgEl("line", {
      x1: 0, y1: padTop + altGraf, x2: largura, y2: padTop + altGraf, class: "viz-eixo"
    }));

    serie.forEach(function (item, i) {
      var h = item.valor > 0 ? Math.max(3, Math.round((item.valor / maxVal) * altGraf)) : 2;
      var x = i * passo;
      var y = padTop + altGraf - h;
      var ultimo = i === n - 1;
      var cls = "viz-mark viz-barra" + (ultimo ? " viz-barra-viva" : "");
      var rectAttrs = {
        x: x,
        y: y,
        width: largBarra,
        height: h,
        rx: refinado ? 3 : 2,
        class: cls,
        fill: refinado ? "url(#" + idPrefixo + "-grad)" : "var(--a-serie)"
      };
      var r = svgEl("rect", rectAttrs);
      r.appendChild(svgEl("title", null, item.rotulo + " (" + item.iso + "): " + item.valor + " nota(s)"));
      svg.appendChild(r);

      if (i === idxMax || (ultimo && idxMax !== n - 1)) {
        svg.appendChild(svgEl("text", {
          x: x + Math.round(largBarra / 2),
          y: Math.max(11, y - 5),
          "text-anchor": "middle",
          class: "viz-val"
        }, String(item.valor)));
      }
    });

    // Rótulos seletivos no eixo X (primeiro, meio, hoje)
    [0, Math.floor(n / 2), n - 1].forEach(function (idx) {
      var x = idx * passo + Math.round(largBarra / 2);
      var anchor = idx === 0 ? "start" : (idx === n - 1 ? "end" : "middle");
      svg.appendChild(svgEl("text", {
        x: idx === 0 ? 0 : (idx === n - 1 ? largura : x),
        y: altura - 4,
        "text-anchor": anchor,
        class: "viz-rot"
      }, idx === n - 1 ? "hoje" : serie[idx].rotulo));
    });

    return svg;
  }

  function svgEmpilhada(triagem, idPrefixo) {
    var total = triagem.reduce(function (s, t) { return s + t.valor; }, 0) || 1;
    var larg = 400;
    var vao = 2;
    var alt = 22;
    var svg = svgEl("svg", {
      class: "viz",
      viewBox: "0 0 " + larg + " " + alt,
      role: "img",
      "aria-labelledby": idPrefixo + "-title"
    });
    svg.appendChild(svgEl("title", { id: idPrefixo + "-title" }, "Distribuição ordinal da triagem do acervo"));

    var disponivel = larg - vao * (triagem.length - 1);
    var x = 0;
    triagem.forEach(function (item, idx) {
      var w = idx === triagem.length - 1
        ? Math.max(4, larg - x)
        : Math.max(4, Math.round((item.valor / total) * disponivel));
      var pct = Math.round((item.valor / total) * 100);
      var rect = svgEl("rect", {
        x: x,
        y: 0,
        width: w,
        height: alt,
        rx: 4,
        class: "viz-mark viz-ord-" + (idx + 1)
      });
      rect.appendChild(svgEl("title", null, item.rotulo + ": " + fmtNum(item.valor) + " (" + pct + "%)"));
      svg.appendChild(rect);
      x += w + vao;
    });

    return svg;
  }

  function svgMedidor(triados, total, idPrefixo) {
    var larg = 200;
    var alt = 8;
    var frac = total > 0 ? Math.min(1, triados / total) : 0;
    var w = Math.max(2, Math.round(larg * frac));
    var svg = svgEl("svg", {
      class: "viz",
      viewBox: "0 0 " + larg + " " + alt,
      role: "img",
      "aria-labelledby": idPrefixo + "-title"
    });
    svg.appendChild(svgEl("title", { id: idPrefixo + "-title" }, Math.round(frac * 100) + "% do acervo triado"));
    criarGradiente(svg, idPrefixo + "-mgrad", "var(--series-nominal-bot)", "var(--series-nominal-top)", true);
    svg.appendChild(svgEl("rect", { x: 0, y: 0, width: larg, height: alt, rx: 4, class: "viz-trilho" }));
    svg.appendChild(svgEl("rect", { x: 0, y: 0, width: w, height: alt, rx: 4, fill: "url(#" + idPrefixo + "-mgrad)" }));
    return svg;
  }

  function svgBarras(itens, idPrefixo, refinado) {
    var rotW = 104;
    var barMax = 186;
    var valW = 46;
    var larg = rotW + barMax + valW;
    var linhaH = 24;
    var barH = 14;
    var alt = itens.length * linhaH;
    var maxVal = Math.max.apply(null, itens.map(function (d) { return d.valor; }).concat([1]));

    var svg = svgEl("svg", {
      class: "viz",
      viewBox: "0 0 " + larg + " " + alt,
      role: "img",
      "aria-labelledby": idPrefixo + "-title"
    });
    svg.appendChild(svgEl("title", { id: idPrefixo + "-title" }, "Ranking nominal " + idPrefixo));
    if (refinado) {
      criarGradiente(svg, idPrefixo + "-bgrad", "var(--series-nominal-bot)", "var(--series-nominal-top)", true);
    }

    itens.forEach(function (item, i) {
      var y = i * linhaH;
      var w = Math.max(4, Math.round((item.valor / maxVal) * barMax));
      var g = svgEl("g", { class: "viz-mark" });
      g.appendChild(svgEl("title", null, item.nome + ": " + fmtNum(item.valor) + " notas"));
      g.appendChild(svgEl("text", { x: 0, y: y + 14, class: "viz-rot-cat" }, item.nome));
      g.appendChild(svgEl("rect", {
        x: rotW,
        y: y + 4,
        width: w,
        height: barH,
        rx: refinado ? 4 : 2,
        fill: refinado ? "url(#" + idPrefixo + "-bgrad)" : "var(--a-serie)"
      }));
      g.appendChild(svgEl("text", {
        x: rotW + w + 7,
        y: y + 14,
        class: "viz-val"
      }, fmtNum(item.valor)));
      svg.appendChild(g);
    });

    return svg;
  }

  function svgFaixaStatus(execucoes, idPrefixo) {
    var n = execucoes.length;
    var vao = 2;
    var celW = 22;
    var alt = 22;
    var larg = n * (celW + vao) - vao;
    var svg = svgEl("svg", {
      class: "viz",
      viewBox: "0 0 " + larg + " " + alt,
      role: "img",
      "aria-labelledby": idPrefixo + "-title"
    });
    svg.appendChild(svgEl("title", { id: idPrefixo + "-title" }, "Últimas 24 execuções do pipeline"));

    execucoes.forEach(function (ex, i) {
      var x = i * (celW + vao);
      var r = svgEl("rect", {
        x: x,
        y: 0,
        width: celW,
        height: alt,
        rx: 4,
        class: "viz-mark viz-st-" + ex.estado
      });
      r.appendChild(svgEl("title", null,
        "#" + ex.id + " · " + ex.comando + " · " + ex.estado.toUpperCase() +
        " · " + ex.hora + " (" + ex.duracao_s + " s) — " + ex.detalhe
      ));
      svg.appendChild(r);
    });

    return svg;
  }

  /* ================================================= RENDER: NOVO COCKPIT */
  function montarLegenda(itens, prefixoChip, total) {
    var ul = el("ul", { class: "viz-legenda" });
    itens.forEach(function (it, idx) {
      var li = el("li");
      var chipClass = prefixoChip === "ord"
        ? "viz-chip viz-ord-" + (idx + 1)
        : "viz-chip viz-st-" + it.estado;
      li.appendChild(el("span", { class: chipClass }));
      li.appendChild(document.createTextNode(it.rotulo + " "));
      li.appendChild(el("strong", null, fmtNum(it.valor)));
      if (total) {
        li.appendChild(document.createTextNode(" (" + Math.round((it.valor / total) * 100) + "%)"));
      }
      ul.appendChild(li);
    });
    return ul;
  }

  function renderDepois() {
    var root = document.getElementById("mount-depois");
    limpar(root);
    var d = estado.dados;
    var triados = d.total - d.triagem[0].valor;
    var pctTriado = d.total > 0 ? Math.round((triados / d.total) * 100) : 0;

    // 1. Topbar unificada
    var topbar = el("header", { class: "cockpit-topbar" });
    var brand = el("div", { class: "brand-lockup" });
    brand.appendChild(el("span", { class: "brand-dot" }));
    brand.appendChild(document.createTextNode("LINKBRAIN "));
    brand.appendChild(el("span", { class: "brand-sub" }, "/ OPERAÇÕES"));
    topbar.appendChild(brand);

    var nav = el("nav", { class: "cockpit-nav", "aria-label": "Navegação principal" });
    ["Painel", "Estado", "Execuções", "Agenda", "Acervo", "Chat", "Configuração"].forEach(function (item, idx) {
      nav.appendChild(el("a", { href: "#demo", class: idx === 0 ? "ativo" : "" }, item));
    });
    topbar.appendChild(nav);

    var right = el("div", { class: "topbar-right" });
    right.appendChild(el("span", { class: "vault-pill" }, d.vault));
    right.appendChild(el("a", { href: "#observatorio", class: "app-cta" }, "Observatório /app/ ↗"));
    topbar.appendChild(right);
    root.appendChild(topbar);

    // 2. Faixa de saúde em tempo real
    var ribbon = el("div", {
      class: "health-ribbon",
      "data-regiao": "saude-faixa",
      "data-trigger": "hb, lock"
    });
    var vivo = el("span", { class: "vivo-badge" });
    vivo.appendChild(el("span", { class: "vivo-pulso" }));
    vivo.appendChild(document.createTextNode("AO VIVO"));
    ribbon.appendChild(vivo);

    ribbon.appendChild(el("span", { class: "status-chip " + d.statusGeral.classe }, "● " + d.statusGeral.rotulo));

    var mSync = el("span", { class: "health-metric" }, "Agendador ");
    mSync.appendChild(el("strong", { "data-vivo": "hb-sync" }, humano(d.hbSyncSeg)));
    ribbon.appendChild(mSync);

    var mResp = el("span", { class: "health-metric" }, "Responder ");
    mResp.appendChild(el("strong", { "data-vivo": "hb-resp" }, humano(d.hbRespSeg)));
    ribbon.appendChild(mResp);

    var mProx = el("span", { class: "health-metric" }, "Próximo ciclo ");
    mProx.appendChild(el("strong", { "data-vivo": "proximo" }, d.proximoHora + " · em " + d.proximoMin + " min"));
    ribbon.appendChild(mProx);

    if (d.lock) {
      ribbon.appendChild(el("span", { class: "status-chip rodando" }, "◌ " + d.lock));
    }

    var hRight = el("div", { class: "health-right" });
    hRight.appendChild(el("span", { class: "build-tag" }, d.build));
    ribbon.appendChild(hRight);
    root.appendChild(ribbon);

    // 3. Bento Grid
    var main = el("main", { class: "cockpit-main" });

    // 3.1 Gestor (largura total)
    var secAtencao = el("section", {
      class: "area-atencao",
      "data-regiao": "atencao",
      "data-trigger": "acervo, runs, hb",
      "aria-live": "polite"
    });
    var gestor = el("div", { class: "gestor-bar nivel-" + d.gestor.nivel });
    var gCopy = el("div", { class: "gestor-copy" });
    var gHead = el("div", { class: "gestor-head" });
    gHead.appendChild(el("span", { class: "gestor-kicker" }, "GESTOR"));
    gHead.appendChild(el("h2", { class: "gestor-titulo" }, d.gestor.titulo));
    gCopy.appendChild(gHead);
    gCopy.appendChild(el("p", { class: "gestor-evidencia" }, d.gestor.evidencia));
    gestor.appendChild(gCopy);
    gestor.appendChild(el("a", { href: "#acao", class: "gestor-cta" }, d.gestor.acao + " →"));
    secAtencao.appendChild(gestor);
    main.appendChild(secAtencao);

    // 3.2 Hero Acervo Total
    var secStatus = el("section", {
      class: "bento-card area-status",
      "data-regiao": "status",
      "data-trigger": "acervo, hb, lock"
    });
    var heroStack = el("div", { class: "hero-stack" });
    var heroTop = el("div");
    var sHead = el("div", { class: "card-head" });
    sHead.appendChild(el("h3", { class: "card-title" }, "Acervo Total"));
    sHead.appendChild(el("span", { class: "card-note" }, d.leituraMs));
    heroTop.appendChild(sHead);
    heroTop.appendChild(el("p", { class: "hero-number" }, fmtNum(d.total)));
    heroTop.appendChild(el("p", { class: "hero-meta" }, "desde " + d.primeiroDia + " · " + d.diasAtivos + " dias ativos"));
    heroStack.appendChild(heroTop);

    var subKpis = el("div", { class: "sub-kpis" });
    [
      { rot: "7 dias", val: fmtNum(d.seteDias) },
      { rot: "Hoje", val: fmtNum(d.hoje) },
      { rot: "Triado", val: pctTriado + "%" }
    ].forEach(function (k) {
      var box = el("div", { class: "sub-kpi" });
      box.appendChild(el("span", { class: "sub-kpi-label" }, k.rot));
      box.appendChild(el("span", { class: "sub-kpi-val" }, k.val));
      subKpis.appendChild(box);
    });
    heroStack.appendChild(subKpis);
    secStatus.appendChild(heroStack);
    main.appendChild(secStatus);

    // 3.3 Ritmo 30 dias
    var secRitmo = el("section", {
      class: "bento-card area-ritmo",
      "data-regiao": "ritmo",
      "data-trigger": "acervo"
    });
    var rHead = el("div", { class: "card-head" });
    rHead.appendChild(el("h3", { class: "card-title" }, "Ritmo de Captura · 30 dias"));
    rHead.appendChild(el("span", { class: "delta-pill" }, d.deltaJanela));
    secRitmo.appendChild(rHead);
    secRitmo.appendChild(svgColunas(d.serie, "cockpit-ritmo", true));
    main.appendChild(secRitmo);

    // 3.4 Triagem + Medidor
    var secTriagem = el("section", {
      class: "bento-card area-triagem",
      "data-regiao": "triagem",
      "data-trigger": "acervo"
    });
    var tHead = el("div", { class: "card-head" });
    tHead.appendChild(el("h3", { class: "card-title" }, "Triagem"));
    tHead.appendChild(el("span", { class: "card-note" }, "rampa ordinal · 4 etapas"));
    secTriagem.appendChild(tHead);
    secTriagem.appendChild(svgEmpilhada(d.triagem, "cockpit-triagem"));
    secTriagem.appendChild(montarLegenda(d.triagem, "ord", d.total));

    var medWrap = el("div", { class: "medidor-wrap" });
    var medTopo = el("div", { class: "medidor-topo" });
    medTopo.appendChild(el("span", null, "Cobertura triada"));
    medTopo.appendChild(el("strong", null, fmtNum(triados) + " / " + fmtNum(d.total) + " (" + pctTriado + "%)"));
    medWrap.appendChild(medTopo);
    medWrap.appendChild(svgMedidor(triados, d.total, "cockpit-medidor"));
    secTriagem.appendChild(medWrap);
    main.appendChild(secTriagem);

    // 3.5 Categorias
    var secCat = el("section", {
      class: "bento-card area-categorias",
      "data-regiao": "categorias",
      "data-trigger": "acervo"
    });
    var cHead = el("div", { class: "card-head" });
    cHead.appendChild(el("h3", { class: "card-title" }, "Categorias"));
    cHead.appendChild(el("span", { class: "card-note" }, "top 5 + outros"));
    secCat.appendChild(cHead);
    secCat.appendChild(svgBarras(d.categorias, "cockpit-cat", true));
    main.appendChild(secCat);

    // 3.6 Domínios
    var secDom = el("section", {
      class: "bento-card area-dominios",
      "data-regiao": "dominios",
      "data-trigger": "acervo"
    });
    var dHead = el("div", { class: "card-head" });
    dHead.appendChild(el("h3", { class: "card-title" }, "Domínios"));
    dHead.appendChild(el("span", { class: "card-note" }, "fontes principais"));
    secDom.appendChild(dHead);
    secDom.appendChild(svgBarras(d.dominios, "cockpit-dom", true));
    main.appendChild(secDom);

    // 3.7 Execuções Recentes (largura total)
    var secExec = el("section", {
      class: "bento-card area-execucoes",
      "data-regiao": "execucoes",
      "data-trigger": "runs"
    });
    var eHead = el("div", { class: "card-head" });
    eHead.appendChild(el("h3", { class: "card-title" }, "Execuções Recentes"));
    eHead.appendChild(el("span", { class: "card-note" }, "24 runs · mais antigo à esquerda · passe o cursor para detalhes"));
    secExec.appendChild(eHead);
    secExec.appendChild(svgFaixaStatus(d.execucoes, "cockpit-exec"));

    var contagem = { ok: 0, recusado: 0, falha: 0, rodando: 0 };
    d.execucoes.forEach(function (ex) { contagem[ex.estado] = (contagem[ex.estado] || 0) + 1; });
    secExec.appendChild(montarLegenda([
      { estado: "ok", rotulo: "Concluídas", valor: contagem.ok },
      { estado: "recusado", rotulo: "Recusadas", valor: contagem.recusado },
      { estado: "falha", rotulo: "Falhas", valor: contagem.falha },
      { estado: "rodando", rotulo: "Em andamento", valor: contagem.rodando }
    ], "st"));
    main.appendChild(secExec);

    // 3.8 Pendências separadas ("Esperando você" vs "Esperando o pipeline")
    var secPend = el("section", {
      class: "area-pendencias pendencias-grid",
      "data-regiao": "pendencias",
      "data-trigger": "acervo, runs, env"
    });

    function montarBlocoPend(titulo, nota, lista) {
      var card = el("div", { class: "bento-card" });
      var head = el("div", { class: "card-head" });
      head.appendChild(el("h3", { class: "card-title" }, titulo));
      head.appendChild(el("span", { class: "card-note" }, nota));
      card.appendChild(head);
      var wrap = el("div", { class: "pend-list" });
      lista.forEach(function (p) {
        var row = el("div", { class: "pend-item nivel-" + p.nivel });
        row.appendChild(el("span", { class: "pend-num" }, fmtNum(p.qtd)));
        var body = el("div", { class: "pend-body" });
        body.appendChild(el("p", { class: "pend-title" }, p.titulo));
        body.appendChild(el("p", { class: "pend-desc" }, p.detalhe));
        row.appendChild(body);
        row.appendChild(el("a", { href: "#pendencia", class: "pend-btn" }, p.acao + " →"));
        wrap.appendChild(row);
      });
      card.appendChild(wrap);
      return card;
    }

    secPend.appendChild(montarBlocoPend("Esperando você", "decisões humanas", d.pendenciasVoce));
    secPend.appendChild(montarBlocoPend("Esperando o pipeline", "automação & infraestrutura", d.pendenciasPipeline));
    main.appendChild(secPend);

    root.appendChild(main);

    // 4. Rodapé
    var footer = el("footer", { class: "cockpit-footer" });
    var fLeft = el("span", null, "Uptime do painel: ");
    fLeft.appendChild(el("strong", { "data-vivo": "uptime" }, "14.2 h"));
    footer.appendChild(fLeft);
    footer.appendChild(el("span", null,
      "SSE parcial ativo · eventos recebidos: " + estado.sseEventos +
      " · reloads completos evitados: " + estado.reloadsEvitados
    ));
    root.appendChild(footer);
  }

  /* ================================================= RENDER: CLÁSSICO (ANTES) */
  function renderAntes() {
    var root = document.getElementById("mount-antes");
    limpar(root);
    var d = estado.dados;
    var triados = d.total - d.triagem[0].valor;
    var pctTriado = d.total > 0 ? Math.round((triados / d.total) * 100) : 0;

    var hdr = el("header", { class: "antes-header" });
    hdr.appendChild(el("strong", null, "dlb"));
    var nav = el("nav");
    ["Painel", "Estado", "Execuções", "Agenda", "Acervo", "Chat", "Configuração"].forEach(function (n, idx) {
      nav.appendChild(el("a", { href: "#antes", class: idx === 0 ? "ativo" : "" }, n));
    });
    hdr.appendChild(nav);
    hdr.appendChild(el("a", { href: "#antes-app" }, "Explorador"));
    hdr.appendChild(el("span", { class: "antes-vault" }, d.vault));
    root.appendChild(hdr);

    var main = el("main", { class: "antes-main" });

    var hero = el("div", { class: "antes-hero" });
    var hNum = el("div", { class: "antes-card" });
    hNum.appendChild(el("p", { class: "antes-kpi-rot" }, "ACERVO"));
    hNum.appendChild(el("p", { class: "antes-hero-val" }, fmtNum(d.total)));
    hNum.appendChild(el("p", { class: "antes-kpi-det" }, "desde " + d.primeiroDia));
    hero.appendChild(hNum);

    var kpis = el("div", { class: "antes-kpis" });
    [
      { rot: "Agendador", val: humano(d.hbSyncSeg), det: "último heartbeat", cls: d.gestor.nivel === "alerta" ? "alerta" : "" },
      { rot: "Responder", val: humano(d.hbRespSeg), det: "último heartbeat", cls: "" },
      { rot: "Triados", val: pctTriado + "%", det: fmtNum(triados) + " de " + fmtNum(d.total), cls: "" },
      { rot: "Últimos 7 dias", val: fmtNum(d.seteDias), det: "hoje: " + d.hoje, cls: "" }
    ].forEach(function (k) {
      var box = el("div", { class: "antes-kpi " + k.cls });
      box.appendChild(el("p", { class: "antes-kpi-rot" }, k.rot));
      box.appendChild(el("p", { class: "antes-kpi-val" }, k.val));
      box.appendChild(el("p", { class: "antes-kpi-det" }, k.det));
      kpis.appendChild(box);
    });
    hero.appendChild(kpis);
    main.appendChild(hero);

    var faixa = el("div", { class: "antes-faixa " + d.gestor.nivel });
    faixa.appendChild(el("strong", null, d.gestor.titulo));
    faixa.appendChild(el("div", { class: "antes-kpi-det" }, d.gestor.evidencia));
    main.appendChild(faixa);

    var grade = el("div", { class: "antes-grade" });
    var c1 = el("div", { class: "antes-card" });
    c1.appendChild(el("p", { class: "antes-kpi-rot" }, "Ritmo (30 dias)"));
    c1.appendChild(svgColunas(d.serie, "antes-ritmo", false));
    grade.appendChild(c1);

    var c2 = el("div", { class: "antes-card" });
    c2.appendChild(el("p", { class: "antes-kpi-rot" }, "Categorias"));
    c2.appendChild(svgBarras(d.categorias.slice(0, 5), "antes-cat", false));
    grade.appendChild(c2);

    var c3 = el("div", { class: "antes-card" });
    c3.appendChild(el("p", { class: "antes-kpi-rot" }, "Pendências (tabela única misturada)"));
    var tbl = el("table", { class: "antes-table" });
    var thead = el("thead");
    var trh = el("tr");
    ["Quem", "O quê", "Qtd"].forEach(function (h) { trh.appendChild(el("th", null, h)); });
    thead.appendChild(trh);
    tbl.appendChild(thead);
    var tbody = el("tbody");
    d.pendenciasVoce.concat(d.pendenciasPipeline).forEach(function (p, i) {
      var tr = el("tr");
      tr.appendChild(el("td", null, i < d.pendenciasVoce.length ? "você" : "o pipeline"));
      tr.appendChild(el("td", null, p.titulo));
      tr.appendChild(el("td", null, fmtNum(p.qtd)));
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    c3.appendChild(tbl);
    grade.appendChild(c3);

    main.appendChild(grade);
    root.appendChild(main);

    var ftr = el("footer", { class: "antes-footer" });
    ftr.appendChild(el("span", null, "Atualização atual: location.reload() a cada mudança no vault"));
    ftr.appendChild(el("span", null, "☑ recarregar sozinho a cada 30 s"));
    root.appendChild(ftr);
  }

  /* ================================================= CONTROLES & SIMULAÇÃO */
  function aplicarModo() {
    var stage = document.getElementById("stage");
    var paneAntes = document.getElementById("pane-antes");
    var paneDepois = document.getElementById("pane-depois");
    stage.setAttribute("data-mode", estado.view);
    paneAntes.hidden = estado.view === "depois";
    paneDepois.hidden = estado.view === "antes";
  }

  function marcarAtivo(selector, attr, valor) {
    document.querySelectorAll(selector).forEach(function (btn) {
      btn.classList.toggle("is-active", btn.getAttribute(attr) === valor);
    });
  }

  function renderTudo() {
    renderDepois();
    renderAntes();
    aplicarModo();
    document.getElementById("mount-depois").classList.toggle("inspecionar-regioes", estado.inspecionar);
  }

  function simularEventoSSE() {
    var d = estado.dados;
    d.total += 1;
    d.seteDias += 1;
    d.hoje += 1;
    d.triagem[0].valor += 1;
    d.serie[d.serie.length - 1].valor += 1;
    d.pendenciasVoce[0].qtd += 1;
    d.hbSyncSeg = 2;
    estado.t0 = Date.now();
    estado.sseEventos += 1;
    estado.reloadsEvitados += 1;

    renderTudo();

    // Destaca SOMENTE as regiões afetadas pelo evento SSE (Fase 3)
    ["status", "ritmo", "triagem", "pendencias"].forEach(function (nome) {
      var node = document.querySelector('#mount-depois [data-regiao="' + nome + '"]');
      if (!node) return;
      node.classList.remove("sse-flash");
      void node.offsetWidth;
      node.classList.add("sse-flash");
    });

    var log = document.getElementById("sse-log");
    log.textContent =
      "SSE pulso #" + estado.sseEventos +
      " · versoes.acervo mudou → GET /api/painel/fragmentos?r=status,ritmo,triagem,pendencias" +
      " (4 fragmentos atualizados · 0 reloads · scroll preservado)";
  }

  function iniciarRelogio() {
    setInterval(function () {
      var dt = (Date.now() - estado.t0) / 1000;
      var d = estado.dados;
      var syncEl = document.querySelector('#mount-depois [data-vivo="hb-sync"]');
      var respEl = document.querySelector('#mount-depois [data-vivo="hb-resp"]');
      var upEl = document.querySelector('#mount-depois [data-vivo="uptime"]');
      if (syncEl) syncEl.textContent = humano(d.hbSyncSeg + dt);
      if (respEl) respEl.textContent = humano(d.hbRespSeg + dt);
      if (upEl) upEl.textContent = humano(51120 + dt);
    }, 1000);
  }

  function ligarEventos() {
    document.querySelectorAll("[data-view]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        estado.view = btn.getAttribute("data-view");
        marcarAtivo("[data-view]", "data-view", estado.view);
        aplicarModo();
      });
    });

    document.querySelectorAll("[data-cenario]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        estado.cenarioId = btn.getAttribute("data-cenario");
        estado.dados = window.DLB_DEMO.clonarCenario(estado.cenarioId);
        estado.t0 = Date.now();
        marcarAtivo("[data-cenario]", "data-cenario", estado.cenarioId);
        renderTudo();
        document.getElementById("sse-log").textContent =
          "Cenário ativo: " + estado.dados.nome + " — compare a hierarquia do Gestor e das pendências.";
      });
    });

    document.querySelectorAll("[data-tema]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        estado.tema = btn.getAttribute("data-tema");
        document.documentElement.setAttribute("data-theme", estado.tema);
        marcarAtivo("[data-tema]", "data-tema", estado.tema);
      });
    });

    document.getElementById("btn-simular-sse").addEventListener("click", simularEventoSSE);

    var btnInsp = document.getElementById("btn-inspecionar-regioes");
    btnInsp.addEventListener("click", function () {
      estado.inspecionar = !estado.inspecionar;
      btnInsp.setAttribute("aria-pressed", String(estado.inspecionar));
      document.getElementById("mount-depois").classList.toggle("inspecionar-regioes", estado.inspecionar);
    });
  }

  function iniciar() {
    ligarEventos();
    renderTudo();
    iniciarRelogio();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
