"""The trust of a run: its level (`full`, `review`, `supervised`…) and the policy of each of its gates.

Everything is resolved at launch and frozen in the run (`state.trust`, `state.gates`); the engine only reads
`state.gates` (docs/architecture.md §4, vision §7).

    level_of(config, item, mission) -> str
    level_and_reason(config, item, mission) -> (str, str)
    level_and_source(config, item, mission) -> (str, str)
    not_looser_than_default(config, name) -> str
    gates_for(flow, level, config, item, launcher_trust, launcher_gates) -> dict
    level_in_force(config, level, launcher_trust) -> str
    roles_decide(level) -> bool

A level is a table of policies (`[trust.<level>]`): `"<workflow>.<gate>"` (or the table `<workflow>`), else `<gate>`,
else `"*"`, else `ask`. The issue (`gates` block) may override; the launcher (`--trust`, `--gate`) may only tighten:
only the director loosens, by editing the issue or the config, or with `runwright publish --trust` from their own
session.
"""

from runwright import issue_block
from runwright.config import field_names

INTERACTIVE = "interactive"  # the trust of a live shaping: no report of a run can set it
POLICIES = ("skip", "park", "ask")  # from the loosest to the strictest
LEGACY_LEVELS = {"autopilot": "full", "assisted": "supervised"}  # the modes from before 0.7.0, read again
FALLBACK_LEVEL = "review"
ROLES_DECIDE = ("full", "review")  # by name: under any other level, a project's own included, the director decides


class TrustError(ValueError):
    """An unknown level or policy; the message is in English."""


def level_of(config: dict, item, mission: dict | None) -> str:
    """The run's level (`level_and_reason`)."""
    return level_and_reason(config, item, mission)[0]


def level_and_reason(config: dict, item, mission: dict | None) -> tuple[str, str]:
    """The run's level and what gives it: the issue's, else that of the mission's orders, else
    `[trust] default`."""
    chosen, _, reason = _chosen_level(config, item, mission)
    return known_level(config, chosen), reason


def level_and_source(config: dict, item, mission: dict | None) -> tuple[str, str]:
    """The run's level (`level_and_reason`) and who gives it: `issue`, `mission` or `default` (the project)."""
    chosen, source, _ = _chosen_level(config, item, mission)
    return known_level(config, chosen), source


def known_level(config: dict, name: str) -> str:
    """The level's name, an old name translated; refuse a level the config does not define."""
    level = LEGACY_LEVELS.get(str(name).lower(), str(name).lower())
    if level not in levels(config):
        raise TrustError(f"unknown trust level {name!r}; expected one of {', '.join(levels(config))}")
    return level


def not_looser_than_default(config: dict, name: str) -> str:
    """The level's name (`known_level`), refused when it is looser than the project's default: an agent never
    gives one."""
    level, default = known_level(config, name), level_of(config, None, None)
    if not at_least_as_strict(config, level, default):
        raise TrustError(f"trust {level!r} is looser than the project's default {default!r}: "
                         f"only the director loosens, by editing the issue")
    return level


def levels(config: dict) -> list[str]:
    """The levels the config defines: the tables of `[trust]`."""
    return [name for name, table in (config.get("trust") or {}).items() if isinstance(table, dict)]


def gates_for(flow, level: str, config: dict, item=None, launcher_trust: str | None = None,
              launcher_gates: dict | None = None) -> dict:
    """The policy of each gate of the workflow: the level, then the issue, then the launcher which only tightens."""
    gates = {gate: policy(config, level, flow.name, gate) for gate in _gate_names(flow)}
    gates.update(issue_overrides(item, gates))
    if launcher_trust:
        stricter = known_level(config, launcher_trust)
        gates = tighten(gates, {gate: policy(config, stricter, flow.name, gate) for gate in gates})
    return tighten(gates, _checked(launcher_gates or {}, gates))


def level_in_force(config: dict, level: str, launcher_trust: str | None) -> str:
    """The level the run plays in: the issue's, or the launcher's when it is stricter. A launcher never gives product
    a decision it did not have, even when the gates of both levels are equal."""
    if not launcher_trust:
        return level
    launched = known_level(config, launcher_trust)
    if roles_decide(level) != roles_decide(launched):
        return launched if roles_decide(level) else level
    return launched if at_least_as_strict(config, launched, level) else level


