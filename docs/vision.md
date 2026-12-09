# V2 · Vision: reliable, light, flexible, extensible

> Vision in progress, discussion of 2026-11-30. It replaces the direction of `opp-106-workflows.md` (six ports,
> Conductor in a session) without throwing away its analysis of today's code. Nothing is implemented.
>
> **Status of each point**: ✅ validated · 🟡 proposed, not validated.
> **Names**: those of V2 (§9). `<plugin>` stands for the plugin name, not chosen yet.

## 1. Why a V2

| Pain | Cause |
|---|---|
| The director is called on all the time, and sometimes does not know how to unblock | the machine's agent is passive; the scripts refuse instead of repairing; an escalation is free text |

What we want as an outcome: **reliable** (a run resumes where it stopped, without replaying a merge), **light** (no LLM
for what is mechanical, no more session per item), **flexible** (workflows fitted to the work),
**extensible** (a project adds its workflows and roles without touching the core). Cost over ceremony; no
overbuilt machinery, no god engine.

## 2. The whole, in one picture

```
   director ◄── first-mate ────── launches ─────┐
   (word)        │  one per machine,            │
                 │  every project               ▼
                 └ launches ► captain ─ launches ► run ── one per workflow in progress
                             one per mission     │  (one issue, or none: shaping)
                                                 │
   messages: Orca mailboxes ◄────────────────────┤  role reports, facts, remedies, escalations
        ▲                                        │
     monitor (only one, observes)                ├─► eventStore: the journal (SQLite → Cloudflare, the dashboard)
                                                 └─► codeHost (GitHub) · orchestrator (Orca)
```

Two separate things ✅: **messages go through Orca's mailboxes** (the transport, which wakes); **the database is
the journal** (the memory, which is read again and displayed). Nobody waits on the database.

| Piece | Its purpose | Never does | |
|---|---|---|---|
| **run** | an instance of the engine: dumbly executes a YAML workflow, for an issue or without one | choose what to launch, judge | ✅ |
| **monitor** | only one, watches everything, sends its facts, wakes the agents | decide, launch | ✅ |
| **first-mate** | the machine's agent: launches workflows and captains, unblocks under its charter, talks to the director | play a mission (too much context) | ✅ |
| **captain** | the agent of a mission: distributes the items and launches their workflows, unblocks under its charter | play an item | ✅ |
| **eventStore** | keeps the journal and the state of runs; no logic | wake anyone | ✅ |

Three interfaces, each with a `fake` adapter for tests ✅:

| Interface | Today | Operations |
|---|---|---|
| `codeHost` | GitHub | issues, milestones, fields, links, PR, CI, merge |
| `orchestrator` | Orca | worktrees, workers (launch, send, read, stop), agent sessions, mailboxes (`send`, `wait`) |
| `eventStore` | SQLite, copied to Cloudflare | journal, state of runs, costs |

- **No more Conductor-LLM** ✅: a run is a Python process, not a session relaying `NEXT`.
- **Who launches** ✅: the first-mate or a captain, whatever the type of workflow. Capacity (lanes, ceilings,
  *Blocked by*) is guarded by the launch command itself 🟡, not by one more piece.
- **The split of roles is the defence against the god engine**: the monitor sees, the run executes, the agents judge
  and launch. No piece does two of these things.

## 3. The workflows

### 3.1 Two families, fitted workflows ✅

| Family | Space | Input | Output | Built-in workflows (examples) |
|---|---|---|---|---|
| **shaping** | problem | a need, a line, a CAP | ready issues (features, slices, *Blocked by*), strategic ADRs | full framing; light framing of an already specified CAP |
| **building** | solution | an issue | a merged PR | planned (`medium`); without a plan (`small`); `strict-quick` (default) = developer + proof + reviewer + merge, `quick` = developer + proof + merge |

- **Fitted** workflows, not "mini" versions: each is the right path for its work.
- A project defines its own in `.<plugin>/workflows/`.

### 3.2 Slices and ADRs ✅

- **Slices are born at shaping**, by product + architect consensus. A building never splits and never sends back to
  shaping. A too big issue is played anyway.
