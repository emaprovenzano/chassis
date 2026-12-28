"""Fixed-schema memory files: user ``profile.md`` / ``preferences.md`` and project ``project.md``.

Sections are the ``## `` headings; the text under a section is free (fact lines with the usual
tags). Headings follow the user's language and the validator accepts both language variants of
the same schema, never a mix.
"""

from __future__ import annotations

from datetime import date

from ..core.userdirs import UI_LANGUAGES
from .parser import split_frontmatter

LANGUAGES = UI_LANGUAGES  # every fixed-schema file has its headings in each of them

SCHEMAS: dict[tuple[str, str], dict[str, tuple[str, ...]]] = {
    ("user", "profile.md"): {
        "en": ("Identity", "Environment", "Tools and accounts", "Expertise"),
        "it": ("Identità", "Ambiente", "Strumenti e account", "Competenze"),
    },
    ("user", "preferences.md"): {
        "en": ("Communication", "Work style", "Safety"),
        "it": ("Comunicazione", "Stile di lavoro", "Sicurezza"),
    },
    ("project", "project.md"): {
        "en": ("Purpose",),
        "it": ("Scopo",),
    },
}

DESCRIPTIONS = {
    ("user", "profile.md"): {
        "en": "Who the user is: identity, environment, tools and accounts, expertise",
        "it": "Chi è l'utente: identità, ambiente, strumenti e account, competenze",
    },
    ("user", "preferences.md"): {
        "en": "How the user wants agents to communicate and work, and what is never allowed",
        "it": "Come l'utente vuole che gli agenti comunichino e lavorino e cosa è vietato",
    },
    ("project", "project.md"): {
        "en": "What this project is and what it is for: its vision",
        "it": "Cos'è questo progetto e a cosa serve: la sua visione",
    },
}


def schema_for(scope: str, rel: str) -> dict[str, tuple[str, ...]] | None:
    return SCHEMAS.get((scope, rel))


def violations(scope: str, rel: str, text: str) -> list[str]:
    """Why *text* does not follow the schema of ``scope/rel`` (empty list: fine or no schema)."""
    schema = schema_for(scope, rel)
    if schema is None:
        return []
    _, body, _ = split_frontmatter(text)
    headings: list[str] = []
    problems: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            headings.append(line[3:].strip())
        elif line.startswith("- ") and not headings:
            problems.append(f"fact line before the first section: {line[:40]!r}")
    if len(set(headings)) != len(headings):
        problems.append("a section appears twice")
    for expected in schema.values():
        if set(headings) == set(expected):
            return problems
    shown = " / ".join(", ".join(expected) for expected in schema.values())
    unknown = [h for h in headings if not any(h in expected for expected in schema.values())]
    if unknown:
        problems.append(f"unknown section(s): {', '.join(unknown)}")
    else:
        problems.append("missing section(s) or mixed languages")
    problems.append(f"expected exactly: {shown}")
    return problems


def template(scope: str, rel: str) -> str:
    """The empty file for ``scope/rel``: English headings, frontmatter, empty sections."""
    schema = SCHEMAS[(scope, rel)]
    name = rel.removesuffix(".md")
    kind = "user" if scope == "user" else "project"
    sections = "\n".join(f"## {heading}\n" for heading in schema["en"])
    return (
        f"---\nname: {name}\ntype: {kind}\ndescription: {DESCRIPTIONS[(scope, rel)]['en']}\n"
        f"updated: {date.today().isoformat()}\n---\n{sections}"
    )
