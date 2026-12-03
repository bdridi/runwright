Capacity is now per workflow family: building and shaping each have their own lanes per project and per machine, checked at launch and resume, by `doctor`, and shown on the dashboard.
  Set `[capacity.building]` and `[capacity.shaping]` (`lanes`, `machine_lanes`); the old flat `[capacity]` is read as `capacity.building`.
  Shaping runs (`shape`, `frame`, `qualify`) now take a lane; the live `/runwright:shape` session takes none.
  `machine_lanes` is machine-only (default 10): in a project config or a mission's orders it refuses the launch.
  The dashboard shows the lanes in the sidebar and in the new Insights page.
