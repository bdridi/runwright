# Change fragments

A pull request never edits the version nor `plugins/runwright/release.md`. It adds one file here, named
`<fix|feat>-<issue>-<slug>.md` (for example `fix-12-proof-returns-ok.md`), holding its release note in English:
one line, optionally followed by indented details. The issue number is appended as `(#12)`.

On merge to `main`, the `release` GitHub workflow runs `bin/release`: the version goes up (minor if a fragment is a
`feat`, else patch), the notes become the `## X.Y.Z` section at the top of `plugins/runwright/release.md`, the fragments are deleted,
and the workflow commits, tags `vX.Y.Z` and publishes the GitHub release.
