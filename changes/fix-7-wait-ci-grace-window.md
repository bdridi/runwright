`wait_ci` no longer reads a new pull request's empty check list as "no CI": it reads again during a grace window (`[ci] grace_seconds`, 60 by default) before letting the merge proceed
