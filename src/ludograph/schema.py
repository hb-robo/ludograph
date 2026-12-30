"""The Ludograph ontology. Every record in data/ is validated against these models."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]

_DAY = r"-?\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?"


def date_bounds(date: str) -> tuple[int, int]:
    """The earliest and latest day a date can mean, as integers that sort by time."""

    def day(text: str, month: int, day_of_month: int) -> int:
        sign = -1 if text.startswith("-") else 1
        year, *rest = (int(part) for part in text.lstrip("-").split("-"))
        month, day_of_month = [*rest, *[month, day_of_month][len(rest):]]
        return sign * year * 10000 + month * 100 + day_of_month

    start, _, end = date.partition("/")
    return day(start, 1, 1), day(end or start, 12, 31)


def years(date: str) -> str:
    """'1953-04/1954' -> '1953-1954', '-0799' -> '800 BCE'."""
    numbers = [int(part[:5] if part[0] == "-" else part[:4]) for part in date.split("/")]
    labels = [str(n) if n > 0 else f"{1 - n} BCE" for n in numbers]
    return "-".join(dict.fromkeys(labels))


def _in_order(date: str) -> str:
    earliest, latest = date_bounds(date)
    if earliest > latest:
        raise ValueError("a date range must run from earlier to later")
    return date


# A subset of ISO 8601-2: a year, year-month or full date, or two of them as a
# range ("1508/1512") for work that took years or can only be dated roughly.
# Years BCE are negative and count from 0, so 800 BCE is "-0799".
PartialDate = Annotated[
    str, Field(pattern=rf"^{_DAY}(/{_DAY})?$"), AfterValidator(_in_order)
]


class Medium(StrEnum):
    """The form a work is presented in. Hybrids take the closest one."""

    ARCHITECTURE = "architecture"
    COMICS = "comics"
    DANCE = "dance"
    FILM = "film"  # includes animation
    GAME = "game"  # video, board, card and role-playing
    LITERATURE = "literature"
    MUSIC = "music"
    PAINTING = "painting"  # includes drawing and printmaking
    PHOTOGRAPHY = "photography"
    SCULPTURE = "sculpture"  # includes installation
    TELEVISION = "television"  # includes web series
    THEATRE = "theatre"  # includes opera, musicals and performance art


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(StrEnum):
    """What a claim rests on, strongest first. The order is the grade.

    Code can show that one work was built from another without anybody saying so.
    Every other grade is about who is speaking.

    It grades the speaker, not the publication: an interview quoted in a magazine
    is still the maker, but a paraphrase of one is only reported.
    """

    CODE = "code"  # the works' own code or files show it; for forks only
    MAKER = "maker"  # whoever made this part of the work says so
    TEAM = "team"  # someone else on the work says so: in the room, but not their part
    REPORTED = "reported"  # someone outside passes on how the work was made
    # Someone outside read it off the finished work: a critic, cited in `source`,
    # or the contributor, with no source.
    INFERRED = "inferred"

    def at_least(self) -> list["Evidence"]:
        """This grade and everything stronger."""
        grades = list(Evidence)
        return grades[: grades.index(self) + 1]


class Claim(Record):
    """An edge that somebody asserts, so it has to say why we believe it."""

    evidence: Evidence
    said_by: Id | None = None  # the maker speaking, for the top two grades
    source: Id | None = None
    # The sentence that supports this, word for word. The only thing a reader can
    # check when the source is paywalled or gone. Short, because it is their text.
    quote: Annotated[str, Field(max_length=300)] | None = None
    note: str | None = None

    @model_validator(mode="after")
    def cited_unless_inferred(self):
        if self.quote is not None and self.source is None:
            raise ValueError("a quote needs a source")
        if self.evidence is not Evidence.INFERRED and self.source is None:
            raise ValueError(f"evidence '{self.evidence}' needs a source")
        return self

    @model_validator(mode="after")
    def speaker_is_named(self):
        first_hand = self.evidence in (Evidence.MAKER, Evidence.TEAM)
        if first_hand and self.said_by is None:
            raise ValueError(f"evidence '{self.evidence}' needs 'said_by'")
        if not first_hand and self.said_by is not None:
            raise ValueError(f"'said_by' is for people on the work, not '{self.evidence}'")
        return self


def _not_code(claim: Claim) -> Claim:
    if claim.evidence is Evidence.CODE:
        raise ValueError("evidence 'code' is for a fork, not a concept")
    return claim


class Uses(Claim):
    """Work -> Concept. Says nothing about where the work got the idea."""

    concept: Id
    since: Id | None = None  # version that introduced it; default is the first
    _no_code = model_validator(mode="after")(_not_code)


class InfluenceKind(StrEnum):
    INFLUENCE = "influence"  # took something from it
    ADAPTATION = "adaptation"  # retells or remakes it: film of a novel, cover, remake
    QUOTATION = "quotation"  # contains a recognisable piece of it: sample, collage
    FORK = "fork"  # built from a copy of its code or files, then changed


class Element(Claim):
    """One concept that an influence passed on.

    It rests on the link it sits under, so unlike the link it can be inferred.
    """

    concept: Id
    _no_code = model_validator(mode="after")(_not_code)


class Influence(Claim):
    """Work -> earlier Work or Maker, in any medium. Never inferred from shared concepts.

    "My film is inspired by that book" is complete without saying what was taken.
    `elements` adds that, each with evidence of its own.
    """

    work: Id | None = None
    maker: Id | None = None  # when the source names a person, not a work
    kind: InfluenceKind = InfluenceKind.INFLUENCE
    since: Id | None = None
    elements: list[Element] = []

    @property
    def target(self) -> str:
        return self.work or self.maker

    @model_validator(mode="after")
    def one_target(self):
        if (self.work is None) == (self.maker is None):
            raise ValueError("influence needs either a work or a maker")
        if self.maker is not None and self.kind is not InfluenceKind.INFLUENCE:
            raise ValueError(f"'{self.kind}' needs a work, not a maker")
        return self

    @model_validator(mode="after")
    def code_shows_forks(self):
        if self.evidence is Evidence.CODE and self.kind is not InfluenceKind.FORK:
            raise ValueError(f"evidence 'code' is for a fork, not '{self.kind}'")
        return self

    @model_validator(mode="after")
    def never_inferred(self):
        if self.evidence is Evidence.INFERRED:
            raise ValueError("influence cannot be inferred, even by a critic")
        return self


class Version(Record):
    """A dated state of a work: a release, edition, premiere or cut."""

    id: Id
    date: PartialDate


class Maker(Record):
    """A person, group or studio."""

    id: Id
    name: str


class Credit(Record):
    """Who made a work, and which of its concepts are theirs."""

    maker: Id
    role: str | None = None
    # "all" is for a sole author. Left out means nobody has said, and then nothing
    # is attributed: a designer does not get the credit for the music.
    concepts: Literal["all"] | Annotated[list[Id], Field(min_length=1)] | None = None
    source: Id | None = None

    @model_validator(mode="after")
    def cited_if_specific(self):
        if self.concepts is not None and self.source is None:
            raise ValueError("a credit for concepts needs a source")
        return self


class Work(Record):
    id: Id
    name: str
    medium: Medium
    description: str | None = None
    makers: list[Credit] = []
    versions: list[Version] = Field(min_length=1)  # oldest first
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
    # Where the concept could apply at all. Required, so that reaching across media
    # is a decision and not a default.
    media: Literal["any"] | Annotated[list[Medium], Field(min_length=1)]
    variant_of: Id | None = None  # a work using the variant also uses the parent

    def applies_to(self, medium: Medium) -> bool:
        return self.media == "any" or medium in self.media


class SourceKind(StrEnum):
    INTERVIEW = "interview"  # includes talks and commentaries
    REVIEW = "review"  # includes criticism
    ARTICLE = "article"
    BOOK = "book"
    CODE = "code"  # source code or other files of a work
    REFERENCE = "reference"  # encyclopedias, museum and archive pages


class Source(Record):
    """Something published about works. Worth recording before any claim cites it."""

    id: Id
    title: str
    url: str
    # A saved copy that shows the text. A capture of a login page does not count.
    archived: Annotated[str, Field(pattern=r"^https://")] | None = None
    paywalled: bool = False
    kind: SourceKind
    author: str | None = None
    published: PartialDate | None = None
    about: list[Id] = []  # works it discusses; ones it is cited for are found anyway
    # Works it likens to each other without saying how. Kept for the record and
    # never used in a query. If it says how, tag that concept on the works instead.
    compares: list[Annotated[list[Id], Field(min_length=2)]] = []
