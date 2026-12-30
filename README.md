# ludograph
An open-source graph database that rips games into tiny pieces, so we can properly see and track each idea’s path through the gaming world - how it evolves and transforms, and what it influences.

## project philosophy
- Aspects of game design are represented in a succinct set of atomic concepts
    - Two concepts are separate only if some game has one without the other. `ludograph check` lists the ones no game has told apart yet.
- Similarity comes from shared concepts, weighted by how rare they are
    - Plain graph distance can't do this: any two games that share anything are two hops apart.
- Using an idea and being influenced by a game are different claims
    - Two designers can reach the same idea independently, so influence always needs a source and is never inferred from overlap.
- Academic citation-esque system for relations between games
    - A game points to its influences, and never forward in time
    - Every claim says what kind of evidence it rests on: `creator`, `secondary` or `inferred`
    - Games change after release, so a claim can name the release it starts from
- Genres are not real - or rather, they have to be proven with specific mutual concepts
    - Sort of like unsupervised machine learning, we’re going to inadvertently “create” the likeness groups by way of their atomic parts, not shuffle games into pre-existing labels.
    - Historical nomenclature for genre ideas is included as footnotes (`historical_genres`)

## how it works
The YAML in `data/` is the source of truth. Python validates it and compiles it to SQLite, which can be deleted and rebuilt at any time.

| Path | Contents |
| --- | --- |
| `data/games/*.yaml` | One game per file: releases, concepts used, influences |
| `data/stubs.yaml` | Games that others point to but nobody has broken down yet |
| `data/concepts.yaml` | Concepts and their definitions; `variant_of` makes a hierarchy |
| `data/sources.yaml` | What the claims cite |
| `src/ludograph/schema.py` | The ontology |

```sh
uv sync
uv run ludograph check                    # validate everything
uv run ludograph neighbors hades          # most similar games, and why
uv run ludograph lineage slay-the-spire   # sourced influences, all the way back
uv run ludograph build                    # write build/ludograph.db
uv run pytest
```

The nine roguelikes in `data/` are an example to exercise the schema, tagged by one contributor from Wikipedia. They are not a finding about the genre.

## project goals
- [x] design a graph ontology for representing the medium of games (first version)
- [ ] test it: two people tag the same ~50 games separately, and we measure how often they agree
- [ ] model games within games: modes, minigames and disjoint gameplay styles, treated like a compilation
- [ ] add series, characters and tools
- [ ] create a suitable web interface for browsing and querying the database
- [ ] open up contributions (pull requests against `data/` work today)
- [ ] make the contents accessible through an API