def roles_decide(level: str) -> bool:
    """Do the roles of a run in this level settle their choices themselves, without the director?"""
    return level in ROLES_DECIDE


def issue_overrides(item, gates: dict) -> dict:
    """The issue's overrides (`gates` block) of the given gates."""
    return _checked(_issue_gates(item), gates)


def policy(config: dict, level: str, workflow: str, gate: str) -> str:
    """The policy of a gate in a level: the most precise wins (`workflow.gate`, `gate`, `*`), else `ask`."""
    table = (config.get("trust") or {}).get(level) or {}
    nested = table.get(workflow) if isinstance(table.get(workflow), dict) else {}
    found = table.get(f"{workflow}.{gate}") or nested.get(gate) or table.get(gate) or table.get("*") or "ask"
    return _checked_policy(found, f"trust.{level}")


def at_least_as_strict(config: dict, level: str, than: str) -> bool:
    """Level `level` tightens at least as much as `than` on every gate either of them names (and on `*`)."""
    pairs = {("", "*")} | _named_pairs(config, level) | _named_pairs(config, than)
    return all(POLICIES.index(policy(config, level, workflow, gate)) >= POLICIES.index(policy(config, than, workflow, gate))
               for workflow, gate in pairs)


def _named_pairs(config: dict, level: str) -> set:
    """The (workflow, gate) pairs a level names: `gate`, `"workflow.gate"`, or the table
    `[trust.<level>.<workflow>]`."""
    pairs = set()
    for key, value in ((config.get("trust") or {}).get(level) or {}).items():
        if isinstance(value, dict):
            pairs |= {(key, gate) for gate in value}
        else:
            workflow, _, gate = key.rpartition(".")
            pairs.add((workflow, gate))
    return pairs


def tighten(current: dict, wanted: dict) -> dict:
    """Each gate takes the strictest of the two policies: an agent tightens, it never loosens."""
    merged = dict(current)
    for gate, wanted_policy in wanted.items():
        merged[gate] = max(merged.get(gate, "skip"), wanted_policy, key=POLICIES.index)
    return merged


# ---------- details ----------

def _chosen_level(config: dict, item, mission: dict | None) -> tuple[str, str, str]:
    """The level as it is named, who gives it and where it is written."""
    return _issue_level(config, item) or _mission_level(mission) or _default_level(config, mission)


def _issue_level(config: dict, item) -> tuple | None:
    """The issue's level: its trust field (`[fields] trust`), the only source."""
    name = field_names(config)["trust"]
    level = item.fields.get(name) if item is not None else None
    return (level, "issue", f"issue field {name}") if level else None


def _mission_level(mission: dict | None) -> tuple | None:
    level = ((mission or {}).get("orders") or {}).get("trust")
    return (level, "mission", f"mission {mission['id']} orders") if level else None


def _issue_gates(item) -> dict:
    gates = issue_block.read(item.body).get("gates") if item is not None else None
    return gates if isinstance(gates, dict) else {}


def _default_level(config: dict, mission: dict | None) -> tuple[str, str, str]:
    """`[trust] default`; it is the mission's when the `[config]` of its orders sets it."""
    level = (config.get("trust") or {}).get("default")
    if not level:
        return FALLBACK_LEVEL, "default", "fallback (no trust.default)"
    overrides = (((mission or {}).get("orders") or {}).get("config") or {}).get("trust") or {}
    return level, "mission" if "default" in overrides else "default", "trust.default"


def _gate_names(flow) -> list[str]:
    return sorted({node.target for node in flow.nodes.values() if node.kind == "gate"})


def _checked(gates: dict, known: dict) -> dict:
    """The overrides of a gate of the workflow, with a known policy; the other gates are ignored."""
    return {gate: _checked_policy(value, f"gate {gate}") for gate, value in gates.items() if gate in known}


def _checked_policy(value, where: str) -> str:
    if value not in POLICIES:
        raise TrustError(f"unknown policy {value!r} for {where}; expected one of {', '.join(POLICIES)}")
    return value
