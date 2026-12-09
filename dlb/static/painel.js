// Painel do dlb — tema compartilhado, relógios locais, SSE parcial e login Amber Nostr.
//
// Zero atributos inline, zero handlers inline, compatível com CSP estrita.
// A página é renderizada no servidor e funciona inteira sem JavaScript; este
// script adiciona alternância de tema, contagem local de relógios, atualização
// parcial por fragmentos HTML via SSE e cliente Nostr (NIP-55 / NIP-07 / manual).

(function () {
  "use strict";

  var CHAVE_RECARGA = "dlb-painel-recarga";
  var CHAVE_TEMA = "dlb_theme";
  var SEGUNDOS_RECARGA = 30;
  var ORDEM_TEMAS = ["dark", "light", "system"];
  var ROTULO_TEMA = {
    dark: "☾ Obsidian",
    light: "☀ Studio Paper",
    system: "◐ Sistema",
  };
  var MAPA_REGIOES = {
    acervo: ["status", "atencao", "ritmo", "triagem", "categorias", "dominios", "pendencias"],
    runs: ["execucoes", "atencao", "pendencias"],
    lock: ["saude-faixa", "status"],
    hb: ["saude-faixa", "status", "atencao"],
    env: ["pendencias"],
  };

  // ---------------------------------------------------------------- utilidades

  function lerStorage(chave) {
    try {
      return window.localStorage ? window.localStorage.getItem(chave) : null;
    } catch (e) {
      return null;
    }
  }

  function gravarStorage(chave, valor) {
    try {
      if (window.localStorage) window.localStorage.setItem(chave, valor);
    } catch (e) {
      // Modo privado ou armazenamento desabilitado: segue sem persistir.
    }
  }

  function humano(seg) {
    if (seg === null || seg === undefined || isNaN(seg)) return "nunca";
    var s = Math.max(0, seg);
    if (s < 90) return Math.round(s) + " s";
    if (s < 5400) return Math.floor(s / 60) + " min";
    if (s < 172800) return (s / 3600).toFixed(1) + " h";
    return Math.floor(s / 86400) + " d";
  }

  function segundosDeTexto(txt) {
    var m = /([\d.]+)\s*(s|min|h|d)/.exec(txt || "");
    if (!m) return null;
    var n = parseFloat(m[1]);
    if (isNaN(n)) return null;
    return { s: n, min: n * 60, h: n * 3600, d: n * 86400 }[m[2]] || 0;
  }

  function clonarMapa(obj) {
    var copia = {};
    if (!obj || typeof obj !== "object") return copia;
    Object.keys(obj).forEach(function (k) {
      copia[k] = obj[k];
    });
    return copia;
  }

  // ------------------------------------------- 1) Tema compartilhado (dlb_theme)

  function normalizarTema(valor) {
    if (valor === "dark" || valor === "light" || valor === "system") return valor;
    return "system";
  }

  function aplicarTema(tema, persistir) {
    var valido = normalizarTema(tema);
    if (document.documentElement) {
      document.documentElement.setAttribute("data-theme", valido);
    }
    if (persistir) {
      gravarStorage(CHAVE_TEMA, valido);
    }
    var btn = document.getElementById("btn-tema");
    if (btn) {
      btn.textContent = ROTULO_TEMA[valido];
      btn.setAttribute("data-tema-atual", valido);
      btn.setAttribute("aria-label", "Alternar tema (atual: " + ROTULO_TEMA[valido] + ")");
      btn.setAttribute("title", "Alternar tema: Obsidian → Studio Paper → Sistema");
    }
    return valido;
  }

  function iniciarTema() {
    var atual = aplicarTema(lerStorage(CHAVE_TEMA) || "system", false);
    var btn = document.getElementById("btn-tema");
    if (btn) {
      btn.addEventListener("click", function () {
        var idx = ORDEM_TEMAS.indexOf(atual);
        var proximo = ORDEM_TEMAS[(idx + 1) % ORDEM_TEMAS.length];
        atual = aplicarTema(proximo, true);
      });
    }
    window.addEventListener("storage", function (ev) {
      if (ev.key === CHAVE_TEMA) {
        atual = aplicarTema(ev.newValue || "system", false);
      }
    });
  }

  // Aplica o tema o mais cedo possível para evitar piscada de paleta.
  aplicarTema(lerStorage(CHAVE_TEMA) || "system", false);

  // --------------------------------------------- 2) Relógios locais (0 rede)

  var estadoRelogios = {
    contadores: {
      "hb-sync": [],
      "hb-resp": [],
      uptime: [],
    },
    proximos: [],
    tickerIniciado: false,
  };

  function lerBaseNumerica(el) {
    var attr = el.getAttribute("data-base-s");
    if (attr !== null && attr !== "") {
      var n = parseFloat(attr);
      if (!isNaN(n)) return n;
    }
    return segundosDeTexto(el.textContent);
  }

  function reancorarRelogios() {
    var agora = Date.now();
    ["hb-sync", "hb-resp", "uptime"].forEach(function (nome) {
      var nos = document.querySelectorAll('[data-vivo="' + nome + '"]');
      var lista = [];
      for (var i = 0; i < nos.length; i += 1) {
        var el = nos[i];
        var seg = lerBaseNumerica(el);
        lista.push({ el: el, seg: seg, em: agora });
      }
      estadoRelogios.contadores[nome] = lista;
    });

    var nosProx = document.querySelectorAll('[data-vivo="proximo"]');
    var proximos = [];
    for (var j = 0; j < nosProx.length; j += 1) {
      var elProx = nosProx[j];
      var alvo = elProx.getAttribute("data-alvo") || "";
      var alvoMs = alvo ? Date.parse(alvo) : NaN;
      proximos.push({ el: elProx, alvo: alvo, alvoMs: alvoMs });
    }
    estadoRelogios.proximos = proximos;
  }

  function atualizarContadorDoSse(nome, seg) {
    if (seg === undefined) return;
    var lista = estadoRelogios.contadores[nome];
    if (!lista || !lista.length) return;
    var agora = Date.now();
    var valor = seg === null ? null : Number(seg);
    if (valor !== null && isNaN(valor)) return;
    lista.forEach(function (item) {
      item.seg = valor;
      item.em = agora;
      item.el.textContent = humano(valor);
    });
  }

  function iniciarRelogios() {
    reancorarRelogios();
    if (estadoRelogios.tickerIniciado) return;
    estadoRelogios.tickerIniciado = true;

    window.setInterval(function () {
      if (document.hidden) return;
      var agora = Date.now();

      ["hb-sync", "hb-resp", "uptime"].forEach(function (nome) {
        var lista = estadoRelogios.contadores[nome];
        for (var i = 0; i < lista.length; i += 1) {
          var b = lista[i];
          if (b.seg === null) continue;
          b.el.textContent = humano(b.seg + (agora - b.em) / 1000);
        }
      });

      for (var j = 0; j < estadoRelogios.proximos.length; j += 1) {
        var p = estadoRelogios.proximos[j];
        if (isNaN(p.alvoMs)) continue;
        var faltam = (p.alvoMs - agora) / 1000;
        var hora = p.alvo.substring(11, 16);
        p.el.textContent = faltam > 0 ? hora + " · em " + humano(faltam) : hora;
      }
    }, 1000);
  }

  // ----------------------------------------- 3) SSE parcial + fragmentos HTML

  function pulsarRegiao(el) {
    el.classList.remove("sse-flash");
    void el.offsetWidth;
    el.classList.add("sse-flash");
    if (el._dlbFlashTimer) {
      window.clearTimeout(el._dlbFlashTimer);
    }
    el._dlbFlashTimer = window.setTimeout(function () {
      el.classList.remove("sse-flash");
      el._dlbFlashTimer = null;
    }, 1200);
  }

  function marcarIndicadorVivo(frio) {
    var nos = document.querySelectorAll(".vivo, .vivo-badge");
    for (var i = 0; i < nos.length; i += 1) {
      if (frio) nos[i].classList.add("vivo-frio");
      else nos[i].classList.remove("vivo-frio");
    }
  }

  function iniciarAoVivo() {
    if (!window.EventSource) return;
    // Evita abrir SSE na tela de login onde ainda não há sessão autenticada.
    if (document.getElementById("nostr-auth-box") || document.querySelector(".login-wrap")) {
      return;
    }

    var versoesAtuais = null;
    var versaoLegada = null;
    var fonte = null;
    var etags = {};
    var buscando = false;
    var filaRegioes = {};
    var timerReabrir = null;

    function temAlgumaRegiaoNoDom() {
      return Boolean(document.querySelector("[data-regiao]"));
    }

    function coletarRegioesAfetadas(dominiosAlterados) {
      var vistas = {};
      var lista = [];
      dominiosAlterados.forEach(function (dom) {
        var candidatas = MAPA_REGIOES[dom] || [];
        candidatas.forEach(function (reg) {
          if (vistas[reg]) return;
          if (document.querySelector('[data-regiao="' + reg + '"]')) {
            vistas[reg] = true;
            lista.push(reg);
          }
        });
      });
      lista.sort();
      return lista;
    }

    function drenarFilaFragmentos() {
      if (buscando) return;
      var nomes = Object.keys(filaRegioes);
      if (!nomes.length) return;
      filaRegioes = {};
      nomes.sort();

      var chave = nomes.join(",");
      var url = "/api/painel/fragmentos?r=" + encodeURIComponent(chave);
      var headers = { Accept: "application/json" };
      if (etags[chave]) {
        headers["If-None-Match"] = etags[chave];
      }

      buscando = true;
      window
        .fetch(url, { credentials: "same-origin", headers: headers })
        .then(function (resp) {
          if (resp.status === 304) return null;
          if (resp.status === 401) {
            window.location.reload();
            return null;
          }
          if (!resp.ok) {
            throw new Error("HTTP " + resp.status);
          }
          var novaEtag = resp.headers.get("ETag");
          if (novaEtag) etags[chave] = novaEtag;
          return resp.json();
        })
        .then(function (dados) {
          if (!dados || typeof dados !== "object") return;
          var mapa = dados.fragmentos || dados.regioes || dados;
          if (!mapa || typeof mapa !== "object") return;

          var atualizou = false;
          Object.keys(mapa).forEach(function (reg) {
            var html = mapa[reg];
            if (typeof html !== "string") return;
            var alvos = document.querySelectorAll('[data-regiao="' + reg + '"]');
            for (var i = 0; i < alvos.length; i += 1) {
              alvos[i].innerHTML = html;
              pulsarRegiao(alvos[i]);
              atualizou = true;
            }
          });

          if (atualizou) {
            reancorarRelogios();
          }
        })
        .catch(function () {
          window.location.reload();
        })
        .then(function () {
          buscando = false;
          if (Object.keys(filaRegioes).length) {
            drenarFilaFragmentos();
          }
        });
    }

    function agendarFragmentos(regioes) {
      regioes.forEach(function (r) {
        filaRegioes[r] = true;
      });
      drenarFilaFragmentos();
    }

    function processarEventoSse(evento) {
      var d;
      try {
        d = JSON.parse(evento.data);
      } catch (e) {
        return;
      }
      marcarIndicadorVivo(false);

      if (d.hb_sync !== undefined) atualizarContadorDoSse("hb-sync", d.hb_sync);
      if (d.hb_responder !== undefined) atualizarContadorDoSse("hb-resp", d.hb_responder);

      if (d.versoes && typeof d.versoes === "object") {
        if (versoesAtuais === null) {
          versoesAtuais = clonarMapa(d.versoes);
          versaoLegada = d.versao;
          return;
        }

        var alterados = [];
        Object.keys(d.versoes).forEach(function (dom) {
          if (d.versoes[dom] !== versoesAtuais[dom]) {
            alterados.push(dom);
          }
        });
        Object.keys(versoesAtuais).forEach(function (dom) {
          if (!(dom in d.versoes) && alterados.indexOf(dom) === -1) {
            alterados.push(dom);
          }
        });
        versoesAtuais = clonarMapa(d.versoes);

        if (alterados.length) {
          if (temAlgumaRegiaoNoDom()) {
            var regioes = coletarRegioesAfetadas(alterados);
            if (regioes.length) {
              agendarFragmentos(regioes);
            }
          } else if (d.versao !== undefined && versaoLegada !== null && d.versao !== versaoLegada) {
            window.location.reload();
            return;
          }
        }
        versaoLegada = d.versao;
        return;
      }

      // Compatibilidade transitória quando o payload SSE não traz d.versoes.
      if (versaoLegada === null) {
        versaoLegada = d.versao;
      } else if (d.versao !== versaoLegada) {
        window.location.reload();
      }
    }

    function fechar() {
      if (timerReabrir) {
        window.clearTimeout(timerReabrir);
        timerReabrir = null;
      }
      if (fonte) {
        fonte.close();
        fonte = null;
      }
    }

    function abrir() {
      if (fonte || document.hidden) return;
      fonte = new window.EventSource("/api/ao-vivo");
      fonte.addEventListener("message", processarEventoSse);
      fonte.addEventListener("error", function () {
        marcarIndicadorVivo(true);
        fechar();
        timerReabrir = window.setTimeout(abrir, 20000);
      });
    }

    document.addEventListener("visibilitychange", function () {
      if (document.hidden) fechar();
      else abrir();
    });

    abrir();
  }

  // ---------------------------------- Recarga manual (fallback sem EventSource)

  function montarControleRecargaFallback() {
    if (window.EventSource) return;
    var rodape = document.querySelector("footer");
    if (!rodape) return;

    var ligado = lerStorage(CHAVE_RECARGA) === "1";
    var rotulo = document.createElement("label");
    rotulo.className = "recarga";

    var caixa = document.createElement("input");
    caixa.type = "checkbox";
    caixa.checked = ligado;

    var texto = document.createElement("span");
    var contagem = ligado ? SEGUNDOS_RECARGA : 0;

    function pintar() {
      texto.textContent = caixa.checked
        ? "recarregando em " + contagem + " s"
        : "recarregar sozinho a cada " + SEGUNDOS_RECARGA + " s";
    }

    caixa.addEventListener("change", function () {
      gravarStorage(CHAVE_RECARGA, caixa.checked ? "1" : "0");
      contagem = SEGUNDOS_RECARGA;
      pintar();
    });

    rotulo.appendChild(caixa);
    rotulo.appendChild(texto);
    rodape.appendChild(rotulo);
    pintar();

    window.setInterval(function () {
      if (!caixa.checked || document.hidden) return;
      contagem -= 1;
      if (contagem <= 0) {
        window.location.reload();
        return;
      }
      pintar();
    }, 1000);
  }

  // ------------------------------- 4) Cliente de Autenticação Amber Nostr (/login)

  function iniciarAuthNostr() {
    var box = document.getElementById("nostr-auth-box");
    if (!box) return;

    var statusEl = document.getElementById("nostr-status");
    var btnAmber = document.getElementById("btn-amber-nip55");
    var btnNip07 = document.getElementById("btn-nostr-nip07");
    var btnGerar = document.getElementById("btn-gerar-desafio");
    var txtDesafio = document.getElementById("nostr-desafio-json");
    var formColar = document.getElementById("form-nostr-colar");
    var txtEvento = document.getElementById("nostr-evento-json");

    function mostrarStatus(mensagem, tipo) {
      if (!statusEl) return;
      statusEl.className = "auth-status" + (tipo ? " is-" + tipo : "");
      statusEl.textContent = mensagem || "";
    }

    function pedirDesafio() {
      return window
        .fetch("/api/auth/nostr/desafio", {
          credentials: "same-origin",
          headers: { Accept: "application/json" },
        })
        .then(function (resp) {
          return resp.json().then(function (dados) {
            if (!resp.ok) {
              throw new Error((dados && dados.erro) || "Não foi possível gerar o desafio Nostr.");
            }
            if (dados && dados.habilitado === false) {
              throw new Error(dados.erro || "Autenticação Nostr não está habilitada neste servidor.");
            }
            if (!dados || !dados.evento) {
              throw new Error("Resposta de desafio Nostr inválida.");
            }
            return dados;
          });
        });
    }

    function enviarEventoAssinado(eventoObj) {
      mostrarStatus("Validando assinatura Nostr no servidor...", "info");
      return window
        .fetch("/api/auth/nostr/entrar", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({ evento: eventoObj }),
        })
        .then(function (resp) {
          return resp.json().then(function (dados) {
            if (!resp.ok || (dados && dados.ok === false)) {
              throw new Error((dados && dados.erro) || "Assinatura Nostr recusada pelo servidor.");
            }
            mostrarStatus("Autenticado com sucesso! Redirecionando para o painel...", "ok");
            window.location.assign((dados && dados.destino) || "/");
          });
        })
        .catch(function (err) {
          mostrarStatus(err && err.message ? err.message : "Erro ao autenticar com Nostr.", "erro");
        });
    }

    if (btnAmber) {
      btnAmber.addEventListener("click", function () {
        btnAmber.disabled = true;
        mostrarStatus("Gerando desafio de autenticação para o Amber...", "info");
        pedirDesafio()
          .then(function (res) {
            var caminho = res.callback_path || "/entrar/amber";
            var callbackUrl = window.location.origin + caminho + "?event=";
            var uri =
              "nostrsigner:" +
              encodeURIComponent(JSON.stringify(res.evento)) +
              "?compressionType=none&returnType=event&type=sign_event&callbackUrl=" +
              encodeURIComponent(callbackUrl);
            mostrarStatus(
              "Abrindo Amber (NIP-55). Confirme a assinatura no aplicativo para voltar autenticado.",
              "info"
            );
            window.location.href = uri;
          })
          .catch(function (err) {
            mostrarStatus(err && err.message ? err.message : "Falha ao iniciar login com Amber.", "erro");
          })
          .then(function () {
            btnAmber.disabled = false;
          });
      });
    }

    if (btnNip07) {
      btnNip07.addEventListener("click", function () {
        if (!window.nostr || typeof window.nostr.signEvent !== "function") {
          mostrarStatus(
            "Nenhuma extensão Nostr (NIP-07) detectada neste navegador. Use o botão Amber (NIP-55) no Android ou o modo manual abaixo.",
            "erro"
          );
          return;
        }
        btnNip07.disabled = true;
        mostrarStatus("Solicitando desafio e aguardando assinatura da extensão Nostr...", "info");
        pedirDesafio()
          .then(function (res) {
            return Promise.resolve(window.nostr.signEvent(res.evento));
          })
          .then(function (assinado) {
            if (!assinado || typeof assinado !== "object") {
              throw new Error("A extensão Nostr não retornou um evento assinado.");
            }
            return enviarEventoAssinado(assinado);
          })
          .catch(function (err) {
            mostrarStatus(err && err.message ? err.message : "Assinatura via NIP-07 cancelada ou inválida.", "erro");
          })
          .then(function () {
            btnNip07.disabled = false;
          });
      });
    }

    if (btnGerar) {
      btnGerar.addEventListener("click", function () {
        btnGerar.disabled = true;
        mostrarStatus("Gerando desafio fresco...", "info");
        pedirDesafio()
          .then(function (res) {
            var formatado = JSON.stringify(res.evento, null, 2);
            if (txtDesafio) {
              txtDesafio.value = formatado;
            }
            if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
              return navigator.clipboard
                .writeText(formatado)
                .then(function () {
                  mostrarStatus(
                    "Desafio gerado e copiado! Assine este JSON no Amber e cole o evento assinado abaixo.",
                    "ok"
                  );
                })
                .catch(function () {
                  mostrarStatus(
                    "Desafio gerado abaixo. Copie o JSON, assine no Amber e cole o evento assinado.",
                    "info"
                  );
                });
            }
            mostrarStatus(
              "Desafio gerado abaixo. Copie o JSON, assine no Amber e cole o evento assinado.",
              "info"
            );
          })
          .catch(function (err) {
            mostrarStatus(err && err.message ? err.message : "Falha ao gerar desafio manual.", "erro");
          })
          .then(function () {
            btnGerar.disabled = false;
          });
      });
    }

    if (formColar) {
      formColar.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var bruto = txtEvento ? (txtEvento.value || "").trim() : "";
        if (!bruto) {
          mostrarStatus("Cole o JSON do evento assinado pelo Amber antes de enviar.", "erro");
          return;
        }
        var obj;
        try {
          obj = JSON.parse(bruto);
        } catch (e) {
          mostrarStatus("JSON inválido. Verifique se copiou o evento assinado completo.", "erro");
          return;
        }
        if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
          mostrarStatus("O conteúdo colado deve ser um objeto JSON de evento Nostr.", "erro");
          return;
        }
        enviarEventoAssinado(obj);
      });
    }
  }

  // ------------------------- 5) Nostr Connect por QR (NIP-46, relay embutido)

  function iniciarNostrConnect() {
    var btn = document.getElementById("btn-nostr-connect");
    var area = document.getElementById("nostr-connect-area");
    if (!btn || !area) return;
    var img = document.getElementById("nostr-connect-qr");
    var link = document.getElementById("nostr-connect-link");
    var btnCopiar = document.getElementById("btn-nostr-connect-copiar");
    var statusEl = document.getElementById("nostr-status");
    var sessaoAtual = null;
    var temporizador = null;
    var uriAtual = "";

    function status(msg, tipo) {
      if (!statusEl) return;
      statusEl.className = "auth-status" + (tipo ? " is-" + tipo : "");
      statusEl.textContent = msg || "";
    }

    function parar() {
      if (temporizador) window.clearTimeout(temporizador);
      temporizador = null;
      sessaoAtual = null;
    }

    function consultar(id) {
      if (id !== sessaoAtual) return;
      window
        .fetch("/api/auth/nostr/connect/estado?id=" + encodeURIComponent(id), {
          credentials: "same-origin",
          headers: { Accept: "application/json" },
        })
        .then(function (resp) { return resp.json(); })
        .then(function (dados) {
          if (id !== sessaoAtual) return;
          var fase = dados && dados.fase;
          if (fase === "ok") {
            parar();
            status("Autenticado pelo Amber! Abrindo o painel...", "ok");
            window.location.assign("/");
            return;
          }
          if (fase === "erro" || fase === "expirado") {
            parar();
            area.hidden = true;
            btn.disabled = false;
            status(
              fase === "erro"
                ? (dados.erro || "O login pelo Amber falhou.")
                : "O QR expirou. Clique de novo para gerar outro.",
              "erro"
            );
            return;
          }
          if (fase === "conectado") {
            status("Amber conectado. Aprove a assinatura do login no celular...", "info");
          }
          temporizador = window.setTimeout(function () { consultar(id); }, 1500);
        })
        .catch(function () {
          if (id !== sessaoAtual) return;
          temporizador = window.setTimeout(function () { consultar(id); }, 3000);
        });
    }

    btn.addEventListener("click", function () {
      parar();
      btn.disabled = true;
      status("Gerando QR de conexão...", "info");
      window
        .fetch("/api/auth/nostr/connect/novo", {
          credentials: "same-origin",
          headers: { Accept: "application/json" },
        })
        .then(function (resp) {
          return resp.json().then(function (dados) {
            if (!resp.ok || !dados || !dados.ok) {
              throw new Error((dados && dados.erro) || "Não foi possível gerar o QR.");
            }
            return dados;
          });
        })
        .then(function (dados) {
          uriAtual = dados.uri;
          if (img) img.src = dados.qr;
          if (link) link.href = dados.uri;
          area.hidden = false;
          btn.disabled = false;
          btn.textContent = "Gerar outro QR";
          status("Leia o QR com o Amber. Ele vale por " + Math.round((dados.ttl_s || 300) / 60) + " minutos.", "info");
          sessaoAtual = dados.id;
          temporizador = window.setTimeout(function () { consultar(dados.id); }, 1500);
        })
        .catch(function (err) {
          btn.disabled = false;
          status(err && err.message ? err.message : "Falha ao gerar o QR.", "erro");
        });
    });

    if (img) {
      img.addEventListener("click", function () {
        img.classList.toggle("is-ampliado");
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape") img.classList.remove("is-ampliado");
      });
    }

    if (btnCopiar) {
      btnCopiar.addEventListener("click", function () {
        if (!uriAtual || !navigator.clipboard) return;
        navigator.clipboard.writeText(uriAtual).then(
          function () { status("Link nostrconnect:// copiado.", "ok"); },
          function () { status("Não consegui copiar; use o QR.", "erro"); }
        );
      });
    }
  }

  // --------------------------------------------------------------- Bootstrap

  function iniciar() {
    iniciarTema();
    iniciarRelogios();
    montarControleRecargaFallback();
    iniciarAoVivo();
    iniciarAuthNostr();
    iniciarNostrConnect();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciar);
  } else {
    iniciar();
  }
})();
