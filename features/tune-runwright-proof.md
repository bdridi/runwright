# Tune Runwright's own proof: the first kept gain, before launch

Source: the director, interactive shaping of 2026-12-09 (`shape-req-9747`). This is the proof #94's verdict asked for.

## Problem

Runwright's proof (`python3 -m unittest discover -s tests`) took 84.7 s for 1,598 tests on 2026-12-09, and every run
on this repo pays it. The public launch wants to say "Runwright tunes code"; it may only say so with a real result: a
kept, reviewed, merged gain that a stranger can open in the public repo.

## Proposal

Two issues. First this repo declares its bench and guards (a build). Then the director runs `tune` on a second issue.
The score is the suite's duration. Coverage must not drop: a faster suite that tests less is not a gain.

## Criteria

**C1 (bench and guards): what this repo declares.**
The repo's config declares the bench (the suite's duration, in seconds), its test paths (`tests/`), and three guards
that revert a try: a test skipped that was not skipped in the best kept state; the line coverage of `runwright/`
lower than the best kept state's; fewer tests, unless the try is a test removal as `tune` defines it. The coverage
guard stays within the repo's standard-library rule.

**C2 (first tune run): removing a useless test is allowed, never silent.**
A try may remove tests whose behaviour another test already covers, as its own hypothesis. The reviewer reads each
removed test against the one named to cover it. The director sees "−N tests" in the table before the merge.

**C3 (first tune run): the signal.**
Success: at least one kept try, merged by the director after review (trust `review`), with the figures (before, after,
tests, coverage) in the release note and the PR. Those are the only figures the landing page may cite. A run that
reports "no gain above noise" closes the issue as a failed bet, not a bug: the landing page then says nothing about
tuning results.

## Out of scope

- The landing page itself (repo `runwright-site`): it cites this PR's figures once merged.
- Tuning Flownest or anti-murphy.
