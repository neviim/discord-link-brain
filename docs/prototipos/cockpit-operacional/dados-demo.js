/* Dados determinísticos para a demonstração gráfica do Cockpit Operacional (/) */
window.DLB_DEMO = (function () {
  "use strict";

  function serieBase() {
    var valores = [
      3, 5, 2, 0, 4, 7, 6, 3, 2, 8,
      5, 4, 1, 6, 9, 4, 3, 5, 2, 7,
      6, 4, 8, 5, 3, 6, 11, 7, 6, 5
    ];
    var hoje = new Date(2026, 11, 9);
    return valores.map(function (n, idx) {
      var d = new Date(hoje.getTime() - (valores.length - 1 - idx) * 86400000);
      var iso = d.toISOString().slice(0, 10);
      var diaMes = String(d.getDate()).padStart(2, "0") + "/" + String(d.getMonth() + 1).padStart(2, "0");
      return { iso: iso, rotulo: diaMes, valor: n };
    });
  }

  function execucoesBase(modo) {
    var lista = [];
    var comandos = ["sync", "sync", "responder", "sync", "audit", "sync"];
    for (var i = 0; i < 24; i++) {
      var st = "ok";
      var dur = 4 + ((i * 7) % 19);
      var detalhe = "links_novos: " + ((i % 4) + 1);
      if (modo === "saudavel") {
        if (i === 7 || i === 15) { st = "recusado"; detalhe = "lock ativo no ciclo anterior"; }
        if (i === 11) { st = "falha"; detalhe = "timeout temporário na API externa"; }
      } else if (modo === "atencao") {
        if (i === 6 || i === 14 || i === 20) { st = "recusado"; detalhe = "taxa temporariamente limitada"; }
        if (i === 12) { st = "falha"; detalhe = "falha transitória de rede"; }
      } else if (modo === "alerta") {
        if (i === 18 || i === 19 || i === 21 || i === 22) { st = "falha"; detalhe = "agendador sem concluir ciclo"; }
        if (i === 16 || i === 20) { st = "recusado"; detalhe = "aguardando liberação de lock"; }
        if (i === 23) { st = "rodando"; detalhe = "sync em execução há 14 s"; }
      }
      lista.push({
        id: i + 1,
        comando: comandos[i % comandos.length],
        estado: st,
        hora: String((6 + i) % 24).padStart(2, "0") + ":30",
        duracao_s: dur,
        detalhe: detalhe
      });
    }
    return lista;
  }

  var CENARIOS = {
    saudavel: {
      id: "saudavel",
      nome: "Saudável",
      statusGeral: { classe: "ok", rotulo: "Sistema saudável" },
      hbSyncSeg: 412,
      hbRespSeg: 18,
      proximoMin: 47,
      proximoHora: "14:30",
      lock: null,
      build: "v2.0.0 · b115c23",
      vault: "Obsidian-Brain",
      leituraMs: "0,2 ms (cache por assinatura)",
      gestor: {
        nivel: "ok",
        titulo: "Tudo sob controle · Sem alertas acionáveis",
        evidencia: "Último ciclo concluído normalmente · 0 notas quebradas · SSE parcial ativo sem recargas completas.",
        acao: "Ver estado detalhado",
        destino: "/estado"
      },
      total: 1284,
      primeiroDia: "03 mai 2026",
      diasAtivos: 84,
      seteDias: 42,
      hoje: 5,
      deltaJanela: "+18% vs. 30d anteriores",
      triagem: [
        { chave: "inbox", rotulo: "Inbox", valor: 18 },
        { chave: "lido", rotulo: "Lido", valor: 392 },
        { chave: "aplicado", rotulo: "Aplicado", valor: 641 },
        { chave: "descartado", rotulo: "Descartado", valor: 233 }
      ],
      categorias: [
        { nome: "vídeo", valor: 412 },
        { nome: "artigo", valor: 318 },
        { nome: "ferramenta", valor: 244 },
        { nome: "repositório", valor: 176 },
        { nome: "paper", valor: 82 },
        { nome: "outros (4)", valor: 52 }
      ],
      dominios: [
        { nome: "youtube.com", valor: 386 },
        { nome: "github.com", valor: 249 },
        { nome: "arxiv.org", valor: 112 },
        { nome: "substack.com", valor: 94 },
        { nome: "docs.python.org", valor: 78 },
        { nome: "outros", valor: 365 }
      ],
      pendenciasVoce: [
        { qtd: 18, titulo: "Notas aguardando triagem", detalhe: "Inbox limpa para revisão rápida no Observatório.", acao: "Triar no /app/", nivel: "info" },
        { qtd: 3, titulo: "Conceitos sem página própria", detalhe: "Aparecem em 3+ notas e podem virar hubs no vault.", acao: "Ver conceitos", nivel: "info" }
      ],
      pendenciasPipeline: [
        { qtd: 0, titulo: "Canais com histórico incompleto", detalhe: "Todos os cursores sincronizados sem lacunas.", acao: "Ver agenda", nivel: "ok" },
        { qtd: 1, titulo: "Próximo ciclo programado às 14:30", detalhe: "Responder ativo · 21/24 execuções recentes concluídas.", acao: "Ver execuções", nivel: "ok" }
      ],
      serie: serieBase(),
      execucoes: execucoesBase("saudavel")
    },

    atencao: {
      id: "atencao",
      nome: "Atenção",
      statusGeral: { classe: "atencao", rotulo: "Atenção · fila de triagem" },
      hbSyncSeg: 2940,
      hbRespSeg: 24,
      proximoMin: 19,
      proximoHora: "14:00",
      lock: null,
      build: "v2.0.0 · b115c23",
      vault: "Obsidian-Brain",
      leituraMs: "0,3 ms (cache por assinatura)",
      gestor: {
        nivel: "atencao",
        titulo: "45 notas esperando triagem no inbox",
        evidencia: "Acúmulo acima do limite confortável (30 notas) nos últimos 6 dias, além de 6 conceitos recorrentes sem página própria.",
        acao: "Abrir fila de triagem no /app/",
        destino: "/app/"
      },
      total: 1311,
      primeiroDia: "03 mai 2026",
      diasAtivos: 86,
      seteDias: 69,
      hoje: 12,
      deltaJanela: "+41% vs. 30d anteriores",
      triagem: [
        { chave: "inbox", rotulo: "Inbox", valor: 45 },
        { chave: "lido", rotulo: "Lido", valor: 392 },
        { chave: "aplicado", rotulo: "Aplicado", valor: 641 },
        { chave: "descartado", rotulo: "Descartado", valor: 233 }
      ],
      categorias: [
        { nome: "vídeo", valor: 425 },
        { nome: "artigo", valor: 326 },
        { nome: "ferramenta", valor: 249 },
        { nome: "repositório", valor: 177 },
        { nome: "paper", valor: 82 },
        { nome: "outros (4)", valor: 52 }
      ],
      dominios: [
        { nome: "youtube.com", valor: 398 },
        { nome: "github.com", valor: 254 },
        { nome: "arxiv.org", valor: 115 },
        { nome: "substack.com", valor: 96 },
        { nome: "docs.python.org", valor: 78 },
        { nome: "outros", valor: 370 }
      ],
      pendenciasVoce: [
        { qtd: 45, titulo: "Notas aguardando triagem", detalhe: "Acima do limiar de atenção — triagem em lote disponível no /app/.", acao: "Triar lote", nivel: "atencao" },
        { qtd: 6, titulo: "Conceitos sem página própria", detalhe: "Agentes, MCP, Obsidian, SSE, Rust e RAG citados em 4+ links.", acao: "Criar hubs", nivel: "atencao" }
      ],
      pendenciasPipeline: [
        { qtd: 1, titulo: "Canal com histórico parcial", detalhe: "1 canal recente aguardando backfill na janela seguinte.", acao: "Inspecionar", nivel: "info" },
        { qtd: 1, titulo: "Próximo ciclo programado às 14:00", detalhe: "Responder normal · 20/24 execuções recentes OK.", acao: "Ver execuções", nivel: "ok" }
      ],
      serie: serieBase().map(function (p, i) {
        return i >= 26 ? { iso: p.iso, rotulo: p.rotulo, valor: p.valor + 4 } : p;
      }),
      execucoes: execucoesBase("atencao")
    },

    alerta: {
      id: "alerta",
      nome: "Alerta Operacional",
      statusGeral: { classe: "alerta", rotulo: "Alerta · agendador parado" },
      hbSyncSeg: 39600,
      hbRespSeg: 14,
      proximoMin: 4,
      proximoHora: "13:45",
      lock: "sync · PID 1842 · em andamento",
      build: "v2.0.0 · b115c23",
      vault: "Obsidian-Brain",
      leituraMs: "0,4 ms (cache por assinatura)",
      gestor: {
        nivel: "alerta",
        titulo: "O agendador não conclui um ciclo há 11,0 h",
        evidencia: "Tolerância configurada: 8,0 h (28.800 s). Últimas 4 tentativas em .state/runs falharam; lock de recuperação ativo agora.",
        acao: "Inspecionar falhas em Execuções",
        destino: "/execucoes"
      },
      total: 1284,
      primeiroDia: "03 mai 2026",
      diasAtivos: 84,
      seteDias: 28,
      hoje: 0,
      deltaJanela: "-24% vs. 30d anteriores",
      triagem: [
        { chave: "inbox", rotulo: "Inbox", valor: 29 },
        { chave: "lido", rotulo: "Lido", valor: 389 },
        { chave: "aplicado", rotulo: "Aplicado", valor: 633 },
        { chave: "descartado", rotulo: "Descartado", valor: 233 }
      ],
      categorias: [
        { nome: "vídeo", valor: 412 },
        { nome: "artigo", valor: 318 },
        { nome: "ferramenta", valor: 244 },
        { nome: "repositório", valor: 176 },
        { nome: "paper", valor: 82 },
        { nome: "outros (4)", valor: 52 }
      ],
      dominios: [
        { nome: "youtube.com", valor: 386 },
        { nome: "github.com", valor: 249 },
        { nome: "arxiv.org", valor: 112 },
        { nome: "substack.com", valor: 94 },
        { nome: "docs.python.org", valor: 78 },
        { nome: "outros", valor: 365 }
      ],
      pendenciasVoce: [
        { qtd: 29, titulo: "Notas aguardando triagem", detalhe: "Sem novas capturas hoje enquanto o agendador recupera.", acao: "Abrir /app/", nivel: "info" },
        { qtd: 3, titulo: "Conceitos sem página própria", detalhe: "Baixa prioridade frente ao alerta do agendador.", acao: "Ver depois", nivel: "info" }
      ],
      pendenciasPipeline: [
        { qtd: 4, titulo: "Falhas consecutivas no agendador", detalhe: "Verifique logs do container dlb-prod ou execute dlb.sh prod.", acao: "Abrir Execuções", nivel: "alerta" },
        { qtd: 1, titulo: "Lock ativo: sync em recuperação", detalhe: "Atualizado via SSE em < 5 s sem recarregar a tela.", acao: "Acompanhar", nivel: "rodando" }
      ],
      serie: serieBase().map(function (p, i) {
        return i === 29 ? { iso: p.iso, rotulo: p.rotulo, valor: 0 } : p;
      }),
      execucoes: execucoesBase("alerta")
    }
  };

  return {
    clonarCenario: function (chave) {
      return JSON.parse(JSON.stringify(CENARIOS[chave] || CENARIOS.saudavel));
    }
  };
})();
