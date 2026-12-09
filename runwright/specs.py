"""Where a project's specs live: their root (`[specs] dir`), and the one line every reader of the specs is given."""

import posixpath


def root(config: dict) -> str:
    """The root of the specs, relative to the home repo's folder; "." is that folder itself."""
    return config["specs"]["dir"]


def line(root: str) -> str:
    """Where to write and read the specs under this root."""
    feature, capability = (posixpath.normpath(posixpath.join(root, folder, "<slug>.md"))
                           for folder in ("features", "capabilities"))
    return (f"Specs: root `{root}` ([specs] dir), from the home repo's folder: a feature in `{feature}`, "
            f"a capability in `{capability}`.")
