"""The envelopes of what circulates: Message, and the typed bodies Report, Escalation, Remedy (architecture §3)."""

from dataclasses import asdict, dataclass, field

REMEDIES = ("answer", "retry", "send_back", "consult", "reask", "resume", "rerun_ci", "park", "override",
            "approve", "revise")
SUCCESS = ("ok", "done", "approved", "agreed")


@dataclass
class Message:
    id: str
    sender: str
    to: str
    kind: str  # report | question | answer | escalation | remedy | fact
    body: dict
    at: str = ""


@dataclass
class Escalation:
    item: str  # "<project>#<issue>" or "run:<id>" for a shaping without an issue
    run: str
    node: str
    cause: str
    context: str = ""
    tried: dict = field(default_factory=dict)
    recommendation: str = ""

    def body(self) -> dict:
        return asdict(self)


@dataclass
class Remedy:
    remedy: str
    node: str | None = None
    instruction: str | None = None
    role: str | None = None
    answer: str | None = None
    repo: str | None = None
    decided_alone: bool = False

    @classmethod
    def from_body(cls, body: dict) -> "Remedy":
        if body.get("remedy") not in REMEDIES:
            raise ValueError(f"unknown remedy: {body.get('remedy')!r} (expected one of {', '.join(REMEDIES)})")
        if body["remedy"] == "answer" and not body.get("answer"):
            raise ValueError(_missing_answer(body))
        if body["remedy"] != "send_back" and body.get("node"):
            raise ValueError(f"remedy {body['remedy']!r} replays the current node and takes no --node; "
                             "use send_back --node <node> to go back")
        return cls(**{k: body.get(k) for k in ("remedy", "node", "instruction", "role", "answer", "repo")},
                   decided_alone=bool(body.get("decided_alone")))


def _missing_answer(body: dict) -> str:
    hint = "; --instruction is for retry/send_back/consult; put the reply in --answer"
    return "remedy 'answer' needs --answer <text>" + (hint if body.get("instruction") else "")
