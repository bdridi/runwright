"""The mail port: the messages between a run, its workers, the first-mate and the captains (ADR 0009, 0010).

A mailbox is its address (`run:<id>`, `first-mate`, `captain:<project>:<mission issue>`, docs/architecture.md §6): it
needs no opening, it exists as soon as someone writes to it, and whoever reads for that address reads it.
"""

from typing import Protocol

from runwright.messages import Message


class Mail(Protocol):
    def send(self, to: str, kind: str, body: dict, sender: str) -> str: ...  # returns the message id
    def check(self, address: str, wait: bool = False, timeout: int = 0) -> list[Message]: ...  # reads without consuming
    def ack(self, address: str, message_id: str) -> None: ...  # the message never comes back
    def has_unread(self, address: str) -> bool: ...
    def ask(self, run: str, body: dict, sender: str) -> str | None: ...  # blocks; None: the question is still pending
    def answer(self, ask_id: str, answer: str) -> None: ...  # the answer `ask` returns; the first one stays
    def close_box(self, address: str) -> None: ...  # deletes the mail of the address; unknown: nothing to do
