#!/usr/bin/env bash
# PD17: mantem copias ESTAVEIS dos binarios de LLM para o dlb montar no docker.
# (O nome ficou "refresh-claude" porque o cron do servidor ja chama este caminho.)
#
# claude  O real fica em ~/.local/share/claude/versions/<versao> e some quando o
#         Claude Code atualiza; o dlb montava esse caminho e falhava no proximo
#         restart.
# codex   Instalado pelo npm (via nvm), o `codex` do PATH e um script Node, e o
#         container nao tem Node. O que serve e o ELF estatico que o pacote traz
#         em node_modules/@openai/codex-linux-*/vendor/. Alem disso o nvm nao
#         entra no PATH de shell nao interativo (deploy por ssh, cron), entao o
#         dlb.sh nunca o achava.
#
# Copia para bin/ ao lado deste script, so quando a origem muda. Rode pelo cron
# (a cada 30 min) e depois de atualizar qualquer um dos dois.
set -euo pipefail

dest_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

copiar() {
    local nome="$1" src="$2" dst="$dest_dir/$1"
    [ -n "$src" ] && [ -x "$src" ] || return 0
    if [ ! -f "$dst" ] || [ "$src" != "$(cat "$dst.src" 2>/dev/null || true)" ]; then
        cp -f "$src" "$dst.tmp"
        chmod +x "$dst.tmp"
        mv -f "$dst.tmp" "$dst"
        printf "%s\n" "$src" > "$dst.src"
        echo "atualizado: $src -> $dst"
    fi
}

# ---------------------------------------------------------------- claude ---
copiar claude "$(readlink -f "$HOME/.local/bin/claude" 2>/dev/null || true)"

# ----------------------------------------------------------------- codex ---
# O ELF nativo do pacote npm, na versao de Node mais nova que tiver o codex.
# `sort -V` para 26.x vir depois de 9.x; `tail -1` fica com a mais nova.
codex_src="$(
    ls -d "$HOME"/.nvm/versions/node/*/lib/node_modules/@openai/codex 2>/dev/null \
        | sort -V | tail -1 \
        | xargs -r -I{} find {} -path '*/vendor/*/bin/codex' -type f 2>/dev/null \
        | head -1
)"
copiar codex "$codex_src"
