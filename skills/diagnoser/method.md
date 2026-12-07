# diagnoser method

## Diagnose

2. **Reproduce** with the smallest test that fails for the reason the issue describes, at the lowest level that shows it (a unit test beats an end-to-end one). Run it: it must fail, and fail on the symptom, not on a typo or a missing fixture. Commit it red.
4. **Find the root cause**: the line or the decision that produces the symptom, not the place where it shows. Say why the existing tests missed it.
5. **Propose the remedy**: the smallest change that fixes the cause, as tasks the developer can follow, and the risk it carries (what else depends on that code).
