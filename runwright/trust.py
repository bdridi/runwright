"""La confiance d'un run : son niveau (`full`, `review`, `supervised`…) et la politique de chacun de ses gates.

Tout est résolu au lancement et figé dans le run (`state.trust`, `state.gates`) ; le moteur ne fait que lire
`state.gates` (docs/architecture.md §4, vision §7).

    level_of(config, item, mission) -> str
    level_and_reason(config, item, mission) -> (str, str)
    gates_for(flow, level, config, item, launcher_trust, launcher_gates) -> dict

Un niveau est une table de politiques (`[trust.<niveau>]`) : `"<workflow>.<gate>"` (ou la table `<workflow>`),
sinon `<gate>`, sinon `"*"`, sinon `ask`. L'issue (bloc `gates`) peut déroger ; le lanceur (`--trust`, `--gate`) ne
peut que serrer : seul le director desserre, en éditant l'issue ou la config.
"""

from runwright import issue_block
from runwright.config import field_names

POLICIES = ("skip", "park", "ask")  # du plus lâche au plus strict
LEGACY_LEVELS = {"autopilot": "full", "assisted": "supervised"}  # les modes d'avant 0.7.0, relus
FALLBACK_LEVEL = "review"


class TrustError(ValueError):
    """Un niveau ou une politique inconnus ; le message est en anglais."""


def level_of(config: dict, item, mission: dict | None) -> str:
    """Le niveau du run (`level_and_reason`)."""
    return level_and_reason(config, item, mission)[0]


def level_and_reason(config: dict, item, mission: dict | None) -> tuple[str, str]:
    """Le niveau du run et ce qui le donne : celui de l'issue, sinon celui des ordres de la mission, sinon
    `[trust] default`."""
    chosen, reason = _issue_level(config, item) or _mission_level(mission) or _default_level(config)
    return known_level(config, chosen), reason


def known_level(config: dict, name: str) -> str:
    """Le nom du niveau, ancien nom traduit ; refuse un niveau que la config ne définit pas."""
    level = LEGACY_LEVELS.get(str(name).lower(), str(name).lower())
    if level not in levels(config):
        raise TrustError(f"unknown trust level {name!r}; expected one of {', '.join(levels(config))}")
    return level


def levels(config: dict) -> list[str]:
    """Les niveaux que la config définit : les tables de `[trust]`."""
    return [name for name, table in (config.get("trust") or {}).items() if isinstance(table, dict)]


def gates_for(flow, level: str, config: dict, item=None, launcher_trust: str | None = None,
              launcher_gates: dict | None = None) -> dict:
    """La politique de chaque gate du workflow : le niveau, puis l'issue, puis le lanceur qui ne fait que serrer."""
    gates = {gate: policy(config, level, flow.name, gate) for gate in _gate_names(flow)}
    gates.update(issue_overrides(item, gates))
    if launcher_trust:
        stricter = known_level(config, launcher_trust)
        gates = tighten(gates, {gate: policy(config, stricter, flow.name, gate) for gate in gates})
    return tighten(gates, _checked(launcher_gates or {}, gates))


def issue_overrides(item, gates: dict) -> dict:
    """Les dérogations de l'issue (bloc `gates`) aux gates donnés."""
    return _checked(_issue_gates(item), gates)


def policy(config: dict, level: str, workflow: str, gate: str) -> str:
    """La politique d'un gate dans un niveau : la plus précise gagne (`workflow.gate`, `gate`, `*`), sinon `ask`."""
    table = (config.get("trust") or {}).get(level) or {}
    nested = table.get(workflow) if isinstance(table.get(workflow), dict) else {}
    found = table.get(f"{workflow}.{gate}") or nested.get(gate) or table.get(gate) or table.get("*") or "ask"
    return _checked_policy(found, f"trust.{level}")


def at_least_as_strict(config: dict, level: str, than: str) -> bool:
    """Le niveau `level` serre au moins autant que `than` sur chaque gate que l'un des deux nomme (et sur `*`)."""
    pairs = {("", "*")} | _named_pairs(config, level) | _named_pairs(config, than)
    return all(POLICIES.index(policy(config, level, workflow, gate)) >= POLICIES.index(policy(config, than, workflow, gate))
               for workflow, gate in pairs)


def _named_pairs(config: dict, level: str) -> set:
    """Les (workflow, gate) qu'un niveau nomme : `gate`, `"workflow.gate"`, ou la table `[trust.<niveau>.<workflow>]`."""
    pairs = set()
    for key, value in ((config.get("trust") or {}).get(level) or {}).items():
        if isinstance(value, dict):
            pairs |= {(key, gate) for gate in value}
        else:
            workflow, _, gate = key.rpartition(".")
            pairs.add((workflow, gate))
    return pairs


def tighten(current: dict, wanted: dict) -> dict:
    """Chaque gate prend la plus stricte des deux politiques : un agent serre, jamais il ne desserre."""
    merged = dict(current)
    for gate, wanted_policy in wanted.items():
        merged[gate] = max(merged.get(gate, "skip"), wanted_policy, key=POLICIES.index)
    return merged


# ---------- détails ----------

def _issue_level(config: dict, item) -> tuple | None:
    """Le niveau de l'issue : son champ de confiance (`[fields] trust`), sinon `Mode` (avant 0.7.0), sinon `trust` ou `mode` de son bloc."""
    if item is None:
        return None
    name = field_names(config)["trust"]
    block = issue_block.read(item.body)
    sources = ((item.fields.get(name), f"issue field {name}"), (item.fields.get("Mode"), "issue field Mode (legacy)"),
               (block.get("trust"), "issue block trust"), (block.get("mode"), "issue block mode (legacy)"))
    return next((source for source in sources if source[0]), None)


def _mission_level(mission: dict | None) -> tuple | None:
    level = ((mission or {}).get("orders") or {}).get("trust")
    return (level, f"mission {mission['id']} orders") if level else None


def _issue_gates(item) -> dict:
    gates = issue_block.read(item.body).get("gates") if item is not None else None
    return gates if isinstance(gates, dict) else {}


def _default_level(config: dict) -> tuple[str, str]:
    level = (config.get("trust") or {}).get("default")
    return (level, "trust.default") if level else (FALLBACK_LEVEL, "fallback (no trust.default)")


def _gate_names(flow) -> list[str]:
    return sorted({node.target for node in flow.nodes.values() if node.kind == "gate"})


def _checked(gates: dict, known: dict) -> dict:
    """Les dérogations d'un gate du workflow, avec une politique connue ; les autres gates sont ignorés."""
    return {gate: _checked_policy(value, f"gate {gate}") for gate, value in gates.items() if gate in known}


def _checked_policy(value, where: str) -> str:
    if value not in POLICIES:
        raise TrustError(f"unknown policy {value!r} for {where}; expected one of {', '.join(POLICIES)}")
    return value