- **ADRs**: strategic ones at shaping (bounded context, contract between repos, storage); tactical ones and details at
  building planning.
- **One item = one issue, always**: GitHub stays the buffer between shaping and building, and the trace of all
  work.

### 3.3 The grammar 🟡

A header (`name`, `family`, `input`, `start`), four kinds of nodes, two ends:

| Node | Does | Returns |
|---|---|---|
| `role` | an agent turn | the result of its report (`done`, `blocked`, `approved`, `rejected`…) |
| `action` | a deterministic action, or a project command | `ok`, `red` |
| `gate` | a decision (§7) | `approve`, `revise` |
| `parallel` | several branches at once | the combination of the results |
| `done`, `escalate` | end, or hand back to the owner | — |

Transitions `result → node`; a step back carries its cap (`max`). No expression language.
**A validation is just a node**: removing it means removing a node. `for_each: repos` plays one node per repo
(multi-repo).

```yaml
name: quick
family: building
input: issue
start: code
nodes:
  code:
    role: developer
    on:
      done: proof
      blocked: escalate
  proof:
    action: proof
    on:
      ok: push
      red:
        next: code
        max: 2
  push:
    action:
      - push
      - open_pull_request
    on:
      ok: wait_ci
  wait_ci:
    action: wait_ci
    on:
      ok: merge
      red:
        next: code
        max: 1
  merge:
    action: merge
    on:
      ok: done
```

One shape only, in indented blocks: never braces nor brackets (the "JSON" shape of YAML) ✅. It is read
by a home-made parser of this subset, in the standard library ✅ (OPP-104): a deviation is refused with its line.

**The protocol stays in the run, never in the YAML** 🟡: relaying questions between roles, nudging a silent
worker, saving after each step, idempotence of actions, escalation to the owner.

### 3.4 The roles 🟡

A role = a skill + a table (CLI, model) + a scope (what it may write) + a report contract (the
results it may return). The run knows no role by its name. The four built-in roles (product,
architect, developer, reviewer) are replaceable; a project completes a skill or adds a role without touching the core.

## 4. The mission and the captain ✅

- A **mission** (e.g. "finish CAP-008") is given to **one captain**, launched by the first-mate on the director's
  word.
- **The mission is not a workflow**: it is orders + the captain role (its instructions).
- The captain **does not play the items**: it distributes them (order, lanes, dependencies, unblocking) and launches for
  each a workflow fixed by the mission, or chosen by it from an allowed list.
- **A mission is a GitHub milestone**; its issues are those of the milestone. The director adds or removes an issue
  by hand. An issue has only one milestone, so at most one mission.
- Each issue has **a single owner**: the captain of its mission, else the first-mate.
- **Only one active mission per project**: during the mission, the captain holds the project's lanes; the
  first-mate launches nothing else in this project while a lane is taken.

Proposed 🟡:

- The orders (objective, budget, allowed workflows, own charter) in a toml block of the milestone description.
- The captain's report and the director's word go through the mailboxes and the journal (the dashboard), since a
  milestone has no comments.
- On a project with several repos, the mission is the milestone of the same name in each repo.

## 5. The charter ✅

The first-mate and the captain each have a **charter**: what they solve alone before calling on the director.

**The principle: act then report, rather than ask then act.** A charter is not a list of
permissions: everything is allowed except a short list of prohibitions. What bounds is the budget and the trace, not
caps per remedy.

| | captain (its mission) | first-mate (the machine, and everything outside a mission) |
|---|---|---|
| **Does alone** | everything that moves the mission forward: order, workflows, gates, remedies, retries; settling a product question in the spirit of the spec; creating in the milestone the missing issues (a bug found on the way, a flaky test to fix, framing a gap); changing the model of a role that fails; `override` of a policy that wrongly refuses | everything that keeps the machine running: launching, relaunching, repairing the infrastructure (registry, sessions, monitor), arbitrating capacity between projects by their priority; handling escalations outside a mission with the same latitude as a captain |
| **Never** | merge without a green proof; contradict the validated spec; leave the mission's objective; exceed its budget | launch a mission without the director's word; exceed the machine's budget |
| **Always to the director** | an `integrity` cause: broken `main`, secret, rewritten history, destructive action | same |

