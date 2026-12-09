/**
 * Cliente HTTP da API do `dlb painel` (mesma origem em `/app/` ou via proxy em `server.mjs`).
 * Suporta:
 *  - GET /api/acervo
 *  - GET /api/meta (csrf + vocabulário + vault_nome)
 *  - GET /api/estado (heartbeats, alertas do gestor e últimas execuções)
 *  - GET /api/temas
 *  - GET /api/sinteses
 *  - GET /api/ressurgir
 *  - GET /api/chat?q=...
 *  - POST /api/acervo/triar (JSON com CSRF)
 *  - POST /api/acervo/avaliar (JSON com CSRF)
 *  - POST /api/acervo/notas (JSON com CSRF)
 *  - POST /api/acervo/reclassificar (JSON com CSRF)
 *  - POST /api/acervo/lote (JSON com CSRF)
 *  - POST /api/executar (JSON com CSRF)
 *  - SSE /api/ao-vivo (atualização automática quando o vault muda)
 */

async function fetchJson(url, options = {}) {
  const res = await fetch(url, {
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  if (res.status === 401) {
    const err = new Error("Autenticação necessária no painel.");
    err.status = 401;
    throw err;
  }

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    const err = new Error((data && data.erro) || `HTTP ${res.status}`);
    err.status = res.status;
    err.payload = data;
    throw err;
  }
  return data;
}

export async function carregarTudoLive() {
  const [acervo, meta, temas, sinteses] = await Promise.all([
    fetchJson("/api/acervo"),
    fetchJson("/api/meta").catch(() => ({ csrf: "", vault: "" })),
    fetchJson("/api/temas?limiar=2").catch(() => null),
    fetchJson("/api/sinteses").catch(() => ({ mensais: [], semanais: [] })),
  ]);
  return { acervo, meta, temas, sinteses };
}

export async function triarNotaLive({ nota, para, csrf }) {
  return fetchJson("/api/acervo/triar", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: JSON.stringify({ nota, para, csrf }),
  });
}

export async function avaliarNotaLive({ nota, valor, csrf }) {
  return fetchJson("/api/acervo/avaliar", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: JSON.stringify({ nota, valor, csrf }),
  });
}

export async function salvarNotasLive({ nota, texto, csrf }) {
  return fetchJson("/api/acervo/notas", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: JSON.stringify({ nota, texto, csrf }),
  });
}

export async function reclassificarNotaLive({ nota, categoria, area, csrf }) {
  return fetchJson("/api/acervo/reclassificar", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: JSON.stringify({ nota, categoria, area, csrf }),
  });
}

export async function triarLoteLive({ notas, para, csrf }) {
  return fetchJson("/api/acervo/lote", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: JSON.stringify({ notas, para, csrf }),
  });
}

export async function carregarEstadoLive() {
  return fetchJson("/api/estado");
}

export async function executarComandoLive({ comando, csrf }) {
  return fetchJson("/api/executar", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: JSON.stringify({ comando, csrf }),
  });
}

export async function carregarRessurgirLive({ dias = 30, n = 5, seed = "" } = {}) {
  const params = new URLSearchParams({
    dias: String(dias),
    n: String(n),
    seed: String(seed ?? ""),
  });
  return fetchJson(`/api/ressurgir?${params.toString()}`);
}

export async function carregarSintesesLive() {
  return fetchJson("/api/sinteses");
}

export async function perguntarChatLive(pergunta) {
  const q = encodeURIComponent(pergunta);
  return fetchJson(`/api/chat?q=${q}`);
}

export function conectarPulsoAoVivo(onVersaoMudou) {
  if (typeof EventSource === "undefined") return () => {};
  let es = null;
  let ultimaVersao = null;

  const abrir = () => {
    if (document.hidden || es) return;
    es = new EventSource("/api/ao-vivo");
    es.onmessage = (ev) => {
      try {
        const dados = JSON.parse(ev.data);
        const versao = JSON.stringify(dados.versao);
        if (ultimaVersao !== null && versao !== ultimaVersao) {
          onVersaoMudou(dados);
        }
        ultimaVersao = versao;
      } catch {
        // ignora eventos malformados
      }
    };
    es.onerror = () => {
      fechar();
    };
  };

  const fechar = () => {
    if (es) {
      es.close();
      es = null;
    }
  };

  const onVis = () => {
    if (document.hidden) fechar();
    else abrir();
  };

  document.addEventListener("visibilitychange", onVis);
  abrir();

  return () => {
    document.removeEventListener("visibilitychange", onVis);
    fechar();
  };
}
