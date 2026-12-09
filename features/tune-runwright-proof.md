# Tune Runwright's own proof: the first kept gain, before launch

Source: the director, interactive shaping of 2026-12-09 (`shape-req-9747`). This is the proof #94's verdict asked for.

## Problem

Runwright's proof (`python3 -m unittest discover -s tests`) took 84.7 s for 1,598 tests on 2026-12-09, and every run
on this repo pays it. The public launch wants to say "Runwright tunes code"; it may only say so with a real result: a
kept, reviewed, merged gain that a stranger can open in the public repo.

## Proposal

This repo declares a bench and its guards, then runs `tune` on this issue. The score is the suite's duration. Coverage
must not drop: a faster suite that tests less is not a gain.

## Criteria

**C1: the bench and its guards.**
The bench measures the suite's duration, base and candidate measured alternately, as a median with its spread. The
guards revert a try when: a test is skipped that was not skipped on the base; the line coverage of `runwright/` drops
below the base's; the number of tests drops without the try being a test removal (C3 of #tune-loop).

**C2: removing a useless test is allowed, never silent.**
A try may remove tests whose behaviour another test already covers, as its own hypothesis. The reviewer reads each
removed test against the one named to cover it. The director sees "−N tests" in the table before the merge.

**C3: the signal.**
The run ends with at least one kept try whose gain is above the bench's spread, and the director merges it after
review (trust `review`). The release note gives the figures (before, after, tests, coverage) and the PR link: those
are the only figures the landing page may cite.

## Out of scope

- The landing page itself (repo `runwright-site`): it cites this PR's figures once merged.
- Tuning Flownest or anti-murphy.
