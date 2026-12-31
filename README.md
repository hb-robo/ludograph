# stemma
An open-source graph database that rips games and other art into tiny pieces, so we can properly see and track each idea’s path between works and between media - how it evolves and transforms, and what it influences.

**[Explore the graph](https://hb-robo.github.io/stemma/)**

## project philosophy
- Aspects of a work are represented in a succinct set of atomic concepts
    - Two concepts are separate only if some work has one without the other. `stemma check` lists the ones no work has told apart yet.
- Similarity comes from shared concepts, weighted by how rare they are
    - Plain graph distance can't do this: any two works that share anything are two hops apart.
    - Two works in the same medium are weighed against that medium alone, so adding films never changes how games compare.
- Using an idea and being influenced by a work are different claims
    - Two makers can reach the same idea independently, so influence always needs a source and is never inferred from overlap.
    - "My film is inspired by that book" is a whole claim. It doesn't have to say what was taken.
    - That sourced link then justifies claims about specific `elements`, which critics and contributors can infer. An inferred element has to be tagged in both works.
- Academic citation-esque system for relations between works
    - A work points to its influences, and never forward in time
    - Every claim is graded by who is speaking: see [grading evidence](#grading-evidence)
    - Works change after release, so a claim can name the version it starts from
- Genres are not real - or rather, they have to be proven with specific mutual concepts
    - Sort of like unsupervised machine learning, we’re going to inadvertently “create” the likeness groups by way of their atomic parts, not shuffle games into pre-existing labels.
    - Historical nomenclature for genre ideas is included as footnotes (`historical_genres`)

## media
Every work has one `medium`: architecture, comics, dance, film, game, literature, music, painting, photography, sculpture, television or theatre. They all share one graph, so a pavilion can point to the piece of music it came from.

- **Hybrids take the closest medium.** Opera is theatre and animation is film. What makes them hybrids belongs in their concepts.
- **A concept says which media it can apply to**, as a list or `any`. Define it without naming a medium if it is meant to cross them. `stemma check` lists the ones that have only been seen in one.
- **Use `variant_of` to connect a medium's own version of an idea to the shared one.** Procedural generation in games and coin tosses in dance are both chance-determined form.
- **A performance, recording or production is a new work only if it has claims of its own.** Link it to the original with `kind: adaptation`. Otherwise it is a version.
- **Tag an album or a series as one work** until parts are modelled.
- **`influenced_by` has a `kind`:** `influence` (the default), `adaptation` (retells or remakes it), `quotation` (contains a piece of it, like a sample) or `fork` (built from a copy of its code or files, as NetHack was from Hack).
- **Dates can be ranges or BCE:** `1508/1512`, or `'-0799/-0700'` for roughly the 8th century BCE. Year 0 is 1 BCE, as in ISO 8601.

## recording an influence
```yaml
influenced_by:
- work: rashomon            # or `maker: akira-kurosawa`, if that is all the source says
  kind: adaptation
  evidence: reported        # the link itself always needs a source
  source: wp-rashomon-play
  elements:                 # optional: what was taken
  - concept: conflicting-accounts
    evidence: inferred      # allowed here, because the link above is sourced
```
`lineage` marks inferred elements, and stops at a maker because their name alone doesn't say which works mattered.

## grading evidence
| Grade | Who is speaking |
| --- | --- |
| `code` | Nobody has to: the works' own code or files show it. For forks only |
| `maker` | Whoever made that part of the work |
| `team` | Someone else on the work: in the room, but it wasn't their part |
| `reported` | Someone outside the work, passing on how it was made: a journalist, historian or Wikipedia |
| `inferred` | Someone outside, reading it off the finished work: a critic (cite the review as `source`) or you (no source) |

- **Grade the speaker, not the publication.** A maker quoted in a magazine is `maker`. A paraphrase is `reported` until somebody finds the quote.
- **`code` needs a source of kind `code`.** Compare both works' files and put what you found in `note`. A fork can also rest on what somebody says, graded as usual.
- **`maker` and `team` need `said_by`,** and that person has to be credited on the work. If the credits give the concept to someone else, `check` only accepts `team`.
- **`reported` or `inferred`?** Ask whether the speaker is passing on something they learned about the making, or describing what they see in the work.
- **An inferred claim can't establish an influence**, whoever makes it. A critic who says two works are alike, and why, supports tagging both with that concept.
- `stemma lineage --evidence team` follows first-hand claims only.

## collecting sources
Interviews and reviews are worth adding on their own, before anyone has pulled claims out of them.

```yaml
- id: some-review
  title: A review
  url: https://example.com/review
  archived: https://web.archive.org/web/20200501000000/https://example.com/review
  paywalled: false
  kind: review              # or interview, article, book, code, reference
  author: A. Critic
  published: '2020-05'
  about: [hades]
  compares:                 # likened without saying how
  - [hades, dead-cells]
```
- **An empty comparison is recorded but has no weight.** If the critic says *how* the works are alike, tag that concept on both and cite the review.
- **Save a copy with the [Wayback Machine](https://web.archive.org/save)** and put its address in `archived`. Open it first: paywalled pages are often saved as a login screen, and some publishers block the archive entirely.
- **Quote the sentence a claim rests on** in the claim's `quote`, up to 300 characters. `check` lists claims that cite a paywalled source with neither a quote nor a saved copy.
- **Link to the source and describe it.** Don't paste the text in, because it belongs to whoever published it.

## crediting makers
```yaml
makers:
- maker: tetsuya-nomura
  role: character designer
  concepts: [oversized-weapon]  # the parts that are theirs, or `all` for a sole author
  source: wp-buster-sword   # required once `concepts` is given
```
When a later work takes `oversized-weapon` from this one, the influence leads back to Nomura and not to whoever wrote the music. Credit only what the source says they decided: designing Cloud is not the same as choosing how old Cloud is. `stemma maker` works that out, so nobody records it twice. A credit without `concepts` attributes nothing.

## how it works
The YAML in `data/` is the source of truth. Python validates it and compiles it to SQLite, which can be deleted and rebuilt at any time.

| Path | Contents |
| --- | --- |
| `data/works/*.yaml` | One work per file: medium, versions, concepts used, influences |
| `data/stubs.yaml` | Works that others point to but nobody has broken down yet |
| `data/makers.yaml` | People, groups and studios, credited by works or named as influences |
| `data/concepts.yaml` | Concepts, their definitions and the media they apply to; `variant_of` makes a hierarchy |
| `data/sources.yaml` | Interviews, reviews and other writing about works, whether or not a claim cites them yet |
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
uv run stemma view                     # write build/stemma.html, the clickable graph
uv run stemma build                    # write build/stemma.db
uv run pytest
```

The nine roguelikes in `data/` are an example to exercise the schema, tagged by one contributor from Wikipedia. They are not a finding about the genre. The other works are there to show that each medium fits. Most have a single concept, so their similarity scores mean little: two works that share their only concept score 1.00.

## the plain graph
The records keep the evidence, and `stemma view` works out a simple graph from it: works, concepts and makers, with one line per claim. An influence is one arrow from a work to what it drew from, however much evidence sits behind it. The page is a single file that opens in any browser. Click a node to see what it touches, or a line to see the evidence and source behind it, and use Back to retrace your steps.

Every push to `main` that passes the checks rebuilds the page and publishes it to GitHub Pages.

## project goals
- [x] design a graph ontology for representing the medium of games (first version)
- [x] extend it to the other major artistic media
- [ ] test it: two people tag the same ~50 games separately, and we measure how often they agree
- [ ] repeat that across media, where concepts are more abstract and harder to agree on
- [ ] model games within games: modes, minigames and disjoint gameplay styles, treated like a compilation. The same goes for tracks, episodes and chapters
- [ ] add series, characters and tools
- [x] draw the graph as a page you can click through
- [ ] create a suitable web interface for browsing and querying the database
- [ ] open up contributions (pull requests against `data/` work today)
- [ ] make the contents accessible through an API
