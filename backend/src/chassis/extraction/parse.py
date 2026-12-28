"""The extractor's answer, validated strictly: all of it is good or none of it is used."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

TYPES = ("decision", "bugfix", "feature", "discovery", "change", "preference")
SUMMARY_FIELDS = ("request", "investigated", "learned", "completed", "next_steps")
MAX_OBSERVATIONS = 12
MAX_TEXT = 300
MAX_FIELD = 1000
TAG_RE = re.compile(r"\(log:\d{4}-\d{2}-\d{2}\)\s*$")
TARGET_RE = re.compile(r"^[\w][\w./-]*\.md$")
FENCE_RE = re.compile(r"^```(?:json)?\s*\n(.*)\n```\s*$", re.DOTALL)


class InvalidExtraction(ValueError):
    """The answer is not what the prompt asked for; the message says what is wrong."""


@dataclass(frozen=True)
class Observation:
    type: str
    text: str
    target: str | None


@dataclass(frozen=True)
class Extraction:
    observations: tuple[Observation, ...]
    summary: dict[str, str]
    dropped: tuple[str, ...] = ()


def load_json(answer: str) -> Any:
    """The JSON value of *answer* (one fence around it is fine), or :class:`InvalidExtraction`."""
    text = answer.strip()
    fenced = FENCE_RE.match(text)
    if fenced:  # one fence around the object is a habit of models; nothing else is tolerated
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except ValueError as exc:
        raise InvalidExtraction("not JSON") from exc


def parse(answer: str) -> Extraction:
    """The observations and the summary of *answer*, or :class:`InvalidExtraction`."""
    data = load_json(answer)
    if not isinstance(data, dict) or set(data) != {"observations", "summary"}:
        raise InvalidExtraction("expected an object with observations and summary")
    value = data["observations"]
    if not isinstance(value, list):
        raise InvalidExtraction("observations must be a list")
    summary = data["summary"]
    if not isinstance(summary, dict):
        raise InvalidExtraction("summary must be an object")
    dropped: list[str] = []
    observations: list[Observation] = []
    for index, item in enumerate(value):
        if index >= MAX_OBSERVATIONS:
            dropped.append(f"observation {index}: over the limit of {MAX_OBSERVATIONS}")
            continue
        try:
            observations.append(_observation(item, index))
        except InvalidExtraction as exc:
            dropped.append(str(exc))
    return Extraction(tuple(observations), _summary(summary, dropped), tuple(dropped))


def _observation(item: Any, index: int) -> Observation:
    where = f"observation {index}"
    if not isinstance(item, dict) or set(item) != {"type", "text", "target"}:
        raise InvalidExtraction(f"{where}: expected type, text and target")
    kind, text, target = item["type"], item["text"], item["target"]
    if kind not in TYPES:
        raise InvalidExtraction(f"{where}: unknown type")
    if not isinstance(text, str) or not text.strip() or "\n" in text or "\r" in text:
        raise InvalidExtraction(f"{where}: text must be one non-empty line")
    if len(text) > MAX_TEXT:
        raise InvalidExtraction(f"{where}: text is too long")
    if not TAG_RE.search(text):
        raise InvalidExtraction(f"{where}: text does not end with (log:YYYY-MM-DD)")
    if target is not None and (
        not isinstance(target, str) or not TARGET_RE.match(target) or ".." in target.split("/")
    ):
        raise InvalidExtraction(f"{where}: bad target")
    return Observation(kind, text.strip(), target)


def _summary(value: dict[str, Any], dropped: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in SUMMARY_FIELDS:
        text = value.get(field)
        if isinstance(text, str) and len(text) <= MAX_FIELD:
            out[field] = text.strip()
        else:
            out[field] = ""
            dropped.append(f"summary.{field}: dropped")
    return out