- **The trace replaces the permission**: each decision taken alone is journaled (the dashboard) and marked on its
  issue (`decided-alone`). The end-of-mission report, and the first-mate's every morning, list them for a
  review after the fact.
- **No loop**: the same cause twice on an issue with no progress, we change approach (another model, another
  workflow, `park`) instead of replaying.
- **Only one possible escalation**: a prohibition or an `integrity` cause. The director then receives the cause, what
  was tried and a recommendation.
- The default charters live in the configuration; a mission's block may change them for itself.

### 5.1 Model and pace of the agents that judge ✅

- **At rest, no token**: the first-mate and the captain finish their turn and stay at their prompt. The monitor,
  in its loop, looks at their mailboxes without consuming them (`check --peek`, local, free) and, if there is unread
  mail, wakes the agent in its terminal (`orca terminal send`), once for the whole batch. No more `wait` that expires
  and starts again every 9 minutes, no more deaf agent (B4).
- **At each wake-up**, the agent reads all its unread mail, rereads its orders (its charter, and for the captain the
  milestone's block), acts, then goes back to sleep.
- **Context**: when it is almost full, the session starts again with a summary drawn from the journal.
- **Model**, settable per agent: the captain on Opus (few wake-ups, but decisions that were the director's:
  product, `override`); the first-mate on Sonnet (more numerous wake-ups, mostly infrastructure).

## 6. Escalations, remedies, routing

### 6.1 An escalation is typed 🟡

```toml
item    = "bakery#120"
node    = "proof"
cause   = "proof.red"
context = "3 red tests: http-api.test.ts:2450 …, PR #131"
tried   = { retry = 2 }
```

It goes to the owner, who diagnoses (read-only) then sends a **remedy** back to the run:

| Remedy | Effect |
|---|---|
| `answer` | answers the pending question |
| `retry [instruction]` | replays the current node |
| `send_back <node> [instruction]` | sends back to an earlier node |
| `consult <role> <question>` | has another role answer, then resumes |
| `reask`, `resume` | nudges a worker |
| `rerun_ci` | reruns CI, then resumes |
| `park` | puts the issue aside |
| `override` | forces a policy that wrongly refuses |

The run applies the owner's remedy; only a prohibition of its charter raises the escalation one level
(captain → first-mate → director). An `integrity` cause always goes to the director: the cause, what was tried, a
recommendation, a one-word answer.

### 6.2 Routing: one address per fact ✅

Everything that circulates (monitor fact, role report, escalation, remedy) is an **addressed message**, sent to
an **Orca mailbox**. Each piece waits on **its own mailbox only**: a run blocks on `orca orchestration check --wait`,
an agent is woken by the monitor (§5.1).

- **One run = one Orca Run.** Its workers are launched under it: their reports and questions (`ask`) already arrive
  in its mailbox, with nothing to add. The first-mate and the captain each have theirs.
- **The monitor sends its facts** (`send --to run:<id>`) to the address the rule below gives.
- **Reliable**: the run reads without consuming (`--peek`), applies, journals the message id, then acknowledges it; an
  already journaled message is ignored. A restarting run finds its unread mail again.
- **The online dashboard** only reads the journal copied to Cloudflare (batched writes, no reading back
  by the machine). An answer typed on the dashboard is a fact from outside: the monitor brings it back at its own pace
  and sends it to the right mailbox.

A single rule resolves the address, when the message is sent:

```
the fact's subject ──► its issue ──► the live run of this issue
   (worker → its run,             else the captain of its mission
    PR → its issue)               else the first-mate
machine or project fact (capacity, Orca, red main) ──► first-mate
```

- No subscriptions: only one live run per issue, so the issue is enough as a key.
- A run without an issue (shaping) is reached through its workers (worker → run registry).
- The run has only one waiting point: reports, remedies and facts arrive in the same mailbox.
- Nobody sorts the stream: the address is set at sending.

## 7. Trust ✅

The trust (`trust`) the director grants a run sets its gates: `ask` (wait for the decider), `skip`
(pass), `park` (put aside). A single workflow serves all cases: we do not multiply variants.

| Shipped level | What waits for the director |
|---|---|
| `full` | nothing: full trust |
| `review` | the merge: the director reviews the PR (and merges it themselves) |
| `supervised` | every gate |

The default is `review` everywhere: each project or each issue loosens it if wanted.

- **Two axes**: the level (chosen per issue, `Runwright Trust` field) says how much we trust; a qualified key
  (`heal.merge`) says the difference between workflows under the same level. Only the exceptions are written.
- **The layers**: plugin < machine < project < mission < issue (`Runwright Trust`, `gates` block) < launcher, frozen at
  launch.
- **The asymmetry**: the launcher (first-mate, captain) and the roles during the run can only **tighten** (the
  diagnoser asks for the merge in `ask` for a risky remedy). Only the director loosens, on the issue or in the config.
- In a mission, the captain answers the gates under its charter, except the `merge`: it takes it to the director.

## 7.1 The fix loop (`heal`) ✅

Runwright repairs itself with Runwright. The first-mate or a captain sees a defect (of Runwright, or of a project): it
files it (`runwright file-issue`), with its observation, its recommendation and the signature of the cause; it never
fixes it itself. A Bug goes to `heal`: **diagnose** (the diagnoser qualifies, reproduces with a test committed
red, finds the cause, proposes the remedy; report on the issue), **remedy** (the developer), **retest and validate**
(the reviewer replays the reproduction), then the PR with the reports. Trust says whether the director reviews.

The loop closes on the machine: on merge, the release comes out on its own (`changes/` → version, tag, GitHub release);
the director upgrades; if the same signature reappears on a version that carries the fix, the monitor says so
to the first-mate, who files the defect again: the issue is reopened as a recurrence. A project's own instructions
are added to each role in `.runwright/roles/<role>.md`.

## 8. Guard rails against overbuilding 🟡

- No `if` specific to a case in the run: a new case is a node, an action or an escalation.
- The engine under ~500 lines; a new workflow requires no new grammar word; the list of causes does not grow
  every week. A signal lit: we stop and simplify.
- The engine imports nothing from GitHub nor Orca: it goes through the interfaces (import test).

## 9. The vocabulary ✅

One name per concept, everywhere: docs, skills, config keys, commands.

| Concept | V2 |
|---|---|
| the last resort | **director** |
| the machine's agent | **first-mate** |
| the agent of a mission | **captain** |
| orders to a captain | **mission** |
| what an agent does alone | **charter** |
| a workflow in progress (an instance of the engine) | **run** |
| what observes | **monitor** |
| the two families | **shaping / building** |
| a part of a feature | **slice** |
| a decision point | **gate** |
| a deterministic action | **action** |
| the conclusion of `qualify` on an Opportunity | **verdict**: pursue, reshape, not yet, drop, director decides |
| a technical hypothesis checked by throwaway code (issue of type `Spike`, workflow `spike`) | **spike**: the architect alone, on its own run branch, pushed without a pull request and never merged |
| the issue a Spike serves (`source` key of its issue's block, "Source: #90") | **source**: it receives the line "Spiked in…" at the end of the spike |
| the conclusion of a spike | **outcome**: confirmed, refuted, inconclusive (label `outcome:*`) |
| the ADR a spike writes on its branch | **proposed ADR**: `docs/adr/spike-<issue>-<slug>.md`, status `Proposed`, without a number; a shaping adopts it later |
| the dashboard | **dashboard** |
| roles | **product, architect, developer, reviewer** |
| modes | **trust**: full / review / supervised |

## 10. The dashboard 🟡

- **Journal**: one tab per workflow, drawn from the journal (a workflow that has runs has its tab): a project workflow
  appears without touching the dashboard.
- **Missions**, new tab: the milestone and its progress, the budget, the captain's report, and the decisions
  taken alone (`decided-alone`) to review.
