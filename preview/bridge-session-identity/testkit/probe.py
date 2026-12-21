import curses, sys
def run(s):
    avail, _ = curses.mousemask(curses.BUTTON1_PRESSED | curses.REPORT_MOUSE_POSITION)
    curses.mouseinterval(0)
    log = open(sys.argv[1], "w", buffering=1)
    log.write("avail %x REPORT %x\n" % (avail, curses.REPORT_MOUSE_POSITION))
    if len(sys.argv) > 2:
        sys.stdout.write(sys.argv[2].encode().decode("unicode_escape")); sys.stdout.flush()
    while True:
        k = s.getch()
        if k == ord("q"): return
        if k == curses.KEY_MOUSE:
            try: log.write("MOUSE %r\n" % (curses.getmouse(),))
            except curses.error as e: log.write("MOUSE error %s\n" % e)
        else: log.write("key %d\n" % k)
curses.wrapper(run)
