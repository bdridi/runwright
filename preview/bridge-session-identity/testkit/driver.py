"""Test kit: a fake terminal. Attaches an outer client in a pty, plays what a FIFO says, logs what tmux writes."""
import ast, fcntl, os, pty, select, struct, sys, termios

fifo, log, cols, lines = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
command = sys.argv[5:]
pid, master = pty.fork()
if pid == 0:
    os.environ["TERM"] = "xterm-256color"
    os.environ.pop("TMUX", None)
    os.execvp(command[0], command)
fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", lines, cols, 0, 0))
os.mkfifo(fifo)
orders = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
out = open(log, "wb")
pending = b""
while True:
    ready, _, _ = select.select([master, orders], [], [])
    if master in ready:
        try:
            data = os.read(master, 65536)
        except OSError:
            break
        if not data:
            break
        out.write(data); out.flush()
        if b"\x1b[>q" in data and os.environ.get("FAKE_XTVERSION"):  # as iTerm2 documents its answer
            os.write(master, b"\x1bP>|" + os.environ["FAKE_XTVERSION"].encode() + b"\x1b\\")
        if b"\x1b]11;?" in data and os.environ.get("FAKE_BACKGROUND"):  # answer as Terminal.app does, with BEL
            os.write(master, b"\x1b]11;rgb:" + os.environ["FAKE_BACKGROUND"].encode() + b"\x07")
    if orders in ready:
        pending += os.read(orders, 65536)
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            line = line.decode()
            if line.startswith("resize "):
                _, c, l = line.split()
                fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", int(l), int(c), 0, 0))
            elif line == "quit":
                os.close(master); sys.exit(0)
            else:
                os.write(master, ast.literal_eval(line))
