"""Snapshot-local records. None means the source didn't establish that fact."""
from dataclasses import dataclass
from datetime import date
from uuid import UUID


@dataclass(frozen=True)
class Job:
    key: str
    title: str
    employer: str
    started: date | None
    ended: date | None
    current: bool | None


@dataclass(frozen=True)
class Passage:
    key: str
    job: str | None
    source: str
    observed: date
    body: str


@dataclass(frozen=True)
class Person:
    key: str
    city: str | None
    history_complete: bool
    tags: tuple[str, ...] | None
    contact_allowed: bool | None
    jobs: tuple[Job, ...] = ()
    passages: tuple[Passage, ...] = ()


@dataclass(frozen=True)
class Directory:
    snapshot: UUID
    as_of: date
    people: tuple[Person, ...]
