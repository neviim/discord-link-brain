#!/usr/bin/env node
/**
 * Servidor local standalone para o frontend do discord-link-brain.
 * Zero dependências externas (Node.js nativo).
 *
 * - Serve os arquivos estáticos de `frontend/` em http://127.0.0.1:4173
 * - Faz proxy transparente de `/api/*` e `/acervo/*` para o backend `dlb painel`
 *   (padrão http://127.0.0.1:8765, ajustável via DLB_API_URL).
 * - Se o backend estiver offline, retorna 503 JSON amigável para que a interface
 *   possa ativar o Modo Demonstração automaticamente.
 */

import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 4173);
const HOST = process.env.HOST || "127.0.0.1";
const API_TARGET = new URL(process.env.DLB_API_URL || "http://127.0.0.1:8765");

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
};

function proxyToBackend(req, res) {
  const options = {
    hostname: API_TARGET.hostname,
    port: API_TARGET.port || 80,
    path: req.url,
    method: req.method,
    headers: {
      ...req.headers,
      host: API_TARGET.host,
    },
  };

  const upstream = http.request(options, (upRes) => {
    res.writeHead(upRes.statusCode || 502, upRes.headers);
    upRes.pipe(res);
  });

  upstream.on("error", () => {
    if (!res.headersSent) {
      res.writeHead(503, { "Content-Type": "application/json; charset=utf-8" });
      res.end(
        JSON.stringify({
          erro: "Backend dlb painel offline",
          destino: API_TARGET.origin,
          dica: "Suba com `python3 -m dlb painel` ou use o Modo Demonstração.",
        })
      );
    }
  });

  req.pipe(upstream);
}

function serveStatic(req, res) {
  const urlPath = new URL(req.url || "/", `http://${HOST}:${PORT}`).pathname;
  const rel = urlPath === "/" ? "index.html" : urlPath.replace(/^\/+/, "");
  const resolved = path.resolve(__dirname, rel);

  if (!resolved.startsWith(__dirname + path.sep) && resolved !== path.join(__dirname, "index.html")) {
    res.writeHead(403, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ erro: "acesso negado" }));
    return;
  }

  fs.readFile(resolved, (err, data) => {
    if (err) {
      res.writeHead(404, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({ erro: "arquivo não encontrado", caminho: rel }));
      return;
    }
    const ext = path.extname(resolved).toLowerCase();
    res.writeHead(200, {
      "Content-Type": MIME[ext] || "application/octet-stream",
      "Cache-Control": "no-store",
    });
    res.end(data);
  });
}

const server = http.createServer((req, res) => {
  const urlPath = req.url || "/";
  if (urlPath.startsWith("/api/") || urlPath.startsWith("/acervo/") || urlPath === "/entrar") {
    proxyToBackend(req, res);
    return;
  }
  serveStatic(req, res);
});

server.listen(PORT, HOST, () => {
  console.log(`\n  ◈ LinkBrain Observatory rodando em http://${HOST}:${PORT}`);
  console.log(`  ↳ Proxy de API apontando para ${API_TARGET.origin}`);
  console.log(`  ↳ Se o painel Python não estiver no ar, o Modo Demonstração entra automaticamente.\n`);
});
