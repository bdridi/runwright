#!/bin/sh
# Spike: the cockpit, an OUTER tmux server (socket rwcockpit). Left: sidebar.py. Right: a nested client of the factory.
# COCKPIT_WIDTH=<columns> sets the sidebar's width (36).
# COCKPIT_THEME=light|dark forces the hover's grey (asked of the terminal otherwise); COCKPIT_POINTER=1 forces the
# hand pointer whatever the terminal. COCKPIT_DEBUG=1 logs what the sidebar learns of the terminal in sidebar.log. COCKPIT_BOX=square|round picks the outline; COCKPIT_COMPACT=1 keeps no free row for it.
# COCKPIT_NO_ATTACH=1 builds it without attaching (headless tests). COCKPIT_SIZE=COLSxLINES forces the first size.
here=$(cd "$(dirname "$0")" && pwd)
FACTORY=${RW_FACTORY:-rwfactory}   # the two server names can be changed, to test beside a cockpit in use
COCKPIT=${RW_COCKPIT:-rwcockpit}
C="tmux -L $COCKPIT"
WIDTH=${COCKPIT_WIDTH:-36}
tmux -L "$FACTORY" has-session 2>/dev/null || { echo "no $FACTORY server: run ./fake_factory.sh first" >&2; exit 1; }

if ! $C has-session -t =cockpit 2>/dev/null; then
    size=${COCKPIT_SIZE:-$(tput cols)x$(tput lines)}
    # The loop re-attaches when the director detaches the nested client by reflex (prefix d).
    main_cmd="while tmux -L $FACTORY has-session 2>/dev/null; do env -u TMUX tmux -L $FACTORY attach -t \"=runwright:first-mate\"; done"
    $C -f /dev/null start-server \; \
        set -g default-shell /bin/sh \; \
        set -g prefix None \; \
        set -g prefix2 None \; \
        set -g status off \; \
        set -g mouse on \; \
        set -g default-terminal tmux-256color \; \
        set -s escape-time 0 \; \
        set -s extended-keys on \; \
        set -s set-clipboard on \; \
        set -g focus-events on \; \
        set -g pane-border-lines heavy \; \
        set -g pane-border-style fg=colour240 \; \
        set -g pane-active-border-style fg=colour173 \; \
        set -g pane-border-status top \; \
        set -g pane-border-format ' #[bold]#{E:@cockpit_title}#[nobold] ' \; \
        new-session -d -s cockpit -x "${size%x*}" -y "${size#*x}" "$main_cmd"
    main=$($C display-message -p -t =cockpit: '#{pane_id}')
    side=$($C split-window -h -b -d -l $WIDTH -t "$main" -P -F '#{pane_id}' "COCKPIT_BOX='$COCKPIT_BOX' COCKPIT_COMPACT='$COCKPIT_COMPACT' COCKPIT_THEME='$COCKPIT_THEME' COCKPIT_DEBUG='$COCKPIT_DEBUG' RW_FACTORY='$FACTORY' RW_COCKPIT='$COCKPIT' python3 '$here/sidebar.py' $main")
    $C set-option -p -t "$side" @cockpit_title sessions
    $C set-option -p -t "$side" allow-passthrough on   # for the sidebar's pointer shape (OSC 22); the agents' pane stays closed
    $C set-hook -g window-resized "resize-pane -t $side -x $WIDTH"
    $C bind-key -n F12 select-pane -t :.+      # keyboard way between the agent and the sidebar
    $C unbind-key -n MouseDrag1Border          # the sidebar keeps its width: no dragging of the border
    $C bind-key -n M-Enter send-keys S-Enter   # Option+Enter is a new line for a terminal that cannot send Shift+Enter
fi

# What the terminal attaching now can take. Noted at every attach: the cockpit outlives its terminal, and the
# sidebar follows the terminal attached last.
# Colours need nothing here: tmux sends truecolor only to a terminal whose COLORTERM says so, 256 colours otherwise.
keys="xterm*:extkeys"   # Shift+Enter and friends, asked of the terminal
[ "$TERM_PROGRAM" != Apple_Terminal ] || keys="xterm*:title"    # Terminal.app: no extended keys
$C set-option -s 'terminal-features[20]' "$keys"
# Its background is asked here, in the terminal itself: once attached, tmux only tells the first client's.
[ -n "$COCKPIT_NO_ATTACH" ] || $C set-option -s @cockpit_theme "$(python3 "$here/sidebar.py" --background)"
# COCKPIT_POINTER=1 (or an OSC 22 name such as hand2) forces the hand; otherwise the sidebar sends it only to the
# terminals tmux recognises as having one.
$C set-option -s @cockpit_pointer "$COCKPIT_POINTER"
$C set-option -s @cockpit_program "$TERM_PROGRAM $TERM_PROGRAM_VERSION"   # for the debug log only
[ -n "$COCKPIT_NO_ATTACH" ] || exec $C attach -t =cockpit
