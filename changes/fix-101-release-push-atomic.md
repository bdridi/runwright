A release run whose push is refused no longer leaves an orphan tag: `main` and the tag are pushed atomically, and if `main` moved meanwhile the next release run releases the fragments
