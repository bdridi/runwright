The specs of a project live under a configurable root, `[specs] dir`, `specs` by default: features in `specs/features/`, capabilities in `specs/capabilities/`.
  `[specs] dir = "."` keeps them at the root of the home repo's folder; shaping, `runwright instructions` and `runwright workspace` say where they go.
  Shaping stops, and writes nothing, on a project with `features/` or `capabilities/` at its root, no `specs/` folder and no `[specs] dir`: set it, or move them into `specs/`.
  Runwright's own specs moved from `features/` to `specs/features/`. A project that keeps its specs at the root, FlowNest first, sets `[specs] dir = "."` after upgrading.
