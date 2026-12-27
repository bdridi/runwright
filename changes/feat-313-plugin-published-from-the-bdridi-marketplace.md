The plugin is published from the `bdridi` marketplace: `claude plugin install runwright@bdridi`.
    **Breaking**: the repo's own marketplace no longer lists `runwright` (it keeps `runwright-shape`). Reinstall once:
    `claude plugin uninstall runwright@runwright`, `claude plugin marketplace add bdridi/agent-plugins`,
    `claude plugin install runwright@bdridi`, then `runwright upgrade`. Later updates:
    `claude plugin marketplace update bdridi`, then `claude plugin update runwright@bdridi`.
