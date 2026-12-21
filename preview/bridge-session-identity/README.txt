Runwright spike: a tmux cockpit (throwaway prototype)

Run        ./fake_factory.sh && ./cockpit.sh          (./fake_factory.sh 8 for a long list)
           fake_factory.sh  starts the tmux server "rwfactory": 3 sessions (runwright, orchard, flownest), 7 windows.
           cockpit.sh       starts the tmux server "rwcockpit": left the sidebar (sidebar.py), right the agent shown.

Use        Click a line of the sidebar: that agent shows on the right and gets the keyboard.
           Each agent has the glyph of its tool (✻ Claude Code, ◆ Codex, ▪ a plain process) and, dimmed below,
           its model. They come from the window options @runwright_cli and @runwright_model of the factory.
           The session shown is outlined in the sidebar, and named in the header above the main area.
           The line under the mouse gets a grey band; it goes out 1.5 s after the mouse stops or leaves.
           The grey follows the background, light or dark, of the terminal attached last (asked with OSC 11 by
           cockpit.sh at each attach); when it does not say, a mid grey. The text in the band is always forced
           (black on a light band, white on a dark one), so it reads even when the guess is wrong.
           Long list (./fake_factory.sh 8 makes 8 more projects): the mouse wheel over the sidebar scrolls it;
           with F12, PageUp/PageDown/Home/End scroll and the arrows move the highlight; a click on the
           "▲ n more" / "▼ n more" marks scrolls a page. The project one is in stays on the first row.

Switches   COCKPIT_WIDTH=40 ./cockpit.sh      sidebar width in columns (default 36)
           COCKPIT_THEME=light|dark           forces the hover's grey instead of asking the terminal
           COCKPIT_POINTER=1                  forces the hand pointer (OSC 22 "pointer") whatever the terminal;
                                              COCKPIT_POINTER=hand2 sends that name instead (iTerm2's)
           COCKPIT_DEBUG=1                    writes sidebar.log here: the terminal seen, the theme and hand picked
           RW_FACTORY=x RW_COCKPIT=y          other server names, for both scripts (to test beside a cockpit in use)
           COCKPIT_BOX=square                 square corners for the outline instead of rounded
           COCKPIT_COMPACT=1                  no free row kept for the outline: shorter list, but it jumps
           All but COCKPIT_POINTER and the theme asked at attach need a fresh cockpit: stop it first (F12 then q).

Pointer    Does this terminal know the hand pointer at all? In a bare window, without tmux, run this and
           move the mouse over the window for 10 seconds (do not click: a click would type garbage):
               printf '\033[?1000h\033]22;pointer\033\\'; sleep 10; printf '\033]22;default\033\\\033[?1000l'
           iTerm2 only knows the X11 names, and only from 3.5 on (3.3 has no OSC 22 at all):
               printf '\033]22;hand2\033\\'; sleep 10; printf '\033]22;\033\\'
           In the cockpit the hand is sent to iTerm2 3.5+ (hand2), kitty and Ghostty (pointer), told apart by
           what they answer to tmux (#{client_termtype}); to no other terminal unless COCKPIT_POINTER is set.

           Keyboard: F12 goes to the sidebar (and back), up/down or j/k, Enter.
           On the right you are in the factory's tmux: its prefix is the usual Ctrl-b (Ctrl-b w = choose-tree, to compare).
           Mouse wheel on the right scrolls the agent's history, drag copies to the clipboard.
           To see the refresh, from another terminal:
               tmux -L rwfactory new-window -d -t orchard: -n reviewer-99 bash
               tmux -L rwfactory set-option -w -t orchard:reviewer-99 @runwright_cli codex
               tmux -L rwfactory set-option -w -t orchard:reviewer-99 @runwright_model gpt-5
               tmux -L rwfactory kill-window -t orchard:reviewer-99

Apple Terminal (Terminal.app 2.14, macOS 15) — nothing to change for the mouse, two optional settings:
           View > Allow Mouse Reporting must be ticked (it is by default in a new window): clicks and hover need it.
           Hold Fn while dragging to select with Terminal itself instead of the cockpit.
           New line in a Claude prompt: Shift+Enter does NOT work there (Terminal sends a plain Enter).
               Use Ctrl+J, or backslash then Enter. For Option+Enter, tick
               Settings > Profiles > Keyboard > "Use Option as Meta Key" (the cockpit turns it into Shift+Enter).
           F12 on a Mac keyboard is Fn+F12, unless "Use F1, F2, etc. keys as standard function keys" is on.
           No hand pointer there (not sent, unless COCKPIT_POINTER=1), 256 colours (tmux converts), copy goes through pbcopy.

Quit       Close the terminal window: the cockpit stays as it is, ./cockpit.sh shows it again.
           Or F12 then q: stops the cockpit server. The factory's windows stay alive either way.

Clean up   tmux -L rwfactory kill-server; tmux -L rwcockpit kill-server

state-*.plain.txt, variant-*.plain.txt   Screens captured by the spike (the .txt twins keep the colour escapes:
           `cat state-first-mate-shown.txt` in a terminal shows them coloured).

testkit/   What the spike used to test without a screen (a fake terminal that injects keys and mouse clicks).
