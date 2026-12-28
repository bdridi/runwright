A role's `rules` and `skills` can name an installed Claude Code plugin (`<plugin>:<path>`, `<plugin>:<skill>`): each run reads the version installed, and `runwright doctor` warns of a plugin it cannot read.
  A relative path whose first folder holds a `:` is now written `./<path>`.
