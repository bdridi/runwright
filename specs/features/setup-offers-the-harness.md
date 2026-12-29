# The setup offers the harness to the bare roles

Source: interactive shaping with the director of 2026-12-28 (`shape-req-d24f`).

## Problem

Runwright ships bare: a role has its own skill and its method, and no rule about how software is built
(`named-rules-and-skills.md`). A person who installs it for the first time, with no rules or skills of their own, ends
the installation with five bare roles and nothing on the way says so. The harness Runwright proposes
(https://github.com/bdridi/harness) is offered in one sentence of the README's *Configuration* section, 140 lines below
*Installation*, in a section of the guide placed outside its numbered steps, and in commented lines of a config file
the person has no reason to open. `/runwright:setup` prepares the whole machine and never mentions it.

## Proposal

The offer comes where the person decides, and one yes is enough.

**The setup asks.** At its end, when no role names a rule or a skill in the machine's file, `/runwright:setup` says the
roles are bare and offers the harness: what it is, in one line, with its link. On a yes, the setup does everything:

- it installs the harness's plugin, `mainstay`, from the marketplace `bdridi` (the plugin is left alone when already
  installed; a machine that does not know that marketplace yet gets it on the same yes);
- it makes active, in `~/.runwright/config.toml`, the lines of the five roles of the example (product, architect,
  developer, diagnoser, reviewer), which name the rules and skills from the plugin
  (`rules-and-skills-from-a-plugin.md`);
- it reports one line: the plugin installed, the roles attached, and `runwright instructions --role developer` to see
  what a role reads.

On a no, nothing is installed and nothing is written; the setup says the offer comes back the next time it is run. The
no is not remembered. As soon as one role names a rule or a skill, the director's own or the harness's, the setup asks
nothing and touches nothing: all five at once on a yes, then the director removes a role by editing the file.

**The example names the plugin.** The commented example of the machine's file and of each project's file
(`plugins/runwright/config/example.toml`, written by `runwright config --complete`) names the rules and skills from
the plugin `mainstay`, in place of the paths under `~/harness`: in a new file, what the setup makes active and what a
person uncomments by hand are the same lines. A file written before this feature keeps its commented lines under
`~/harness`, which `runwright config --complete` never rewrites; the setup writes the example's values of today
whatever those lines say.

**The documentation says it on the way.** The README's *Installation* and the numbered steps of
`docs/getting-started.md` say that Runwright ships bare and that the setup offers the harness. *Your own rules and
skills* keeps how to attach any other rules and skills, by a path or from a plugin, and gives both ways to attach the
harness: its plugin, the way of the setup, or a clone named by path, for who wants to change it (director, 2026-12-29).

Runwright still imposes no taste: the skill proposes, the person says yes or no, and the code knows nothing of the
harness but the example file.

## Criteria

**C1: one yes, and the roles read the harness.** `@setup-offers-the-harness-C1`
Given a machine where no role names a rule or a skill, and the plugin `mainstay` not installed, when the person runs
`/runwright:setup` and answers yes to the offer, then `mainstay` is installed, the tables of the five roles are active
in `~/.runwright/config.toml` with the example's rules and skills, every other line of the file is unchanged, and
`runwright instructions --role developer` asks to load the skills `mainstay:tdd` and `mainstay:clean-code` and gives
the rules of the folders `tdd`, `clean-code` and `ddd` of the plugin; `runwright doctor` has no warning about them. Given `mainstay`
already installed, then it is not installed again and the rest is the same. Given a machine that does not know the
marketplace `bdridi`, then the same yes adds it first.

**C2: a no changes nothing, and the offer comes back only while every role is bare.** `@setup-offers-the-harness-C2`
Given the machine of C1, when the person answers no, then no plugin is installed, `~/.runwright/config.toml` is
unchanged, and the setup says the offer comes back at its next run; run again, it offers again. Given a machine whose
config names one rule for the reviewer alone, when the person runs `/runwright:setup`, then nothing about the harness
is asked and the file is unchanged.

**C3: a failed installation leaves the roles as they were.** `@setup-offers-the-harness-C3`
Given the machine of C1 without network, when the person answers yes, then the setup reports that the harness could
not be installed, with the reason and the command to install it by hand, `~/.runwright/config.toml` is unchanged, and
the other steps of the setup are reported as they went.

**C4: the example and the documentation say the same thing as the setup.** `@setup-offers-the-harness-C4`
Given a machine with no config, when `runwright setup` writes `~/.runwright/config.toml`, then the commented table of
the developer names its rules and skills from the plugin `mainstay`, and no line of the file names `~/harness`; a
project's file completed by `runwright config --complete` holds the same lines. Given a machine whose file was written
before and still holds commented lines under `~/harness`, when the person answers yes to the offer, then the active
lines name the plugin, under the role's header made active, and the commented lines under `~/harness` are left as
they were. The README's *Installation* and a
numbered step of `docs/getting-started.md` say the roles ship bare and that `/runwright:setup` offers the harness; no
step asks to clone it. *Your own rules and skills* gives both ways, the plugin first, then a clone named by path, and
says to choose one.

## Out of scope

- `/runwright:init-project`: it asks nothing; the machine's file serves every project, and a project's file keeps the
  commented example.
- The first-mate and the captain: they have no example, and the setup attaches nothing to them.
- The meditations of the harness: the plugin does not import them, and no role's config names them.
- Choosing role by role in the setup, or another harness than the example's.
- A config that already names paths under a clone of the harness: it is read as before and never rewritten.
- The site (branch `gh-pages`, which shares no history with `main`, so no run builds it): the director brings its
  home page and its docs page in line by hand once this is released; the issue lists what to change.
