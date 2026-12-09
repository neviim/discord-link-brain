/**
 * Exportação do recorte filtrado atual em Markdown (pronto para Obsidian), CSV ou JSON.
 */

function triggerDownload(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function csvCell(v) {
  const s = String(v ?? "").replace(/"/g, '""');
  return `"${s}"`;
}

export function exportarRecorte(links, formato) {
  const stamp = new Date().toISOString().slice(0, 10);

  if (formato === "json") {
    const clean = links.map(({ _blob, _conceitosNorm, _dominioNorm, _tituloNorm, _semPaginaSet, ...rest }) => rest);
    triggerDownload(`linkbrain-recorte-${stamp}.json`, JSON.stringify(clean, null, 2), "application/json;charset=utf-8");
    return;
  }

  if (formato === "csv") {
    const header = ["dia", "titulo", "categoria", "area", "triagem", "nota", "dominio", "autor", "url", "conceitos", "resumo"];
    const rows = links.map((l) =>
      [
        l.dia,
        l.titulo,
        l.categoria,
        l.area,
        l.triagem,
        l.nota ?? "",
        l.dominio,
        l.autor || "",
        l.url,
        (l.conceitos || []).join("; "),
        l.resumo || "",
      ]
        .map(csvCell)
        .join(",")
    );
    triggerDownload(`linkbrain-recorte-${stamp}.csv`, [header.join(","), ...rows].join("\n"), "text/csv;charset=utf-8");
    return;
  }

  // Markdown compatível com Obsidian
  const lines = [
    `# Recorte do Acervo · ${stamp}`,
    "",
    `> ${links.length} registro(s) exportado(s) do LinkBrain Observatory.`,
    "",
  ];
  for (const l of links) {
    lines.push(`- **[${l.titulo || l.nome}](${l.url})** — ${l.resumo || "Sem resumo"}`);
    if (l.porque_importa) lines.push(`  - *Por que importa:* ${l.porque_importa}`);
    lines.push(
      `  - Nota: [[${l.nome}]] · \`${l.categoria}\` · \`${l.triagem}\` · ${l.dia || "sem data"} · ${l.dominio || ""}`
    );
  }
  triggerDownload(`linkbrain-recorte-${stamp}.md`, lines.join("\n"), "text/markdown;charset=utf-8");
}
