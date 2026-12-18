# Vision: a personal agentic factory, from opportunity to product life

> Replaces [the vision of 2026-11-30](vision-2026-11-30.md), kept for its vocabulary (§9). The engine's contract (`architecture.md`) is unchanged.
> **Status**: ✅ validated · 🟡 proposed.

## 1. Why ✅

Runwright builds, and the Factory works: framed work moves fast. The next step is to cover the whole chain of
value: find and study opportunities, decide what goes into each product, build it, follow it in production.
Same principles: reliable, light, flexible, extensible. What is mechanical is played by Python, what takes
judgement is given to an agent. No god engine.

## 2. The four areas ✅

```mermaid
flowchart TB
  LP["LePhare (source)"] -. triggers .-> R
  R["Radar: identify, qualify, study"] -- director admits --> P
  P[("Portfolio: products")] --> C
  C["Compass: discovery, roadmap, spikes"] -- candidate --> F
  F["Factory: shape, build, heal"] -- released --> U
  U["Pulse: products in production"] -. outer loop .-> C
  U -. outer loop .-> F
```

| Area | Purpose | Hands over when |
|---|---|---|
| **Radar** | Studies what is not in the Portfolio yet: opportunities identified, qualified, studied in depth (market study, research) | the director admits one into the Portfolio (or rejects, parks it) |
| **Compass** | Product discovery of a product: vision, roadmap, spikes, needs, opportunities | an item is judged a candidate to enter the product |
| **Factory** | Today's Runwright: shaping (specify), building, healing | the work is merged |
| **Pulse** | Follows the products in production (users, feedback, anomalies); feeds Compass and Factory (outer loop) | continuous |

- **Radar / the rest** ✅: Radar works outside the Portfolio; Compass, Factory and Pulse manage it.
- **Compass / Factory** ✅: Compass decides *whether* and *why*; Factory shapes the retained candidate (specs,
  slices, issues) and builds it. Today `shape` carries both; the deciding part leaves it. 🟡 `qualify` and
  `spike` move to Compass.
- Each area's workflows and panels are shaped when its turn comes, not before.

### 2.1 Hand-overs between areas ✅

The areas talk to each other: a state passes from one to the next (an admitted opportunity, a retained
candidate, a released feature, a signal from production). Each area has an interface, its inputs and its
outputs; 🟡 they are defined with the area, when its turn comes.

### 2.2 Horizon: the Singularity ✅

Mid-term, for some products, the whole loop through the four areas runs autonomously or almost: Radar finds
and studies, Compass decides, Factory builds, Pulse observes and feeds back. 🟡 Autonomy is not a separate
mechanism: it is the trust and the charters set per product, loosened by the director as the loop earns it.

## 3. The Portfolio ✅

The products admitted by Radar. A product, not a repo: a product may span several repos (multi-repo already
exists). 🟡 Each product has a life state (Explore, Build, Maintain, Hibernate, Revive), a priority and a share
of the capacity; the first-mate proposes arbitrations, the director decides.

## 4. The building blocks ✅

Areas are not code in the engine: they group workflows, panels, roles and triggers, declared in the config
layers (plugin < machine < project < mission).

| Block | What it is |
|---|---|
| **Workflow** | Anything with several steps: a run, journaled, with trust, gates, escalations |
| **Action** | A step of a workflow: core actions, plus **custom actions** outside the core (an API call, a script…) |
| **Panel** | A view in an area that shows information through an API or a query. No run: showing is not a workflow |
| **Trigger** | What starts a workflow: a status (`[triggers]`), an internal schedule, an external one (a Claude routine), an incoming signal |
| **Source** | Something outside that feeds triggers. LePhare is one: its findings can start a Radar workflow |

Rule: *what has several steps is a workflow*; the rest is not forced into one.

## 5. Missions ✅

A mission is an issue of type `Mission`, its items are its sub-issues, a captain holds it (ADR 0008).
Milestones stay for a product's releases.

## 6. The platform

```mermaid
flowchart TB
  subgraph R1 [Runner: laptop]
    E1["plugin, engine, monitor"] --> S1[("SQLite")]
  end
  subgraph R2 [Runner: VPS]
    E2["plugin, engine, monitor"] --> S2[("SQLite")]
  end
  S1 -- sync --> DB[("Central database")]
  S2 -- sync --> DB
  DB --> T["Control tower + MCP"]
  T -. intents, to decide .-> DB
```

- **Runner** ✅: any environment where the plugin is installed (a laptop, a VPS). The plugin carries the
  engine; a hosted runner is a runner like a local one. The engine talks only through its ports.
  Orca runs headless on a hosted runner (checked by a spike before Runwright).
- **Which runner plays what** ✅: the runner is set on the work itself (a feature, an issue): shaping on the
  laptop, building on the VPS. A runner's monitor ignores what is meant for another runner. A default runner
  takes everything with no runner set, so nothing is left waiting. It resolves in layers like trust and
  triggers.
- **State** ✅: each runner keeps its local SQLite journal and syncs it with a central database.
- **Control tower** ✅: reads the central database and exposes an MCP. It sees every runner and every product
  and, in time, drives them: follow, decide, launch workflows, configure. It does not execute: the runners do.

## 7. Delivery ✅

Every piece (plugin, journal, central database, control tower, MCP) is portable and deployable by anyone on
their own infrastructure. The author's infrastructure is one deployment among others, with no special case: no
personal path, account or domain in the repo; what depends on an environment lives in the config layers or
behind a port's adapter.

## 8. Governance ✅

Unchanged: trust (full / review / supervised), charters (act then report), escalation to the director only for
a prohibition or an `integrity` cause, the fix loop (`heal`). The first-mate stays the director's only
interlocutor.

## 9. Guard rails ✅

- The engine stays under its ceiling: a new capability is a port, an action, a workflow, a panel or a layer,
  never a case in the run.
- An area adds workflows, roles and panels, not grammar words.
- One name per concept: the previous vocabulary stays, plus Radar, Compass, Pulse, Portfolio, runner,
  control tower, panel, trigger, source.

## 10. Order of work 🟡

1. Extension points: custom actions, schedules and incoming triggers, panels.
2. Runners, central state, control tower + MCP.
3. Portfolio (products, life states, priority, capacity).
4. Radar, then Compass, then Pulse.

Each step is a `Mission` issue; only the next one is shaped.

## 11. To decide

- How the control tower acts on a runner: intents written to the central state, consumed by the target runner,
  or another path.
- The interface of each area: what state it receives and what it hands over.
- Where LePhare stops and Radar begins.
- The central database's technology (behind the `eventStore` port).
