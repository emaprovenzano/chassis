"""``chassis context`` for one project: scan, plan, apply. Used by the CLI and the HTTP routes.

Nothing here calls a model without being asked: the estimate of a step is a separate call, so the
caller shows it and asks first. The plan is ``<state>/context/plan.md`` and what was dealt with is
``<state>/context/handled.json`` (the source hashes), so a later run shows only what is new or
changed.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..core import atomic, tomlfile, userdirs
from ..engines.base import EngineSession
from ..extraction.runner import ask
from ..memory.context import CONTEXT_FILES
from ..memory.repository import MemoryStore
from ..memory.staging import StagingQueue
from ..memory.usermem import UserMemory
from . import plan as plans
from .apply import Applier, Result, convert_prompt, groups
from .closing import Closing, closings
from .plan import is_empty
from .scan import Source, root_has_material, scan, source_text

OpenEngine = Callable[[str, str, Path], Awaitable[EngineSession]]
Choose = Callable[[str, str], tuple[str, str] | None]
RUN_TIMEOUT_S = 300.0
#: A rough token count of a prompt: four characters to a token.
CHARS_PER_TOKEN = 4


def context_files(meta_dir: Path) -> list[Path]:
    """The project's memory and context: ``project.md``, every ``context/*`` file and the areas."""
    files = [Path(meta_dir) / "memory" / "project.md"]
    files += [Path(meta_dir) / "context" / name for name in CONTEXT_FILES]
    files += sorted((Path(meta_dir) / "memory" / "areas").glob("*.md"))
    return files


def context_written(meta_dir: Path) -> bool:
    """Whether the project's memory or context holds more than its empty templates."""
    return any(not is_empty(f) for f in context_files(meta_dir))


class NoModel(RuntimeError):
    """There is no connection to ask (Settings > Memory)."""


class BadSource(ValueError):
    """A path the user gave as a source is not a file or folder."""


class NoPlan(RuntimeError):
    """``apply`` was asked for before any plan exists."""


@dataclass(frozen=True)
class Item:
    source: Source
    #: ``new``, ``changed``, ``handled`` (dealt with already), ``skipped`` (``source.skipped``) or
    #: ``survey`` (the app survey: always listed, the ground truth and not a file to sort).
    state: str


@dataclass(frozen=True)
class Estimate:
    sources: int
    calls: int
    tokens: int
    connection: str = ""
    model: str = ""


