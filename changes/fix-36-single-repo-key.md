Without `[[repos]]`, the single repo is now named after the GitHub repository of `project`, not after the clone's folder (the folder name is only used when `project` is empty).
  Runs already launched under the folder name keep that key until they end. Issue blocks `repos = [...]` that name the folder must now use the repository name.
