---
name: feedback
description: Sends feedback about Runwright from a machine whose GitHub account cannot write to Runwright's repo, as a public issue in a fixed format, shown to the director before anything leaves. Use as `/runwright:feedback "<what you want to say>"`, or when `runwright file-issue` refuses and names `runwright feedback`.
usage: '/runwright:feedback "<what you want to say>"'
examples:
  - '/runwright:feedback "the proof passes without running the tests"'
---

# feedback

You write the sentences; `runwright feedback` holds the format, the checks and the sending. What you send is **public**: an issue of the repo of Runwright's defects, which starts nothing until the director of Runwright sets it `ready`. Never send it any other way (no `gh issue create`, no `gh issue comment`).

1. **Write**, in English, in files of a temporary folder (`mktemp -d`), never in a repo: what was seen, what should have happened and, when you know them, the steps to reproduce. Pick the kind (`defect`, `idea` or `question`) and a title of one sentence. Leave out the names of the projects of this machine, folder paths, email addresses, and anything about a client.
2. **Preview**: `runwright feedback --kind <kind> --title "<sentence>" --seen-file seen.md --expected-file expected.md [--reproduce-file steps.md] [--run <id>]`. Nothing is sent. With `--run`, the run's workflow, node and cause of escalation are added, never its journal. When it refuses for a private detail, reword and preview again (run again without `--run` when it says so).
3. **Show** the director the whole output as it is: the target (a new issue, or a comment on the issue that already holds this defect) and the exact text, neither shortened nor reworded.
4. **Wait for their yes.** No yes, nothing is sent: a silence is not one.
5. **Send**: the same command, on the same files, with `--confirm <code>`, the code the preview printed. Give the director the link it prints. When it shows a new preview instead (the text or its target changed), go back to step 3. A new preview needs a new yes.

When the sending fails, it says the text may have been sent: look at the issues of that repo before trying again.