class GatherService:
    def __init__(
        self,
        *,
        root: Path,
        meta_dir: Path,
        state_dir: Path,
        store: MemoryStore,
        staging: StagingQueue,
        user: UserMemory,
        claude_dir: Path,
        config_file: Path,
        choose: Choose,
        open_engine: OpenEngine,
        timeout_s: float = RUN_TIMEOUT_S,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._root = Path(root)
        self._meta = Path(meta_dir)
        self._work = Path(state_dir) / "context"
        self._store = store
        self._staging = staging
        self._user = user
        self._claude_dir = Path(claude_dir)
        self._config_file = Path(config_file)
        self._choose = choose
        self._open_engine = open_engine
        self._timeout_s = timeout_s
        self._now = now
        self._handled = plans.Handled(self._work / "handled.json")

    @property
    def plan_file(self) -> Path:
        return self._work / "plan.md"

    # -- scan --------------------------------------------------------------------------------------

    @property
    def _sources_file(self) -> Path:
        return self._work / "sources.json"

    def user_sources(self) -> list[str]:
        """The paths the user added as sources (kept between runs, as plan and apply need them)."""
        try:
            data = json.loads(self._sources_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [p for p in data if isinstance(p, str)] if isinstance(data, list) else []

    def set_sources(self, paths: Sequence[str]) -> list[str]:
        """Keep *paths* (files or folders, ``~`` allowed) as the user's sources, replacing them."""
        kept: list[str] = []
        for given in paths:
            path = Path(given.strip()).expanduser()
            if not given.strip() or not (path.is_file() or path.is_dir()):
                raise BadSource(f"not a file or folder: {given}")
            if str(path.resolve()) not in kept:
                kept.append(str(path.resolve()))
        self._work.mkdir(parents=True, exist_ok=True)
        tmp = self._sources_file.with_name("sources.json.tmp")
        tmp.write_text(json.dumps(kept, indent=1), encoding="utf-8")
        atomic.replace(tmp, self._sources_file)
        return kept

    def add_sources(self, paths: Sequence[str]) -> list[str]:
        return self.set_sources([*self.user_sources(), *paths])

    def sources(self) -> list[Source]:
        return scan(
            self._root, self._meta, self._claude_dir, [Path(p) for p in self.user_sources()]
        )

    def scan(self, everything: bool = False) -> list[Item]:
        """The sources found; those already dealt with (same hash) only with *everything*."""
        done = self._handled.read()
        items = []
        for source in self.sources():
            if source.kind == "survey":
                state = "survey"
            elif source.skipped:
                state = "skipped"
            elif source.label not in done:
                state = "new"
            elif done[source.label][:12] != source.hash[:12]:
                state = "changed"
            else:
                state = "handled"
            if everything or state != "handled":
                items.append(Item(source, state))
        return items

    def has_material(self) -> bool:
        """The project holds something beyond ``.git``, its own meta and what chassis writes."""
        meta = self._meta.resolve()
        return root_has_material(self._root) or any(
            s.kind not in ("survey", "native-memory")
            and not s.skipped
            and not s.path.resolve().is_relative_to(meta)
            for s in self.sources()
        )

    def little_context(self) -> bool:
        """There is something to read, and no memory or context written yet (empty templates)."""
        return self.has_material() and not context_written(self._meta)

    # -- plan --------------------------------------------------------------------------------------

    def _closed(self, sources: list[Source]) -> dict[str, Closing]:
        """The specs among *sources* that are closed (the todo of the meta counts too)."""
        todo = [s for s in sources if s.guess == "todo" and not s.skipped and s.text is None]
        try:
            texts = [(self._meta / "memory" / "todo.md").read_text(encoding="utf-8")]
        except OSError:
            texts = []
        return closings(sources, self._root, "\n".join([*texts, *(source_text(s) for s in todo)]))

    def _to_classify(self, everything: bool) -> tuple[list[plans.Row], list[list[Source]], str]:
        """The rows decided by rule, the batches for the model and the app survey text."""
        sources = self.sources()
        handled = self._handled.read()
        rows, left = plans.routed_rows(
            plans.news(sources, handled, everything), self._meta, self._closed(sources)
        )
        survey = next((s for s in sources if s.kind == "survey"), None)
        alone = not any(s.kind != "survey" and not s.skipped for s in sources)
        fresh = survey is not None and handled.get(survey.label, "")[:12] != survey.hash[:12]
        if survey and alone and (everything or fresh) and self.little_context():
            rows += plans.proposal_rows(survey, self._meta)
        return rows, plans.batches(left), (survey.text or "") if survey else ""

    def _survey(self) -> str:
        return next((s.text or "" for s in self.sources() if s.kind == "survey"), "")

    def estimate_plan(self, everything: bool = False) -> Estimate:
        rows, batches, survey = self._to_classify(everything)
        chars = sum(len(plans.classify_prompt(b, survey)) for b in batches)
        found = self._model() if batches else ("", "")
        count = len(rows) + sum(len(b) for b in batches)
        return Estimate(count, len(batches), chars // CHARS_PER_TOKEN + 1, *found)

    async def plan(self, everything: bool = False) -> list[plans.Row]:
        """Classify the new or changed sources and write the plan file."""
        rows, batches, survey = self._to_classify(everything)
        closed = self._closed(self.sources())
        for batch in batches:
            ids = plans.ids_of(batch)
            answer = await self._ask(plans.classify_prompt(batch, survey))
            for ident, (role, area, reason) in plans.parse_roles(answer, set(ids)).items():
                found = closed.get(ids[ident].label)
                rows.append(plans.row_for(ids[ident], role, area, reason, self._meta, found))
        rows += self._unapplied(rows)
        rows.sort(key=lambda r: r.source)
        self._work.mkdir(parents=True, exist_ok=True)
        self.plan_file.write_text(
            plans.render(rows, f"{self._now():%Y-%m-%d}"), encoding="utf-8", newline="\n"
        )
        return rows

    def _unapplied(self, new: list[plans.Row]) -> list[plans.Row]:
        """Rows of the previous plan not applied yet (and not replaced by *new*): a re-run keeps
        them, edits included, next to the new or changed ones."""
        try:
            old = self.read_plan()
        except NoPlan:
            return []
        replaced = {row.source for row in new}
        done = self._handled.read()
        present = {s.label for s in self.sources()}
        return [
            row
            for row in old
            if row.source not in replaced
            and row.source in present
            and done.get(row.source, "")[:12] != row.hash[:12]
        ]

    def read_plan(self) -> list[plans.Row]:
        try:
            return plans.parse_plan(self.plan_file.read_text(encoding="utf-8"))
        except OSError as exc:
            raise NoPlan("no plan yet: run `chassis context plan`") from exc

    # -- apply -------------------------------------------------------------------------------------

    def _by_label(self) -> dict[str, Source]:
        return {s.label: s for s in self.sources()}

    def estimate_apply(self) -> Estimate:
        rows = self.read_plan()
        found = groups(rows, self._by_label())
        today = f"{self._now():%Y-%m-%d}"
        survey = self._survey()
        chars = sum(len(convert_prompt(t, s, today, survey)) for t, s in found.items())
        names = self._model() if found else ("", "")
        return Estimate(len(rows), len(found), chars // CHARS_PER_TOKEN + 1, *names)

    async def apply(self) -> list[Result]:
        """Carry out the plan; what was dealt with is remembered so it is not listed again."""
        rows = self.read_plan()
        applier = Applier(
            meta=self._meta,
            store=self._store,
            staging=self._staging,
            user=self._user,
            ask=self._ask,
            today=f"{self._now():%Y-%m-%d}",
            survey=self._survey(),
        )
        results = await applier.run(rows, self._by_label())
        hashes = {row.source: row.hash for row in rows}
        self._handled.mark(
            {
                r.source: hashes[r.source]
                for r in results
                if r.status != "failed" and r.source in hashes
            }
        )
        return results

    # -- the model ---------------------------------------------------------------------------------

    def _model(self) -> tuple[str, str]:
        settings = userdirs.extraction_settings(tomlfile.read(self._config_file))
        chosen = self._choose(settings["connection"], settings["model"])
        if chosen is None:
            raise NoModel("no connection to ask: choose one in Settings > Memory")
        return chosen

    async def _ask(self, prompt: str) -> str:
        connection, model = self._model()
        self._work.mkdir(parents=True, exist_ok=True)
        engine = await self._open_engine(connection, model, self._work)
        return (await ask(engine, prompt, self._timeout_s)).text
