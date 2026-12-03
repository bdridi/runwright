The default trust level is now `review`, not `full`: the merge waits for the director.
  Behaviour change for every project that relied on the default: set `[trust] default = "full"` in
  `.runwright/config.toml`, or the issue's `Trust` field, to merge without the director. `runwright file-issue
  --trust full` is now refused unless the project's default is `full`.
