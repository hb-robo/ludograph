# Adding a work
Follow these steps in order whenever someone asks to add a work, such as "add Overwatch". They say what to do and when to stop. The [README](README.md) says what makes a claim valid, and each step links to the part that applies.

**The sources set the scope.** Record what they say about the work. Nothing is added just to make the entry look complete, and nothing is left out because it was hard to fit.

## 1. Set up
- Use one branch per work, named `add-<work>`.
- Search `data/` for the work, its makers, its characters and the works it is known to draw from. Reuse the ids you find.
- If the work is already a stub, move its entry from `data/stubs.yaml` to `data/works/<id>.yaml`, keep the id, and remove `stub: true`.

## 2. Decide what counts as this work
- Apply the two questions in [versions and remakes](README.md#versions-and-remakes) to every sequel, remake, port and relaunch that shares its name.
- List the [first public version](README.md#versions-and-remakes), the full release if that came later, and any version a claim starts or ends in. Skip the rest.
- A [live service game](README.md#live-service-games) is one work, and its seasons are versions. The same rule decides which seasons to list. Look up when it changed its name or its director, because both need one.
- Sequels, soundtracks and adaptations are works of their own. Don't add them here, except as a stub that a link needs.

## 3. Collect the sources
Look in each of these places, and note the ones that had nothing:
1. The work's own credits, or a copy of them.
2. Makers in their own words: interviews, talks, commentaries, developer posts.
3. Reporting on how it was made.
4. At least two reviews or pieces of criticism by different authors.
5. The references of its Wikipedia article, [opened and read](README.md#tracing-sources).

Stop when you have looked in all five and the last two sources you read added no new claim. Add every source you read about the work to `data/sources.yaml`, [even if no claim cites it](README.md#collecting-sources).

## 4. Record the facts
- **Dates:** check each one against a source, and put that source in the version's `support`. A stub's date can go without.
- **Makers:** the studio or author, whoever led the work, and anyone a source ties to a specific part. If a role changed hands, say from which version and until which. Follow [crediting makers](README.md#crediting-makers).
- **Crew:** everyone else in the credits, if you can read the full list.

## 5. Tag the concepts
- Go through every entry in `data/concepts.yaml` and decide whether the work has it. Starting from the list, not from memory, keeps two contributors' tags alike.
- Then look for what the list is missing. Add a concept only if a source describes it in this work, and some work could have it without its nearest neighbour or the other way round. Give it today's date as `added`.
- For each concept you add, tag the works already in `data/works/` that [obviously have it](README.md#new-concepts-and-older-works). Don't go through them in full.
- Set the work's `considered` to today.
- Find a source for each tag where you can. Your own reading is allowed, but it is the weakest grade.

## 6. Add the influences
- Record each work or maker that a source says this one drew from, following [recording an influence](README.md#recording-an-influence). Similarity is never enough.
- If a source says that one character drew from something, name that character as the link's `entity`.
- If the earlier work isn't in the data, add it as a stub with its name, medium and first version, or as [never released](README.md#works-that-never-came-out). Don't research it further.
- If a source names only a series or a genre, follow [recording an influence](README.md#recording-an-influence). Don't pick a work for it.
- If a critic says how this work is like one that is a stub, tag that concept on the stub too, citing the critic.
- If a source says which character or versions of the earlier work it drew from, put that in [`origin`](README.md#what-exactly-it-drew-from). The earlier work has to list them first, so add that one `depicts` entry or version to it, with a source, even if it is a stub.
- Only look backwards. What this work influenced is recorded when the later work is added.

## 7. Add characters and places, if needed
Add an [entity](README.md#entities) only in one of these cases:
- Another work in the data depicts it too.
- A source says that it drew from something, and not just the whole work.
- A later work drew from it in particular.

An idea of its own isn't enough, or a game with a big cast would need an entry for everyone. Tag that idea on the work, and name the character in the claim's `note`. If a case above comes up later, add the entity then and move its ideas to it.

## 8. Verify
1. Match every quote with `stemma quotes`, then read the text around it to confirm who is speaking and about what. A match alone doesn't show either. Then cover the note and ask whether [the quote proves its claim](README.md#collecting-sources) by itself. Add `checked` only when it does.
2. Look for a [second, independent source](README.md#grading-evidence) for each claim that rests on one report or one critic.
3. Run `uv run stemma check` and `uv run pytest`.
4. List what your branch left open, by comparing its check with the one on `main`:
   ```sh
   git fetch origin main && mkdir -p build/main
   git archive origin/main data | tar -x -C build/main
   uv run stemma --data build/main/data check > build/before.txt
   uv run stemma check > build/after.txt
   diff build/before.txt build/after.txt
   ```
5. Run `uv run stemma view` and open the work on the page. Its evidence should read correctly to someone who hasn't seen the sources.

## 9. Open a pull request
Merging publishes it, so the reviewer decides when. Use these headings:
- **What was added:** the work, its versions, and any new stubs, concepts, makers and entities.
- **Judgement calls:** each choice someone could reasonably have made differently, with the quote beside the claim. Leave out the clear-cut ones.
- **Gaps:** every new line from the comparison in step 8, and every place in step 3 that had nothing, with what you tried.

Then add the links that the `archive` job prints to `data/sources.yaml`.

## When it is finished
A work is ready to merge when all of these are true:
- [ ] Every version of the work has a source for its date.
- [ ] The studio or author is credited, and so is whoever led the work, or the gaps say that no source names a lead.
- [ ] All five places in step 3 were searched.
- [ ] Every concept in the list was considered, and `considered` has the date.
- [ ] Every quote is checked, or listed as a gap with the reason.
- [ ] `stemma check` and the tests pass.
- [ ] Every remaining gap is in the pull request.

Gaps don't block a merge. Hidden ones do. A work with no maker interview can be finished, as long as the pull request says so.
