"""What a public text must not hold: a registered project, the path of a folder, an email address
(docs/architecture.md §8.2.1).
"""

import re

from runwright.config import registry_aliases
from runwright.defects import message_slug

# a folder is absolute with at least two parts, under `~`, a `file://` URL or a Windows drive: a URL's path, a relative
# path, a slash command and a closing tag are none of these
_FOLDER = re.compile(r"(?:file://|(?<![\w/.~<-])/[\w.@+-]+/|(?<![\w/])~[\w.-]*/|\b[A-Za-z]:\\)\S*")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def project_names(config: dict, home: str, run_project: str | None = None) -> list[str]:
    """The names of the registered projects and of the run's one, but for those of `home`, which is public."""
    aliases = registry_aliases(config)
    projects = [*aliases, *([run_project] if run_project else [])]
    private = {name for project in projects for name in _names_of(project, aliases)}
    public = {name.casefold() for name in _names_of(home, aliases)}
    return sorted(name for name in private if name.casefold() not in public)


def find(texts: dict[str, str], names: list[str], signature: str = "") -> list[str]:
    """One line per private detail, with its place; `texts` are the public texts by the name of their place.

    A signature looks like an email address (`repos.unknown@build.code`): the feedback's own one is not searched as one.
    """
    return [f"{place}, line {number}: {detail}"
            for place, text in texts.items()
            for number, line in enumerate(text.splitlines(), start=1)
            for detail in _details(line, names, signature)]


def _names_of(project: str, aliases: dict) -> list[str]:
    alias = aliases.get(project)
    return [project, project.rsplit("/", 1)[-1], *([alias] if alias else [])]


def _details(line: str, names: list[str], signature: str) -> list[str]:
    without_signature = line.replace(signature, "") if signature else line
    return ([f"the project name '{name}'" for name in names if _holds_name(line, name, signature)]
            + [f"the folder path '{path}'" for path in _FOLDER.findall(line)]
            + [f"the email address '{email}'" for email in _EMAIL.findall(without_signature)])


def _holds_name(line: str, name: str, signature: str) -> bool:
    """A signature writes a name its own way, without digits nor `_`: `web_app` is `web-app` there."""
    slug = message_slug(name)
    in_the_signature = signature and signature in line and slug and _holds_word(signature, slug)
    return _holds_word(line, name) or bool(in_the_signature)


def _holds_word(line: str, word: str) -> bool:
    # `_` ends a word too: it is how markdown writes emphasis
    return re.search(rf"(?<![^\W_]){re.escape(word)}(?![^\W_])", line, re.IGNORECASE) is not None
