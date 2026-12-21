#!/bin/sh
# Spike: a fake "factory" tmux server (socket rwfactory): one session per project, one window per agent.
set -e
F="tmux -L ${RW_FACTORY:-rwfactory}"
if $F has-session 2>/dev/null; then echo "${RW_FACTORY:-rwfactory} already runs: $($F list-windows -a | wc -l | tr -d ' ') windows"; exit 0; fi

agent() { # agent <session> <window> <command> [cli] [model]: one window per agent, tagged for the sidebar
    if $F has-session -t "=$1" 2>/dev/null; then $F new-window -d -t "=$1:" -n "$2" "$3"
    else $F new-session -d -s "$1" -n "$2" -x 120 -y 40 "$3"; fi
    $F set-option -w -t "=$1:$2" @runwright "tok-$1-$2"
    $F set-option -w -t "=$1:$2" @runwright_cli "$4"      # the agent tool: claude, codex, or empty for a plain process
    $F set-option -w -t "=$1:$2" @runwright_model "$5"
}

# -f /dev/null: the director's ~/.tmux.conf must not leak into the factory.
$F -f /dev/null start-server \; \
    set -g exit-empty off \; \
    set -g default-terminal tmux-256color \; \
    set -s escape-time 0 \; \
    set -s extended-keys on \; \
    set -s set-clipboard on \; \
    set -s copy-command "${FACTORY_COPY:-pbcopy}" \; \
    set -g focus-events on \; \
    set -g mouse on \; \
    set -g history-limit 20000 \; \
    set -g detach-on-destroy off \; \
    set -g allow-rename off \; \
    set -g automatic-rename off \; \
    set -g status off

SH="env PS1='\\W\\$ ' bash --norc --noprofile"
agent runwright first-mate "$SH" claude claude-opus-4-1
agent runwright monitor    "sh -c 'while :; do date; sleep 5; done'"
agent runwright dashboard  "top"
agent orchard   captain-12 "$SH" claude claude-opus-4-1
agent orchard   "build-12 developer" "$SH" claude claude-sonnet-4-5
agent flownest  captain-7  "$SH" codex gpt-5-codex
agent flownest  reviewer-9 "cat -v" claude claude-sonnet-4-5-20250929-long-context
# ./fake_factory.sh <n>: n more projects of 3 to 5 windows each, to make the list several screens long.
i=1
while [ "$i" -le "${1:-0}" ]; do
    project=$(printf 'project-%02d' "$i")
    agent "$project" "captain-$i" "$SH" claude claude-opus-4-1
    agent "$project" "build-$((i * 10)) developer" "$SH" claude claude-sonnet-4-5
    agent "$project" "build-$((i * 10)) reviewer" "$SH" codex gpt-5-codex
    [ $((i % 3)) -eq 0 ] || agent "$project" "heal-$((i * 10 + 1)) diagnoser" "$SH" claude haiku
    [ $((i % 2)) -eq 0 ] || agent "$project" "preview" "cat"
    i=$((i + 1))
done
$F set -g exit-empty on
$F list-windows -a -F '#{session_name}:#{window_name}  #{@runwright_cli} #{@runwright_model}'
