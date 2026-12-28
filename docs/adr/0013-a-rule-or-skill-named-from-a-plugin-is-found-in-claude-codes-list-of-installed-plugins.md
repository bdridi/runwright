# ADR 0013: a rule or a skill named from a plugin is found in Claude Code's list of installed plugins

Status: proposed (shaping `shape-req-d24f`, 2026-12-28); accepted when its specs merge.
Extends: ADR 0002 (one resolver; its amendment of 2026-12-26, `named.py`).
Features: `rules-and-skills-from-a-plugin`, `setup-offers-the-harness`.

## Context

A role's `rules` and `skills` name paths, or a skill's name looked up in `[skills] paths` (`runwright/named.py`). A
plugin has no path to name: its folder holds its version. Observed with Claude Code 2.1.358, on the director's machine
and in an isolated `CLAUDE_CONFIG_DIR` where `mainstay@bdridi` was installed from GitHub:

- `<CLAUDE_CONFIG_DIR or ~/.claude>/plugins/installed_plugins.json` is `{"version": 2, "plugins": {"<plugin>@<marketplace>":
  [entry, ...]}}`; an entry holds `scope` (`user`, `project`), `installPath`, `version`, and `projectPath` when its
  scope is a project's;
- the folders of former versions stay beside the installed one (`runwright`: `0.88.0` to `0.89.2`, `installPath` on the
  last);
- a plugin whose `plugin.json` has no `version` gets a folder named after its commit, `mainstay/4f534ebdbdd0-cbc8a597`:
  no order can be read from the folders' names, so "the newest folder", which the launcher uses for `runwright`, does not
  work here;
- a disabled plugin keeps its entry and its folder;
- `claude plugin install <plugin>@<marketplace>` runs from a shell without a question: code 0 when it installs and when
  the plugin is already installed, code 1 with the reason when the plugin is unknown to the marketplace or the
  repository cannot be reached;
- `claude plugin marketplace add bdridi/agent-plugins` answers code 0 when the marketplace is already known; with no
  plugin installed, the list does not exist;
- `claude plugin list --json` gives the same `installPath`, at the cost of starting Claude Code.

The run is at 500 lines of its 500-line ceiling.

## Decisions

1. **The writing.** An entry of `rules` or `skills` is *from a plugin* when it reads
   `<plugin>:<what>` or `<plugin>@<marketplace>:<what>`, the part before the first `:` being a plugin's name (letters,
   digits, `.`, `_`, `-`, starting with a letter or a digit), with an optional `@<marketplace>`. So an entry that
   starts with `/`, `~` or `.` is a path as before, and so is one whose first `:` comes after a `/`. A relative path
   whose first folder holds a `:` is written `./<path>`.
   - **A rule**: `<what>` is a path inside the plugin's folder, a file or a folder (`mainstay:rules/tdd`).
   - **A skill**: `<what>` is the skill's name, its folder being `skills/<what>/` in the plugin (`mainstay:tdd`).
     The name the turn is given is `<plugin>:<what>`, the one Claude Code gives it, never with the marketplace.
   - `<what>` never leaves the plugin's folder: an entry that does is not found in that plugin.
2. **Two plugins of one name are told apart by the marketplace**, as Claude Code does: `mainstay@bdridi:rules/tdd`.
   The short writing is read when one installed plugin has that name; with two, nothing is read for the entry and the
   warning names both and asks for the long writing. Runwright never picks one.
3. **The folder is read from Claude Code's own list**, `installed_plugins.json`, and only when an entry names a
   plugin, each time the resolver runs: `installPath` of the entry of scope `user`. No cache, no walk of the plugins'
   folders, no version in the config. A disabled plugin is read: the director's config names it. A plugin installed
   for a project only is not read, and the warning says to install it for the user: the machine's file serves every
   project, and the checks of the machine (`doctor`, the first-mate) have no project to look it up for.
4. **Where it lives.** A new module, `runwright/installed_plugins.py`, has one purpose: where Claude Code has installed
   a plugin (the folder, or why there is none: not installed, installed for a project only, two of that name, a list that
   cannot be read or whose `version` is not 2). `named.py` alone calls it, and turns the entry into the base folder its existing functions
   already read from. `roles.prompt`, `instructions.describe`, the fingerprint, `doctor` and the launch read `named.py`
   as before and learn nothing new. It is not a port: `named.py` holds no ports, and giving it some would grow the
   engine's call. It is tested with `CLAUDE_CONFIG_DIR` set to a folder of the test.
5. **The engine does not grow.** `engine.py` imports neither `named.py` nor the new module; `roles.py`, shared, does.
   `tests/test_engine_budget.py` keeps its count.
6. **The resolver stays runnable under Python 3.11** (ADR 0005): the new module is read by `runwright instructions` in a
   cloud session. A list that is absent there is a plugin that is not installed, never an error.
7. **Never silent.** Every reason of decision 4 is a problem of `named.py`, `(finding, remedy)`: `doctor` warns of it,
   a launch journals it in `unread` and prints it, the prompt holds only what was found.
8. **The fingerprint** keeps the form of ADR 0002: `named:<role>/rules/<id>.md` and
   `named:<role>/skills/<plugin>:<what>/SKILL.md`, with the hash of the content. Neither the folder nor the plugin's
   version is written: an upgrade that changes no text changes no hash.
9. **The example is still data** (`config/example.toml`), and it now names the plugin `mainstay`: its folders
   `rules/<cluster>/` and `skills/<skill>/` are a contract with bdridi/harness (folder `kit/`) and with the marketplace
   bdridi/agent-plugins (the name `mainstay`). Renaming one of them there is a warning on every machine at its next
   update of the plugin.
10. **Attaching the example is a command, the installation is the skill's.** Making the example's `rules` and
    `skills` active in the machine's file is done by `runwright/config_file.py`, behind a `runwright config` option: it
    writes the values the example gives today (a commented line of an older file may still name `~/harness`), only when
    no role of the file names a rule or a skill, only when every entry it would write can be read, and only when the
    result parses and equals the file merged with those values; otherwise the file stays as it is. The same module
    says whether the roles are bare, and `runwright setup` prints it. `skills/setup/SKILL.md` holds the question, `claude plugin install
    mainstay@bdridi` and the order: install, then attach. The code names no harness and no plugin.

## Refused

- **A path with the version** (`~/.claude/plugins/cache/bdridi/mainstay/<version>/rules/tdd`): read after an upgrade,
  it is the former version, and nothing says so.
- **The newest folder of the cache**, as the launcher does: the folders of a plugin without a version cannot be ordered.
- **`claude plugin list --json` at each prompt**: one start of Claude Code per turn, and no `claude` in every session
  that runs the resolver.
- **A `[plugins]` table that maps a name to a folder**: one more thing to edit by hand at each upgrade.
- **The agent editing `~/.runwright/config.toml` in the setup**: nothing can prove that every other line is unchanged,
  and a second header for a table the file already holds makes the file unreadable for every command.

## Consequences

- Runwright reads a file Claude Code owns and does not document as a contract. A change of its form is a warning that
  names the file (decision 4), never a wrong folder.
- A plugin installed by another agent tool is not found: out of the feature's scope.
- `docs/architecture.md` §5 (the rules and skills a role is named) and §8 (the `config` command) are rewritten by the
  features that build this.

## Amendments

- 2026-12-28, plans written at shaping. Decision 3 first read the entry of the project's folder (`projectPath`) after
  the user's: dropped, since a machine-wide check has no project and would warn of a plugin a project can read. The option
  of decision 10 is `runwright config --attach-example`.
