/**
 * Taxonomia oficial do discord-link-brain (`dlb/models.py` + `90_META/ESQUEMA.md`).
 * Cada categoria tem cor semântica, rótulo humano em pt-BR e ícone SVG vetorial limpo.
 */

export const CATEGORIAS_META = {
  artigo: {
    label: "Artigo",
    desc: "Opinião, análise, ensaio e blog post",
    color: "#38bdf8",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>`,
  },
  documentacao: {
    label: "Documentação",
    desc: "Docs oficiais, especificações e referências",
    color: "#22d3ee",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>`,
  },
  ferramenta: {
    label: "Ferramenta",
    desc: "Produtos, apps, CLIs e serviços",
    color: "#10b981",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>`,
  },
  repositorio: {
    label: "Repositório",
    desc: "Código-fonte no GitHub, GitLab e afins",
    color: "#a78bfa",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>`,
  },
  paper: {
    label: "Paper",
    desc: "Publicação científica e pesquisa acadêmica",
    color: "#f472b6",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>`,
  },
  video: {
    label: "Vídeo",
    desc: "YouTube, palestras, demos e screencasts",
    color: "#fb7185",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg>`,
  },
  discussao: {
    label: "Discussão",
    desc: "Threads, fóruns, issues e debates",
    color: "#f59e0b",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
  },
  lancamento: {
    label: "Lançamento",
    desc: "Releases, changelogs e novidades",
    color: "#34d399",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>`,
  },
  curso: {
    label: "Curso",
    desc: "Tutoriais longos, aulas e trilhas",
    color: "#fbbf24",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>`,
  },
  outro: {
    label: "Outro",
    desc: "Referências diversas fora das classes acima",
    color: "#94a3b8",
    icon: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  },
};

export const CATEGORIAS_ORDEM = Object.keys(CATEGORIAS_META);

export const TRIAGENS_META = {
  inbox: { label: "Inbox", color: "#f59e0b", soft: "rgba(245, 158, 11, 0.14)", key: "1" },
  lido: { label: "Lido", color: "#38bdf8", soft: "rgba(56, 189, 248, 0.14)", key: "2" },
  aplicado: { label: "Aplicado", color: "#10b981", soft: "rgba(16, 185, 129, 0.14)", key: "3" },
  descartado: { label: "Descartado", color: "#f43f5e", soft: "rgba(244, 63, 94, 0.14)", key: "4" },
};

export const AREAS_META = {
  "area/ia": { label: "IA", full: "Inteligência Artificial", color: "#22d3ee" },
  "area/buzz": { label: "Buzz", full: "Projetos & Buzz", color: "#f59e0b" },
  "area/pkm": { label: "PKM", full: "Segundo Cérebro & Obsidian", color: "#a78bfa" },
  "area/gestao": { label: "Gestão", full: "Gestão & Estratégia", color: "#10b981" },
};

export function catMeta(cat) {
  return CATEGORIAS_META[cat] || CATEGORIAS_META.outro;
}

export function triagemMeta(t) {
  return TRIAGENS_META[t] || TRIAGENS_META.inbox;
}

export function areaMeta(area) {
  return AREAS_META[area] || { label: area ? area.replace("area/", "") : "Geral", full: area || "Geral", color: "#94a3b8" };
}
