"""The Stemma ontology. Every record in data/ is validated against these models."""

import hashlib
import json
import math
from datetime import date as Date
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
    for part in date.split("/"):
        year, *rest = part.lstrip("-").split("-")
        if part.startswith("-0000"):
            raise ValueError("write 1 BCE as '0000'")
        if len(rest) == 2:
            sign = -1 if part.startswith("-") else 1
            # Same leap years, moved into the range that Python's dates cover.
            Date(2000 + sign * int(year) % 400, *map(int, rest))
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


FullDate = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")]


class Medium(StrEnum):
    """The form a work is presented in. A label: no rule or score depends on it."""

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


def _mark(what: str, record: Record, leave_out: dict | None = None) -> str:
    """A short code for exactly what a record says, which changes when the record does.

    Defaults are left out, so a new optional field does not change every code.
    """
    said = record.model_dump(mode="json", exclude_defaults=True, exclude=leave_out)
    text = what + json.dumps(said, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


class Evidence(StrEnum):
    """What a claim rests on, strongest first. The order is the grade.

    A work can show some things itself, without anybody saying so. Every other
    grade is about who is speaking.

    It grades the speaker, not the publication: an interview quoted in a magazine
    is still the maker, but a paraphrase of one is only reported.
    """

    CODE = "code"  # the works' own code or files show it; for forks only
    CREDITS = "credits"  # the work's own credits show it; for who made it only
    MAKER = "maker"  # whoever made this part of the work says so
    TEAM = "team"  # someone else on the work says so: in the room, but not their part
    REPORTED = "reported"  # someone outside passes on how the work was made
    # Someone outside read it off the finished work: a critic, cited in `source`,
    # or the contributor, with no source.
    INFERRED = "inferred"

    @property
    def rank(self) -> int:
        """0 is the strongest."""
        return list(Evidence).index(self)


FIRST_HAND = (Evidence.MAKER, Evidence.TEAM)


class Support(Record):
    """One source behind a claim, or against it."""

    evidence: Evidence
    # Stemma keeps both sides of a disagreement and does not pick a winner.
    disputes: bool = False
    said_by: Id | None = None  # the person speaking, for `maker` and `team`
    source: Id | None = None
    # The source repeats another one that nobody has opened yet. Always true of an
    # encyclopedia, so it only needs writing for other kinds.
    secondhand: bool = False
    # The sentences that prove this by themselves, word for word and in their own
    # language. The only thing a reader can check when the source is paywalled or
    # gone. Limited, because it is their text.
    quote: Annotated[str, Field(max_length=500)] | None = None
    # The day the quote was found, word for word, in the page's own text. Until then it
    # may be a paraphrase, so it cannot show that a maker or colleague said it.
    checked: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None = None
    translation: str | None = None  # of the quote, into English
    note: str | None = None  # context only: nothing matches it to the page

    @property
    def grade(self) -> Evidence:
        """What it counts as. First-hand words count as a report until they are checked."""
        if self.evidence in FIRST_HAND and self.checked is None:
            return Evidence.REPORTED
        return self.evidence

    @model_validator(mode="after")
    def cited_unless_inferred(self):
        if self.source is None:
            if self.quote is not None:
                raise ValueError("a quote needs a source")
            if self.evidence is not Evidence.INFERRED:
                raise ValueError(f"evidence '{self.evidence}' needs a source")
            if self.secondhand:
                raise ValueError("'secondhand' describes a source, and there is none")
        if self.checked is not None and self.quote is None:
            raise ValueError("'checked' is for a quote, and there is none")
        if self.translation is not None and self.quote is None:
            raise ValueError("a translation needs the quote it translates")
        return self

    @model_validator(mode="after")
    def speaker_is_named_and_quoted(self):
        if self.evidence in FIRST_HAND:
            if self.said_by is None:
                raise ValueError(f"evidence '{self.evidence}' needs 'said_by'")
            if self.quote is None:
                raise ValueError(f"evidence '{self.evidence}' needs their words in 'quote'; "
                                 "without them it is 'reported'")
        elif self.said_by is not None:
            raise ValueError(f"'said_by' is for people on the work, not '{self.evidence}'")
        return self


class Claim(Record):
    """Something somebody asserts, so it has to say why we believe it."""

    support: list[Support] = Field(min_length=1)

    @property
    def evidence(self) -> Evidence:
        """The best grade behind it. More sources of one grade add nothing."""
        return min((s.grade for s in self.support if not s.disputes), key=lambda e: e.rank)

    @property
    def disputed(self) -> bool:
        return any(s.disputes for s in self.support)

    @model_validator(mode="after")
    def someone_backs_it(self):
        if all(s.disputes for s in self.support):
            raise ValueError("a claim needs support, not only disputes")
        return self

    def _refuse(self, evidence: Evidence, why: str) -> None:
        if any(s.evidence is evidence for s in self.support):
            raise ValueError(why)


class ConceptClaim(Claim):
    concept: Id

    @model_validator(mode="after")
    def spoken_or_read(self):
        self._refuse(Evidence.CODE, "evidence 'code' is for a fork, not a concept")
        self._refuse(Evidence.CREDITS, "evidence 'credits' is for who made a work, not a concept")
        return self


class Uses(ConceptClaim):
    """Work -> Concept. Says nothing about where the work got the idea."""

    since: Id | None = None  # version that introduced it; left out if nobody says
    until: Id | None = None  # last version that had it; left out if it stayed or nobody says


class Depiction(Claim):
    """Work -> Entity: this work's own version of a character, place or thing.

    What is true of it here stays here, concepts included. Jak is silent in his first
    game and speaks in the second, so the concept belongs to the first game's Jak.
    """

    entity: Id
    description: str | None = None  # what it is like in this work
    since: Id | None = None  # version that introduced it; left out if nobody says
    until: Id | None = None  # last version that had it; left out if it stayed or nobody says
    uses: list[Uses] = []  # the work has these too, without tagging them again
    # What it does not have, though another work's version does. Leaving a concept out
    # of both lists only means that nobody has recorded it.
    lacks: list[Uses] = []

    @model_validator(mode="after")
    def evidence_fits(self):
        self._refuse(Evidence.CODE, "evidence 'code' is for a fork, not an entity")
        self._refuse(Evidence.CREDITS, "evidence 'credits' is for who made a work, not an entity")
        return self

    @model_validator(mode="after")
    def concepts_come_and_go_with_it(self):
        for use in [*self.uses, *self.lacks]:
            use.since = use.since or self.since
            use.until = use.until or self.until
        return self


class InfluenceKind(StrEnum):
    INFLUENCE = "influence"  # took something from it
    ADAPTATION = "adaptation"  # retells or remakes it: film of a novel, cover, remake
    QUOTATION = "quotation"  # contains a recognisable piece of it: sample, collage
    FORK = "fork"  # built from a copy of its code or files, then changed
    # Publishes material made for it: a soundtrack album, art book or script. The
    # same material came out again, so this is a link but never an influence.
    RELEASE = "release"


class Element(ConceptClaim):
    """One concept that an influence passed on.

    It rests on the link it sits under, so unlike the link it can be inferred.
    """

    became: Id | None = None  # what it turned into here, if it changed on the way

    @property
    def here(self) -> str:
        """The concept as this work has it. `concept` is what the origin had."""
        return self.became or self.concept

    @model_validator(mode="after")
    def changed(self):
        if self.became == self.concept:
            raise ValueError("leave out 'became' if the concept did not change")
        return self


class Change(StrEnum):
    """What happened to a part on its way into another work. A new title is not a change."""

    UNCHANGED = "unchanged"
    EDITED = "edited"  # cut, extended, slowed down
    REMIXED = "remixed"  # rebuilt from the same recording
    REMADE = "remade"  # recorded, drawn or written again


class PartLink(Claim):
    """One part of the origin that this work reuses, such as a track.

    Named like an element: `part` is what the origin has, `became` what it is here.
    """

    part: Id
    became: Id | None = None  # left out if it is not a listed part of this work
    change: Change | None = None  # left out if nobody says

    @model_validator(mode="after")
    def evidence_fits(self):
        self._refuse(Evidence.CODE, "evidence 'code' is for a fork, not a part")
        self._refuse(Evidence.CREDITS, "evidence 'credits' is for who made a work, not a part")
        return self


class Origin(Record):
    """What exactly an influence drew from, when the source says more than the work's name.

    All of it is about the earlier work: its versions, and its own characters.
    """

    entity: Id | None = None  # the one character, place or thing it drew from
    # The first and last version it could have drawn from. The same one twice is exact.
    since: Id | None = None
    until: Id | None = None

    @model_validator(mode="after")
    def says_something(self):
        if not (self.entity or self.since or self.until):
            raise ValueError("leave out 'origin' if the source only names the work")
        return self


class Influence(Claim):
    """Work -> earlier Work, Series, Maker or person, in any medium. Never inferred from
    shared concepts.

    "My film is inspired by that book" is complete without saying what was taken.
    `elements` adds that, each with support of its own.
    """

    work: Id | None = None
    maker: Id | None = None  # when it drew on someone's work, and the source names no single one
    series: Id | None = None  # when it names a series, and does not say which work
    person: Id | None = None  # when it drew on a real person: an entity of that kind
    kind: InfluenceKind = InfluenceKind.INFLUENCE
    since: Id | None = None  # version that drew from it; left out if nobody says
    # The character, place or thing here that it shaped, if the source is only about that.
    entity: Id | None = None
    origin: Origin | None = None  # left out if the source only names the work
    elements: list[Element] = []
    parts: list[PartLink] = []

    @property
    def target(self) -> str:
        return self.work or self.maker or self.series or self.person

    @property
    def evidence(self) -> Evidence:
        """Whoever says what was taken also says that something was."""
        grades = [super().evidence, *(e.evidence for e in [*self.elements, *self.parts])]
        return min(grades, key=lambda e: e.rank)

    @model_validator(mode="after")
    def one_target(self):
        if sum(t is not None for t in (self.work, self.maker, self.series, self.person)) != 1:
            raise ValueError("influence needs one of a work, a maker, a series or a person")
        if self.person is not None and (self.kind is not InfluenceKind.INFLUENCE or self.parts):
            raise ValueError("a person can only be an influence. If the work shows them, "
                             "put them in 'depicts'")
        if self.person is not None and self.person == self.entity:
            raise ValueError(f"'{self.person}' is there as themselves, so 'depicts' is enough")
        if self.series is not None and (self.kind is not InfluenceKind.INFLUENCE or self.parts):
            raise ValueError("to adapt, quote, fork or release something, name the work, "
                             "not its series")
        if self.maker is not None and self.kind is not InfluenceKind.INFLUENCE:
            raise ValueError(f"'{self.kind}' needs a work, not a maker")
        if self.maker is not None and self.parts:
            raise ValueError("a maker has no parts, so name the work they are from")
        if self.kind is InfluenceKind.RELEASE and self.elements:
            raise ValueError("a release passes on no ideas, so it has no 'elements'")
        return self

    @model_validator(mode="after")
    def evidence_fits(self):
        if self.origin and not self.work:
            raise ValueError("'origin' narrows down a work, and this names none")
        if self.kind is not InfluenceKind.FORK:
            self._refuse(Evidence.CODE, f"evidence 'code' is for a fork, not '{self.kind}'")
        self._refuse(Evidence.CREDITS, "evidence 'credits' is for who made a work, not an influence")
        self._refuse(Evidence.INFERRED, "influence cannot be inferred, even by a critic")
        return self


class Version(Claim):
    """A dated state of a work: a release, edition, premiere, cut or season."""

    id: Id
    date: PartialDate
    name: str | None = None  # what this version is called, like "Season 1"
    known_as: str | None = None  # what the work was called then, if not by its own name
    support: list[Support] = []  # for the date and names; optional, unlike on other claims

    @model_validator(mode="after")
    def someone_backs_it(self):
        if self.support and all(s.disputes for s in self.support):
            raise ValueError("a version needs support, not only disputes")
        return self

    @model_validator(mode="after")
    def evidence_fits(self):
        self._refuse(Evidence.CODE, "evidence 'code' is for a fork, not a version")
        self._refuse(Evidence.CREDITS, "evidence 'credits' is for who made a work, not a version")
        self._refuse(Evidence.INFERRED, "when a version came out cannot be inferred")
        return self

    @property
    def label(self) -> str:
        """'Overwatch 2 Season 1, 2022', or just the year if it has no name."""
        named = " ".join(filter(None, [self.known_as, self.name]))
        return ", ".join(filter(None, [named, years(self.date)]))


class Unreleased(Claim):
    """Nobody outside ever got the work: it was cancelled, lost or kept private."""

    @model_validator(mode="after")
    def evidence_fits(self):
        self._refuse(Evidence.CODE, "evidence 'code' is for a fork, not a cancelled work")
        self._refuse(Evidence.CREDITS, "evidence 'credits' is for who made a work, "
                                       "not whether it came out")
        self._refuse(Evidence.INFERRED, "that a work never came out cannot be inferred")
        return self


class Part(Record):
    """A piece of a work with a name of its own: a track, chapter or episode.

    It belongs to the first work that gives it a name. Later works reach it through a link.
    """

    id: Id  # unique within its work
    name: str
    medium: Medium | None = None  # if it differs from the work's, like music in a game
    created: PartialDate | None = None  # if it differs from the work's


class Maker(Record):
    """A person, group or studio."""

    id: Id
    name: str
    # Its manuals, patch notes and unsigned posts speak for the whole work, as a lead does.
    studio: bool = False


class Series(Record):
    """Several works under one name, for when a source names only that.

    Like a maker, it ends the trail: nobody said which of its works mattered.
    """

    id: Id
    name: str
    description: str | None = None


class Credit(Claim):
    """Who made a work, and which of its concepts are theirs.

    Here `maker` means that they are speaking about themselves.
    """

    maker: Id
    role: str | None = None
    # Led the whole work, as a director does, so can speak for it. Optional: a work may
    # have no lead on record, or several, as when a flat team shared every decision.
    led: bool = False
    since: Id | None = None  # first version they held this role on; left out if nobody says
    until: Id | None = None  # last one, which a successor can share; left out if nobody says
    # "all" is for a sole author. Left out means nobody has said, and then nothing
    # is attributed: a designer does not get the credit for the music.
    concepts: Literal["all"] | Annotated[list[Id], Field(min_length=1)] | None = None

    @property
    def evidence(self) -> Evidence:
        """A list of names cannot show who thought of what, so it does not count for that."""
        return min((s.grade for s in self.support if not s.disputes
                    and not (self.concepts and s.evidence is Evidence.CREDITS)),
                   key=lambda e: e.rank)

    @model_validator(mode="after")
    def evidence_fits(self):
        self._refuse(Evidence.CODE, "evidence 'code' is for a fork, not a credit")
        self._refuse(Evidence.INFERRED, "who made something cannot be inferred")
        if self.concepts == "all" and (self.since or self.until):
            raise ValueError("'concepts: all' is for a sole author, who made every version")
        if self.concepts and not any(s.evidence is not Evidence.CREDITS and not s.disputes
                                     for s in self.support):
            raise ValueError("evidence 'credits' does not show who made a specific part")
        for s in self.support:
            if s.evidence in FIRST_HAND:
                right = Evidence.MAKER if s.said_by == self.maker else Evidence.TEAM
                if s.evidence is not right:
                    raise ValueError(f"'{s.said_by}' speaking about '{self.maker}' is '{right}'")
        return self


class Crew(Claim):
    """Names a source lists for a work, kept as text exactly as it spells them.

    A name is not a known person: the same one on two works may be two people. Someone
    becomes a `Maker` once a source says enough about them to tell.
    """

    names: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    role: str | None = None  # the heading they are listed under, if there is one

    @model_validator(mode="after")
    def evidence_fits(self):
        self._refuse(Evidence.CODE, "evidence 'code' is for a fork, not a crew")
        self._refuse(Evidence.INFERRED, "who made something cannot be inferred")
        self._refuse(Evidence.MAKER, "nobody speaks for a whole crew as its maker, so use 'team'")
        return self


class EmptySearch(Record):
    """A character or feature searched for by name, with no word on where it came from.

    It is not a claim: that nothing turned up does not mean nothing influenced it. The
    name is plain text, because most of them have no reason to be an `Entity`.
    """

    name: str = Field(min_length=1)
    searched: FullDate
    version: Id | None = None  # if the search was only about what this version changed


class Work(Record):
    id: Id
    name: str
    media: list[Medium] = Field(min_length=1)
    description: str | None = None
    makers: list[Credit] = []
    crew: list[Crew] = []  # everyone else, when there are too many to record one by one
    versions: list[Version] = []  # oldest first; only an unreleased work has none
    unreleased: Unreleased | None = None  # it never came out, so `created` dates it
    # When it was made, if it came out much later: an archival album, a posthumous novel.
    # Others could have drawn from it since then.
    created: PartialDate | None = None
    parts: list[Part] = []  # in order
    depicts: list[Depiction] = []
    # Nobody has gone through its concepts yet, so it is left out of similarity. It can
    # still have influences, and the concepts that a source gives it.
    stub: bool = False
    # The day somebody last went through the whole list of concepts for it. One added
    # since then may be missing here only because nobody has looked.
    considered: FullDate | None = None
    # Searches by name that came up empty. A name that is neither here nor in a claim has
    # no search on record, which is a different thing.
    nothing_found: list[EmptySearch] = []
    historical_genres: list[str] = []  # footnote only, never used in queries
    uses: list[Uses] = []
    influenced_by: list[Influence] = []

    @model_validator(mode="after")
    def came_out_or_did_not(self):
        if self.unreleased:
            if self.versions or self.created is None:
                raise ValueError("an unreleased work has no 'versions', so date it with 'created'")
        elif not self.versions:
            raise ValueError("list at least one version, or say 'unreleased'")
        return self

    @property
    def date(self) -> str:
        """When it first came out, or when it was being made if it never did."""
        return self.versions[0].date if self.versions else self.created

    @model_validator(mode="after")
    def influences_start_with_their_entity(self):
        starts = {d.entity: d.since for d in self.depicts}
        for link in self.influenced_by:
            link.since = link.since or starts.get(link.entity)
        return self

    def span(self, claim: Claim | Origin) -> tuple[float, float]:
        """The first and last version a claim holds for, by position. Open if nobody says."""
        at = {v.id: n for n, v in enumerate(self.versions)}
        if isinstance(claim, Version):
            return at[claim.id], at[claim.id]
        return (at.get(getattr(claim, "since", None), -math.inf),
                at.get(getattr(claim, "until", None), math.inf))

    def spelled(self, claim: Claim | Origin) -> str | None:
        """Which versions a claim holds for, if it says: 'since Season 2, 2019'."""
        labels = {v.id: v.label for v in self.versions}
        since, until = (labels.get(getattr(claim, end, None)) for end in ("since", "until"))
        if since and claim.since == getattr(claim, "until", None):
            return f"only in {since}"
        return ", ".join(filter(None, [since and f"since {since}", until and f"until {until}"])) or None

    def overlap(self, a: Claim | Origin, b: Claim | Origin) -> bool:
        """Whether two claims can hold for the same version."""
        (a_first, a_last), (b_first, b_last) = self.span(a), self.span(b)
        return a_first <= b_last and b_first <= a_last

    @property
    def tagged(self) -> list[Uses]:
        """Every concept here, whether the whole work has it or one of its entities."""
        return [*self.uses, *(u for d in self.depicts for u in d.uses)]

    @property
    def named_claims(self) -> list[tuple[str, Claim]]:
        """Every claim on this work, including the ones inside others, and what each says.

        A version is only one if it says what its date rests on.
        """
        def of(role: str | None) -> str:
            return f", {role}" if role else ""

        return [*((f"version {v.id}", v) for v in self.versions if v.support),
                *([("never released", self.unreleased)] if self.unreleased else []),
                *((f"made by {c.maker}{of(c.role)}", c) for c in self.makers),
                *((f"crew{of(c.role)}", c) for c in self.crew),
                *((f"uses {u.concept}", u) for u in self.uses),
                *((f"{d.entity} has {u.concept}", u) for d in self.depicts for u in d.uses),
                *((f"depicts {d.entity}", d) for d in self.depicts),
                *((f"{d.entity} lacks {u.concept}", u) for d in self.depicts for u in d.lacks),
                *((f"{i.kind} from {i.target}", i) for i in self.influenced_by),
                *((f"takes {e.concept} from {i.target}", e)
                  for i in self.influenced_by for e in i.elements),
                *((f"reuses {p.part} from {i.target}", p)
                  for i in self.influenced_by for p in i.parts)]

    @property
    def claims(self) -> list[Claim]:
        return [claim for _, claim in self.named_claims]

    @property
    def marks(self) -> list[tuple[str, str, Claim]]:
        """Each claim with the code that a review of it is filed under.

        Claims inside another have codes of their own. Matching a quote to its page does
        not change what the claim says, so `checked` does not count.
        """
        inside = {"elements": True, "parts": True, "uses": True, "lacks": True,
                  "support": {"__all__": {"checked"}}}
        return [(_mark(what, claim, inside), what, claim) for what, claim in self.named_claims]


class EntityKind(StrEnum):
    CHARACTER = "character"  # made up, even if a real person inspired them
    PERSON = "person"  # real
    GROUP = "group"
    PLACE = "place"
    OBJECT = "object"


class Entity(Record):
    """Someone or something that works depict, the same one each time.

    It only holds what lets a reader recognise it. How it looks or behaves belongs to
    each work's `depicts`. A type anyone can use, like the silent hero, is a Concept.
    """

    id: Id
    name: str
    kind: EntityKind
    description: str | None = None
    # The same human as a maker here. Being someone's inspiration is not the same as having
    # made what inspired them, so nothing is traced from one to the other.
    maker: Id | None = None

    @model_validator(mode="after")
    def only_people_make_things(self):
        if self.maker is not None and self.kind is not EntityKind.PERSON:
            raise ValueError(f"'maker' is for a real person, not a {self.kind}")
        return self


class Concept(Record):
    id: Id
    name: str
    definition: str
    added: FullDate  # when it joined the list, so `check` knows which works predate it
    variant_of: Id | None = None  # a work using the variant also uses the parent

    @property
    def mark(self) -> str:
        """The code that a review of its name, definition and parent is filed under."""
        return _mark("concept", self, {"added"})


Mark = Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]


class Review(Record):
    """What the project's owner has read and agreed with, on one day. `stemma review` writes it.

    Anything without a mark is public but not reviewed yet. A mark is for exact content,
    so changing a claim makes it unreviewed again without anyone having to remember to.
    """

    reviewed: FullDate
    work: Id | None = None
    claims: dict[Mark, str] = {}  # on that work; the text only tells a reader which it is
    concepts: dict[Mark, str] = {}  # definitions, which belong to no work

    @model_validator(mode="after")
    def about_one_thing(self):
        if bool(self.work) != bool(self.claims) or bool(self.claims) == bool(self.concepts):
            raise ValueError("a review has either a 'work' and its 'claims', or 'concepts'")
        return self


class SourceKind(StrEnum):
    INTERVIEW = "interview"  # includes talks and commentaries
    REVIEW = "review"  # includes criticism
    ARTICLE = "article"
    BOOK = "book"
    CODE = "code"  # source code or other files of a work
    REFERENCE = "reference"  # museum and archive pages
    # Wikipedia and the like. It repeats other sources, so it only shows where to look.
    ENCYCLOPEDIA = "encyclopedia"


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
