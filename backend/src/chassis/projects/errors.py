"""Errors the project registry raises and the layers above catch."""

from __future__ import annotations


class ProjectNotFound(LookupError):
    """No registered project has this id."""


class TrustChoiceNeeded(ValueError):
    """Adding a folder needs the person's trust choice, always."""


class ProjectRestricted(ValueError):
    """The project is Restricted: its checks cannot be accepted."""


class ProjectIdTaken(ValueError):
    """Another registered project already carries this memory id."""

    def __init__(self, name: str) -> None:
        super().__init__(f"this memory belongs to {name}: it cannot be imported here")
        self.name = name


class CopiedProject(ValueError):
    """The folder is a copy of a registered project: it needs its own id and name first.

    A folder whose memory carries the id of a registered project whose own folder is still there
    is a copy, not a moved project: registering it as it is would duplicate the id.
    """

    def __init__(self, name: str) -> None:
        super().__init__(f"this folder is a copy of {name}: it needs a name of its own")
        self.name = name
