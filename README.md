# stemma
An open-source graph database that rips games and other art into tiny pieces, so we can properly see and track each idea’s path between works and between media - how it evolves and transforms, and what it influences.

**[Explore the graph](https://hb-robo.github.io/stemma/)**

## project philosophy
- Aspects of a work are represented in a succinct set of atomic concepts
    - Two concepts are separate only if some work has one without the other. `stemma check` lists the ones no work has told apart yet.
- Similarity comes from shared concepts, weighted by how rare they are
    - Plain graph distance can't do this: any two works that share anything are two hops apart.
    - Medium doesn't count. Two games come out close when they share the kind of concepts games have, not because both are games.
- Using an idea and being influenced by a work are different claims
    - Two makers can reach the same idea independently, so influence always needs a source and is never inferred from overlap.
    - "My film is inspired by that book" is a whole claim. It doesn't have to say what was taken.
    - That sourced link then justifies claims about specific `elements`, which critics and contributors can infer. An inferred element has to be tagged in both works.
- Academic citation-esque system for relations between works
    - A work points to its influences, and never forward in time
    - Every claim is graded by who is speaking: see [grading evidence](#grading-evidence)
    - Works change after release, so a claim can name the versions it starts and ends in
    - Sources are often vague. Record what they say, and leave out what they don't
- Genres are not real - or rather, they have to be proven with specific mutual concepts
    - Sort of like unsupervised machine learning, we’re going to inadvertently “create” the likeness groups by way of their atomic parts, not shuffle games into pre-existing labels.
    - Historical nomenclature for genre ideas is included as footnotes (`historical_genres`)

## media
A work has one or more `media`: architecture, comics, dance, film, game, literature, music, painting, photography, sculpture, television or theatre. They all share one graph, so a pavilion can point to the piece of music it came from.

- **Medium is only a label.** It's there to read and to filter by, and no score depends on it. A hybrid can have several: opera is theatre and music.
- **Use `variant_of` to connect a specific idea to the broader one.** Procedural generation in games and coin tosses in dance are both chance-determined form. A work with the specific one has the broader one too, so tag it only once.
- **`influenced_by` has a `kind`:** `influence` (the default), `adaptation` (retells or remakes it), `quotation` (contains a piece of it, like a sample) or `fork` (built from a copy of its code or files, as NetHack was from Hack).
- **A soundtrack, art book or script is a `release`** of the work it was made for: `kind: release`. It publishes the same material again, so it's a link but never an influence, and it has no `elements`. It can come out before the work does.
- **Dates can be ranges or BCE:** `1508/1512`, or `'-0799/-0700'` for roughly the 8th century BCE. Year 0 is 1 BCE, as in ISO 8601.

## versions and remakes
**The first version is the first one anyone could get without being picked.** An open beta, a public demo or early access counts. A closed beta or a trade show demo doesn't, so list one only if a claim starts or ends in it.

To tell a version from a new work, ask two questions, in this order:
1. **Was it made again, or is it the same thing carried on?** Patches, ports, early access, new editions and added content are always versions.
2. **If it was made again, is there a claim that isn't true of the original?** Then it is a new work, linked with `kind: adaptation`. Until then, list it as a version. This covers remakes, new productions, performances and recordings.

- **`since` names the version a claim starts from, and `until` the last one it holds for.** Leave either out if the source doesn't say. The work still had a dropped idea, so it counts towards similarity and later works can draw from it. If it comes back, list it again with a new `since`.
- **A work only passes on what it had by the time the later one drew from it.** `check` and `stemma lineage` both hold to this. Only something certainly later is ruled out.
- **If a source just says "Nier", link to the original,** read as "Nier, in some form". Link to a remake only when the source clearly means it.

### works that never came out
A cancelled work can still shape later ones. It has no versions. Say who reports that it never came out, and use `created` for when it was being made:
```yaml
id: lost-game
name: Lost Game
media: [game]
created: 2007/2013
unreleased:
  support:
  - evidence: reported
    source: some-article
    quote: The studio cancelled it after six years.
stub: true
```
If it comes out after all, replace `unreleased` with a version and keep `created`.

### live service games
A game that keeps changing is one work, and its seasons are versions. This one is made up:
```yaml
id: sky-arena
name: Sky Arena
versions:
- id: launch
  date: '2016-05'
- id: sky-arena-2-season-1    # numbers can restart, so say which Season 1 it is
  name: Season 1
  known_as: Sky Arena 2       # what the game was called then, if not Sky Arena
  date: '2022-10'
  support: [...]              # optional: where the date and names come from
makers:
- maker: first-director
  role: director
  led: true
  until: launch
  support: [...]
- maker: second-director
  role: director
  led: true
  since: sky-arena-2-season-1
  support: [...]
depicts:
- entity: rook
  since: sky-arena-2-season-1
  support: [...]
influenced_by:
- work: older-shooter
  entity: rook                # only Rook drew from it, so it starts when he does
  support: [...]
```
- **An influence on a later work can say which seasons or character it drew from.** See [what exactly it drew from](#what-exactly-it-drew-from).
- **List a season only if something starts or ends in it.** Any other can be added when a claim needs it.
- **If a role changed hands during a season, both people get that season.** One has it as `until` and the other as `since`.
- **A director speaks as `maker` only for what came in while they led.** If they were on the work at the time in another role, they are `team`, so give them a credit for that role too. If they weren't on it, they are `reported`. When nobody says which version a claim starts from, anyone who ever led can speak for it.
- **What belongs to a character keeps to the character's versions.** Its concepts and influences start when it does unless they say otherwise.

## recording an influence
```yaml
influenced_by:
- work: rashomon            # or `maker:`, `series:` or `person:`, if that is what the source says
  kind: adaptation
  support:                  # the link itself always needs a source
  - evidence: reported
    source: time-rashomon
    quote: essentially a stage remake of the eight-year-old Japanese film classic
  elements:                 # optional: what was taken
  - concept: conflicting-accounts
    support:
    - evidence: inferred    # allowed here, because the link above is sourced
```
- **An idea can change on the way.** `concept` is what the origin had, and `became` is what this work turned it into. If a game takes another's giant sword and makes it a hammer, write `concept: giant-sword` and `became: giant-hammer`.
- **If a source names only a series, link to the series.** "We love Street Fighter" doesn't say which game, so write `series: street-fighter` and add it to `data/series.yaml`. As with a maker, tracing stops there. To adapt, quote or fork something, name the work.
- **If it was a real person who inspired something, and not their work, link to the person.** See [real people](#real-people).
- **If it names only a genre, add no link.** If it says what they took from the genre, tag that concept on this work and cite the source. If it goes on to name works, link to each of those.
- **A work can have influences before anyone has gone through its concepts.** Mark it `stub: true`, which leaves it out of similarity. It can hold the few concepts that a source gives it, such as one a critic compares another work to, but not your own reading.

### what exactly it drew from
Sources often mean one character, or the work as it was at one time. `origin` says which, always in terms of the earlier work:
```yaml
id: later-shooter
depicts:
- entity: vex
  support: [...]
influenced_by:
- work: sky-arena
  entity: vex                     # only Vex drew from it
  origin:
    entity: rook                  # and only from Rook
    since: sky-arena-2-season-1   # as he was from this version
    until: sky-arena-2-season-1   # to this one
  support: [...]
```
- **Write only what the source says.** "The original Sky Arena" is just `until: launch`. If it only names the work, leave `origin` out.
- **The same version in both means exactly that one.** For a whole era, give its first and last listed versions.
- **The earlier work has to depict the character,** even if it is a stub.
- **`lineage` follows only what fits.** From Rook it goes on to what shaped Rook or the whole game, and leaves out what shaped other characters or came in later. An inferred element has to be there in those versions, and not belong to someone else.
- **Use `since`, `until` and `entity` next to `work` for this work's side,** and the ones inside `origin` for the earlier work's.

### parts
A track, chapter or episode is a part of a work. A link can say exactly which parts were reused:
```yaml
id: half-life-2-soundtrack
parts:
- id: hazardous-environments
  name: Hazardous Environments
influenced_by:
- work: half-life-soundtrack
  kind: quotation
  support: [...]
  parts:
  - part: valve-theme-extended      # what the origin has
    became: hazardous-environments  # what it is here
    change: unchanged               # or edited, remixed, remade
    support: [...]
```
- **A new title is not a change.** If a track was only renamed, it is `unchanged`. `remade` means recorded, drawn or written again. Leave `change` out if nobody says.
- **A part belongs to the first work that gives it a name.** Give it a `medium` when it differs from the work's.
- **Coming out isn't being made.** Half-Life's album is from 2014 but its music is from 1998, so the album says `created: '1998'`. Half-Life 2's 2004 album can then link to it without pointing forward in time. Archival releases and posthumous works do the same, and one part can have a `created` of its own.

### entities
A character, place or thing that works share is an entity in `data/entities.yaml`. It holds only what lets a reader recognise it. Each work has its own version, with its own sources:
```yaml
id: half-life-2
depicts:
- entity: gordon-freeman
  description: Wears the Mark V suit, with zoom and sprint but no long jump.
  support: [...]
```
- **Having an idea of its own isn't enough to be an entity.** It also has to be in another work here, or a source has to say that it drew from something or that something drew from it. Until then the idea is the work's, with the character's name in the claim's `note`.
- **What is true in one work stays there.** Half-Life's Gordon can long jump and Half-Life 2's can't, and neither statement touches the other.
- **A concept can belong to one work's version.** Once the character is an entity, put it under that `depicts` entry, not under the work's own `uses`. The work still has it, and it counts towards similarity once.
- **`lacks` records what a version doesn't have, though another version does.** Leaving a concept out only means that nobody has recorded it. Jak is silent in his first game and speaks in the second:
  ```yaml
  # jak-and-daxter             # jak-2
  depicts:                     depicts:
  - entity: jak                - entity: jak
    support: [...]               support: [...]
    uses:                        lacks:
    - concept: silent-hero       - concept: silent-hero
      support: [...]               support: [...]
  ```
- **Sharing an entity isn't influence.** Record who drew from whom under `influenced_by`.
- **A type anyone can use is a concept.** Gordon Freeman is an entity. The silent hero is a concept.

### real people
Somebody's looks, life or personality can inspire a work. That person is an entity with `kind: person`, and the influence names them as `person`. This one is made up:
```yaml
# data/entities.yaml
- id: jo-smith
  name: Jo Smith
  kind: person
  description: Rock climber.
  maker: jo-smith-2          # optional: only if a source shows that they are this maker

# the work
influenced_by:
- person: jo-smith
  entity: rook               # the character they inspired, if it wasn't the whole work
  support: [...]
```
- **`person` is for who they are, and `maker` for what they made.** A hero with a colleague's haircut drew from a `person`. A hero in the style of their paintings drew from a `maker`. Somebody can be both, and then `maker` on the entity ties the two together. Nothing is traced across it: a game that borrowed someone's face didn't borrow their work.
- **A matching name is not a matching person** here either. `stemma check` lists a person who shares a name with a maker until `maker` says they are the same.
- **Showing somebody isn't drawing from them.** A work in which a real person appears as themselves has them under `depicts`. A made-up character based on them is an entity of its own, with the person as its influence.
- **A name alone isn't enough.** A character who only has somebody's name took nothing else from them that we can point to, so mention it in a `note` or leave it out.
- **Only people a source names.** "Olympic weightlifters" is a kind of person, so treat it like a genre: no link, but tag the idea if the source says what was taken.
- **Say only who they are.** Keep the description to what makes them recognisable in the source, because most of them never asked to be here.

`lineage` marks inferred elements. It stops at a maker or a series, because the name alone doesn't say which works mattered, and at a real person.

## grading evidence
Every claim has a `support` list with one entry per source. The best grade counts, and more sources never raise it: five articles repeating one interview are still one interview.

| Grade | Who is speaking |
| --- | --- |
| `code` | Nobody has to: the works' own code or files show it. For forks only |
| `credits` | Nobody has to: the work's own credits show it. For who worked on it and their role, not for who made a specific part |
| `maker` | Whoever made that part of the work |
| `team` | Someone else on the work: in the room, but it wasn't their part |
| `reported` | Someone outside the work, passing on how it was made: a journalist or historian |
| `inferred` | Someone outside, reading it off the finished work: a critic (cite the review as `source`) or you (no source) |

- **Grade the speaker, not the publication.** A maker quoted in a magazine is `maker`. A paraphrase is `reported` until somebody finds the quote.
- **A quote counts once it is `checked`.** Save the page, run `stemma quotes <source> <file>`, and give the date it matched. Only spacing and the style of quote marks may differ. Until then `maker` and `team` count as `reported`. Never check a quote against a summary of the page.
- **A report or a critic's reading needs a second, independent source.** Until it has one, the page marks it "single source" and `stemma check` lists it. A source that repeats another, or has the same author, isn't independent. The word of the people on the work is enough by itself, and so are its credits and code. A second source doesn't change the grade.
- **`maker` and `team` need `said_by` and a `quote`.** Keep the quote in its own language and put the English in `translation`. The speaker has to be credited on the work.
- **Only whoever made a part speaks as its `maker`.** For the work as a whole, that is a sole author, the [studio itself](#crediting-makers) or someone whose credit says `led: true`, such as a director. They also speak for parts nobody is credited with, but on someone else's part they are `team`.
- **A work doesn't need a lead.** If a flat team made it together, mark each of them `led: true`, and any of them can speak for the whole work. If no source says how they worked, mark nobody, and they all speak as `team`.
- **`code` needs a source of kind `code`.** Cite both works' files and put what you found in `note`. A fork can also rest on what somebody says, graded as usual.
- **`reported` or `inferred`?** Ask whether the speaker is passing on something they learned about the making, or describing what they see in the work.
- **An inferred claim can't establish an influence**, whoever makes it. A critic who says two works are alike, and why, supports tagging both with that concept.
- `stemma lineage --evidence team` follows first-hand claims only.

**When sources disagree,** add the one that objects to the same list with `disputes: true`. Stemma keeps both sides, marks the claim as disputed, and doesn't pick a winner.

## tracing sources
Wikipedia shows where to look, but it isn't the source.
1. Open what it cites and read it. Don't copy the citation unread, because the original may not say what Wikipedia says it does.
2. Cite that instead, graded by who is speaking.
3. If you can't find or open the original, leave Wikipedia as the source. `stemma check` lists it as not traced yet.

Wikipedia has the source kind `encyclopedia`, which does this by itself. For any other article that only repeats another, add `secondhand: true` to the support entry.

## collecting sources
Interviews and reviews are worth adding on their own, before anyone has pulled claims out of them.

```yaml
- id: some-review
  title: A review
  url: https://example.com/review
  archived: https://web.archive.org/web/20200501000000/https://example.com/review
  paywalled: false
  kind: review              # or interview, article, book, code, reference, encyclopedia
  author: A. Critic
  published: '2020-05'
  about: [hades]
  compares:                 # likened without saying how
  - [hades, dead-cells]
```
- **An empty comparison is recorded but has no weight.** If the critic says *how* the works are alike, tag that concept on both and cite the review.
- **Save a copy with the [Wayback Machine](https://web.archive.org/save)** and put its address in `archived`. Open it first: paywalled pages are often saved as a login screen, and some publishers block the archive entirely. When a pull request changes the sources, the `archive` job on GitHub looks for a copy of each one, confirms it by finding our quotes in it, and prints the link to add. It makes new copies if the repository has a `WAYBACK_KEY` secret, which is the two [archive.org keys](https://archive.org/account/s3.php) joined as `access:secret`. Later pushes only ask about sources that are new, changed or not settled yet. To ask about all of them again, start the job by hand.
- **A quote has to prove its claim by itself.** Use whole sentences, usually one to three and up to 500 characters, and include what "it" or "that" refers to. If the answer only makes sense with the question, quote both. Facts like a credit or a date can be as short as the page gives them. `check` lists claims that cite a paywalled source with neither a quote nor a saved copy.
- **A `note` only adds context,** such as who was asked what. Nothing matches it to the page, so it never carries the evidence.
- **Link to the source and describe it.** Don't paste the text in, because it belongs to whoever published it.

## new concepts and older works
A concept that is missing from a work can mean that the work doesn't have it, or that nobody has looked. Two dates tell these apart:
- **`added` on a concept** is the day it joined the list.
- **`considered` on a work** is the day somebody last went through the whole list for it. Set it only after doing that.

`stemma check` counts the concepts each work hasn't been considered for, and the page says so too. Whoever adds a concept also tags the works already here that obviously have it, with a source where they can. That alone doesn't change `considered`.

## reviewing
Data is published before the project's owner, Hayden, has read it. Until then the page marks each claim "not reviewed yet", and concept definitions too. Only what Hayden has read and agreed with loses the label, and passing the checks isn't enough.
```sh
uv run stemma review                         # list what is waiting
uv run stemma review hades nier              # mark every claim on these works
uv run stemma review --concepts run-reset    # mark these definitions
```
- **The marks are in `data/reviews.yaml`,** one line per claim. To leave one out or take it back, delete its line.
- **A mark holds for exactly what was read.** If a claim or its evidence changes, it is "not reviewed yet" again. Adding `checked` to a quote doesn't count as a change. A new claim on a reviewed work starts without a mark.
- **Each claim has a mark of its own.** Reviewing an influence doesn't cover an element added to it later.
- **Only claims and definitions are marked.** A work's description, a date without a source and a list of empty searches are not, so the page doesn't say whether those were reviewed.
- **A review says that the claims are right, not that the work is complete.** A work with every claim reviewed can still be missing concepts, makers or influences. `stub`, [`considered`](#new-concepts-and-older-works) and [`nothing_found`](#searches-that-found-nothing) say how far anyone has looked.
- **Being reviewed isn't evidence.** It changes no grade and no score.

## searches that found nothing
A character or feature without a source can mean that nobody has explained it, or that nobody has looked. `nothing_found` on a work lists the ones that were searched for by name without result:
```yaml
nothing_found:
- name: Rook
  searched: '2027-01-05'
- name: Vex
  searched: '2027-01-05'
  version: sky-arena-2-season-1   # optional: only what this version changed was searched
```
- **It isn't a claim.** It says that no explanation of where the thing came from turned up, not that nothing influenced it.
- **List only what was really searched.** A name that is neither here nor in a claim counts as not searched.
- **The name is plain text.** Having been searched for isn't a reason to add an entity.
- **Keep it current.** After another empty search, change the date. Once a source explains it, remove the entry and record the claim. `check` notices a leftover entry only if it has the name of an entity with an influence.

The work's page shows the names with their dates, and its search box finds them.

## crediting makers
```yaml
makers:
- maker: tetsuya-nomura
  role: character designer
  concepts: [oversized-weapon]  # the parts that are theirs, or `all` for a sole author
  support:
  - evidence: reported
    source: wp-buster-sword
```
When a later work takes `oversized-weapon` from this one, the influence leads back to Nomura and not to whoever wrote the music. Credit only what the source says they decided: designing Cloud is not the same as choosing how old Cloud is. `stemma maker` works that out, so nobody records it twice. A credit without `concepts` attributes nothing.

- **Credits are graded like any other claim.** Here `maker` means that they are speaking about themselves, and `team` that a colleague is speaking about them. Who made something can't be inferred.
- **A traced influence is as strong as its weaker step:** that the later work took it, and that this person made it.
- **If a source is vague, it leads to a person only when it can't mean anyone else.** "They took the giant weapons" leads to whoever made the sword, unless somebody else made a hammer.
- **A matching name is not a matching person.** Reuse a maker only when a source ties them to both works; otherwise add a new one with an id that tells them apart. `stemma check` lists makers who share a name.
- **Long lists of names go in `crew`,** which the graph draws as one square however many there are:
  ```yaml
  crew:
  - names: [Viktor Antonov, Ted Backman, Kelly Bailey]
    role: artists             # the heading they are listed under; leave it out if there is none
    support:
    - evidence: credits
      source: hl2-credits
  ```
  They are text, not makers, so nobody has to know who each one is. Search finds them, and `stemma` never links two works through them.
- **Move someone from `crew` to `makers` when a source says what they did or ties them to another work.** They can stay in the list as well. A role that only comes from the heading of a long list isn't enough.
- **Credits may list names without roles.** Leave `role` out, and the page says that the credits give none.
- **A studio credit means somebody there, but we don't know who.** Someone from the studio speaks as `team` until they are credited by name. What the studio says itself, in a manual, patch notes or an unsigned post, is `maker`, except on a part credited to somebody by name, where it is `team`. For that, its entry in `data/makers.yaml` needs `studio: true`.

## adding a work
[CONTRIBUTING.md](CONTRIBUTING.md) is the procedure: what to do in which order, how far to go, and when a work is finished. It also covers adding a season or characters to a work that is already here. The sections above are the rules it relies on.

## how it works
The YAML in `data/` is the source of truth. Python validates it and compiles it to SQLite, which can be deleted and rebuilt at any time.

| Path | Contents |
| --- | --- |
| `data/works/*.yaml` | One work per file, named after its id: media, versions, concepts used, influences |
| `data/stubs.yaml` | Works whose concepts nobody has gone through yet |
| `data/entities.yaml` | Characters, groups, places and objects that works depict, and real people who inspired them |
| `data/series.yaml` | Series, for influences whose source names no single work |
| `data/makers.yaml` | People, groups and studios, credited by works or named as influences |
| `data/concepts.yaml` | Concepts and their definitions; `variant_of` makes a hierarchy |
| `data/sources.yaml` | Interviews, reviews and other writing about works, whether or not a claim cites them yet |
| `data/reviews.yaml` | Which claims and definitions Hayden has reviewed; anything else is "not reviewed yet" |
| `src/stemma/schema.py` | The ontology |
| `src/stemma/view.py`, `view.html` | The clickable graph |

```sh
uv sync
uv run stemma check                    # validate everything
uv run stemma neighbors hades          # most similar works, and why
uv run stemma neighbors slay-the-spire --medium comics
uv run stemma lineage slay-the-spire   # sourced influences, all the way back
uv run stemma maker tetsuya-nomura     # what someone made, and what it influenced
uv run stemma sources meanwhile        # everything written about a work
uv run stemma review                   # what nobody has reviewed yet, and how to mark it
uv run stemma view                     # write build/stemma.html, the clickable graph
uv run stemma build                    # write build/stemma.db
uv run pytest
```

The nine roguelikes in `data/` are an example to exercise the schema, tagged by one contributor, mostly from interviews and reviews found through Wikipedia. They are not a finding about the genre. The other works are there to show that each medium fits. Most have a single concept, so their similarity scores mean little: two works that share their only concept score 1.00.

## the plain graph
The records keep the evidence, and `stemma view` works out a simple graph from it: works, concepts and makers, with one line per claim. An influence is one arrow from a work to what it drew from, however much evidence sits behind it. The page is a single file that opens in any browser. Click a node to see what it touches, or a line to see the evidence and source behind it, and use Back to retrace your steps.

The Timeline button puts works in order from left to right by year, using `created` if a work has it and its first version's date if not. Concepts, entities and makers still float. Works from the same year share a column, and long gaps between years are shortened.

Every push to `main` that passes the checks rebuilds the page and publishes it to GitHub Pages.

## project goals
- [x] design a graph ontology for representing the medium of games (first version)
- [x] extend it to the other major artistic media
- [ ] test it: two people tag the same ~50 games separately, and we measure how often they agree
- [ ] repeat that across media, where concepts are more abstract and harder to agree on
- [ ] model games within games: modes, minigames and disjoint gameplay styles, treated like a compilation. The same goes for tracks, episodes and chapters
- [ ] add tools, and say which works belong to a series
- [x] draw the graph as a page you can click through
- [ ] create a suitable web interface for browsing and querying the database
- [ ] open up contributions (pull requests against `data/` work today)
- [ ] make the contents accessible through an API
