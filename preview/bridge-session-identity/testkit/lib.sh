cd /tmp/runwright-spike-cockpit.T1YXjs
C() { tmux -L "${RW_COCKPIT:-rwcockpit}" "$@"; }
F() { tmux -L "${RW_FACTORY:-rwfactory}" "$@"; }
# The "terminal" of the tests: a client of the cockpit running in a pane of a second session, `capture`, so that the
# whole screen (borders included) can be captured, and keys or mouse bytes injected as a terminal would send them.
type_in() { C send-keys -t =capture: -l "$1"; sleep "${2:-0.4}"; }
move() { type_in "$(printf '\033[<35;%s;%sM' "$1" "$2")" "${3:-0.3}"; }
click() { type_in "$(printf '\033[<0;%s;%sM\033[<0;%s;%sm' "$1" "$2" "$1" "$2")" "${3:-0.8}"; }
where() { echo "focus=$(C display -p -t =cockpit: '#{pane_id}') shown=$(F list-clients -F '#{session_name}:#{window_name}' | tr '\n' ' ')"; }
screen() { C capture-pane -p -t =capture: ; }
save() { C capture-pane -p -e -t =capture: > "$1.txt"; C capture-pane -p -t =capture: > "$1.plain.txt"; }
