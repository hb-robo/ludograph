"""The Ludograph ontology. Every record in data/ is validated against these models."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
# Year, year-month or full date: old games often have no exact release date.
PartialDate = Annotated[str, Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(StrEnum):
    CREATOR = "creator"  # the source is a developer saying it themselves
    SECONDARY = "secondary"  # the source is someone else reporting it
    INFERRED = "inferred"  # a contributor's own judgement


class Claim(Record):
    """An edge that somebody asserts, so it has to say why we believe it."""

    evidence: Evidence
    source: Id | None = None
    note: str | None = None

    @model_validator(mode="after")
    def cited_unless_inferred(self):
        if self.evidence is not Evidence.INFERRED and self.source is None:
            raise ValueError(f"evidence '{self.evidence}' needs a source")
        return self


class Uses(Claim):
    """Game -> Concept. Says nothing about where the game got the idea."""

    concept: Id
    since: Id | None = None  # release that introduced it; default is the first


class Influence(Claim):
    """Game -> earlier Game. Never inferred from shared concepts."""

    game: Id
    concept: Id | None = None  # what was borrowed, when the source says
    since: Id | None = None

    @model_validator(mode="after")
    def never_inferred(self):
        if self.evidence is Evidence.INFERRED:
            raise ValueError("influence cannot be inferred, it needs a source")
        return self


class Release(Record):
    id: Id
    date: PartialDate


class Game(Record):
    id: Id
    name: str
    description: str | None = None
    releases: list[Release] = Field(min_length=1)  # oldest first
    # A stub is only here to be pointed at. It has no concepts yet, so it is
    # left out of similarity.
    stub: bool = False
    historical_genres: list[str] = []  # footnote only, never used in queries
    uses: list[Uses] = []
    influenced_by: list[Influence] = []


class Concept(Record):
    id: Id
    name: str
    definition: str
    variant_of: Id | None = None  # a game using the variant also uses the parent


class Source(Record):
    id: Id
    title: str
    url: str
