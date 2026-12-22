"""The fake of the mail port: mailboxes in memory, and what went through them for the tests to read."""

from datetime import datetime, timezone

from runwright.messages import Message


class FakeMail:
    def __init__(self):
        self.boxes: dict[str, list[Message]] = {}
        self.sent: list[Message] = []
        self.asked: list[dict] = []
        self.answers_to_ask: list[str] = []  # the answers `ask` returns, in order (nothing -> None)
        self.answers: list[tuple[str, str]] = []  # (ask_id, answer) of each `answer`
        self.closed_boxes: list[str] = []  # the addresses given back by close_box, known or not
        self.on_timeout = None  # called when a wait with a delay expires (tests advance the clock there)
        self.on_answer = None  # called with the ask_id of each answer (the fake workers go on from there)

    def messages_to(self, address: str, kind: str | None = None) -> list[Message]:
        return [m for m in self.sent if m.to == address and (kind is None or m.kind == kind)]

    # ---------- the port ----------

    def send(self, to, kind, body, sender):
        message = Message(f"m{len(self.sent) + 1}", sender, to, kind, body, datetime.now(timezone.utc).isoformat())
        self.boxes.setdefault(to, []).append(message)
        self.sent.append(message)
        return message.id

    def check(self, address, wait=False, timeout=0):
        unread = list(self.boxes.get(address, []))
        if unread or not wait:
            return unread
        if timeout <= 0:
            raise RuntimeError(f"check(wait=True) on {address!r}: the box is empty and nothing will ever arrive")
        if self.on_timeout:
            self.on_timeout()
        return []

    def ack(self, address, message_id):
        self.boxes[address] = [m for m in self.boxes.get(address, []) if m.id != message_id]

    def has_unread(self, address):
        return bool(self.boxes.get(address))

    def ask(self, run, body, sender):
        self.asked.append(body)
        self.send(run, "question", body, sender)
        return self.answers_to_ask.pop(0) if self.answers_to_ask else None

    def answer(self, ask_id, answer):
        self.answers.append((ask_id, answer))
        if self.on_answer:
            self.on_answer(ask_id)

    def close_box(self, address):
        self.boxes.pop(address, None)
        self.closed_boxes.append(address)
