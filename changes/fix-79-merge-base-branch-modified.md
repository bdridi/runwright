A merge refused with "Base branch was modified" no longer escalates `action.error`: `merge` updates the branch and returns `base_modified`, and the shipped workflows retry it, twice at most.
    After `base_modified`, the run goes through `wait_ci` and `merge_gate` again (`frame` and `shape`, without CI, replay `merge`).
    A project workflow that does not handle `base_modified` escalates `merge.base_modified`.
    The signature of an `action.error` defect now carries the start of its message; defects closed under the old `action.error@<workflow>.<node>` signature no longer match.
