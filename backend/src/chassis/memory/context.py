"""The project context files (``<meta>/context/``): prose documents, empty until work fills them.

``chassis init`` writes the five files below (front matter and headings only, no model call) and
never overwrites one. Any other file in the folder is the user's (a UI mockup next to
``design-system.md``).
"""

from __future__ import annotations

from datetime import date

CONTEXT_DIR = "context"
DESIGN_SYSTEM = "design-system.md"
#: file name -> (description, section headings)
CONTEXT_FILES: dict[str, tuple[str, tuple[str, ...]]] = {
    "architecture.md": (
        "Components, boundaries and data flow; read for any coding task",
        ("Components", "Boundaries", "Data flow"),
    ),
    "conventions.md": (
        "Project conventions: code style, naming, structure, tests, what is never done; "
        "read at every session start",
        ("Conventions",),
    ),
    "data-schema.md": (
        "Entities, state machines and role matrix, current state only; read for any coding task",
        ("Entities", "State machines", "Roles"),
    ),
    DESIGN_SYSTEM: (
        "Design system: principles, tokens, components, patterns; read for any frontend task",
        (
            "Principles",
            "Tokens",
            "### Colour",
            "### Typography",
            "### Spacing",
            "### Radius",
            "### Elevation",
            "### Motion",
            "Components (name, variants, states, when to use)",
            "Patterns (layout, forms, feedback, empty and error states)",
            "Do / Don't",
            "Mockups (links to files next to this one)",
        ),
    ),  # fmt: skip
    "product-rules.md": (
        "Numbered domain invariants; read for product questions",
        ("Rules",),
    ),
    "roadmap.md": (
        "Phases without dates; read when planning",
        ("Phases",),
    ),
}


def _heading(title: str) -> str:
    return title if title.startswith("###") else f"## {title}"


def template(name: str) -> str:
    """The empty file *name*: front matter plus its section headings."""
    description, headings = CONTEXT_FILES[name]
    sections = "\n".join(_heading(h) + "\n" for h in headings)
    return (
        f"---\nname: {name.removesuffix('.md')}\ndescription: {description}\n"
        f"updated: {date.today().isoformat()}\n---\n{sections}"
    )
