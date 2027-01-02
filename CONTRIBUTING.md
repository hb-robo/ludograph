# Adding a work
Follow these steps in order whenever someone asks to add a work, such as "add Overwatch". They say what to do and when to stop. The [README](README.md) says what makes a claim valid, and each step links to the part that applies.

To add a season or another version to a work that is already here, such as "add Season 1 of Overwatch", or to go back for its characters, start at [adding to a work already here](#adding-to-a-work-already-here).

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

**Then search for each character and feature by name.** A search for the whole work misses what its makers said about one part of it. This matters most for a first version: everyone in it arrived at once, while a character added later often gets an announcement of their own.
1. List the main cast, or everyone the player can choose, and the features that makers and reviewers single out.
2. Start with sources that cover many of them at once, such as cast interviews, panels and art books. Cross off each one whose origin is explained.
3. For each one left, do two searches: the name with "inspired by" or "based on", and the name with whoever designed it, or "designer" if you don't know. Open only the results where someone may be explaining where it came from.
4. Add the rest to the work's [`nothing_found`](README.md#searches-that-found-nothing) with today's date. That means no explanation turned up, not that nothing influenced them.

If more than about 30 are left after the shared sources, search for the ones your sources discuss most and name the others as "not searched" in the pull request. Leave those out of `nothing_found`.

Stop when you have looked in all five places, finished the searches by name, and the last two sources you read added no new claim. Add every source you read about the work to `data/sources.yaml`, [even if no claim cites it](README.md#collecting-sources).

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
- If a source says that a real person inspired something, link to them as a [`person`](README.md#real-people). Use `maker` only if it was their work.
- If a source names only a series or a genre, follow [recording an influence](README.md#recording-an-influence). Don't pick a work for it.
- If a critic says how this work is like one that is a stub, tag that concept on the stub too, citing the critic.
- If a source says which character or versions of the earlier work it drew from, put that in [`origin`](README.md#what-exactly-it-drew-from). The earlier work has to list them first, so add that one `depicts` entry or version to it, with a source, even if it is a stub.
- Only look backwards. What this work influenced is recorded when the later work is added.

## 7. Add characters and places, if needed
Add an [entity](README.md#entities) only in one of these cases:
- Another work in the data depicts it too.
- A source says that it drew from something, and not just the whole work.
- A later work drew from it in particular.
- It is a [real person](README.md#real-people) who inspired something. They don't need to be in any work.

Having searched for a character isn't a reason to add them. An idea of its own isn't enough either, or a game with a big cast would need an entry for everyone. Tag that idea on the work, and name the character in the claim's `note`. If a case above comes up later, add the entity then and move its ideas to it.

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
Merging publishes it, marked ["not reviewed yet"](README.md#reviewing). Who merges, and when, is under [merging](#merging). Use these headings:
- **What was added:** the work, its versions, and any new stubs, concepts, makers and entities.
- **Judgement calls:** each choice someone could reasonably have made differently, with the quote beside the claim. Leave out the clear-cut ones. Include every claim you removed, because the page can't mark what is gone. Hayden starts from this list when reviewing afterwards.
- **Gaps:** every new line from the comparison in step 8, and every place in step 3 that had nothing, with what you tried. Name the characters and features that are in `nothing_found` and the ones that are "not searched", as two separate lists.

Then add the links that the `archive` job prints to `data/sources.yaml`.

## Merging
**Hayden's and Claude's data pull requests merge once the checks pass and the finish list below is done.** Hayden reviews them afterwards, on the page or in the merged pull request.

These wait for Hayden to approve them first:
- Anything outside `data/`: code, the schema, these rules, the workflows.
- A change to a concept that is already in the list: its name, id, definition or `variant_of`, or removing it. It would change what every work with that concept says. Adding a new concept doesn't wait.
- A pull request from anyone else.

If a data pull request needs one of these, put that part in a pull request of its own.

**Only Hayden's own review clears the label.** Claude runs `stemma review` only for works or concepts that Hayden says they have reviewed, and never in the pull request that adds them. If one changed after Hayden read it, leave out the lines for what is new and say so. The marks are data, so that pull request merges by the same rule.

## When it is finished
A work is ready to merge when all of these are true:
- [ ] Every version of the work has a source for its date.
- [ ] The studio or author is credited, and so is whoever led the work, or the gaps say that no source names a lead.
- [ ] All five places in step 3 were searched.
- [ ] Every character and feature listed in step 3 has a claim about where it came from, or is in `nothing_found`, or is in the gaps as "not searched".
- [ ] Every concept in the list was considered, and `considered` has the date.
- [ ] Every quote is checked, or listed as a gap with the reason.
- [ ] `stemma check` and the tests pass.
- [ ] Every remaining gap is in the pull request.

Gaps don't block a merge. Hidden ones do. A work with no maker interview can be finished, as long as the pull request says so.

## Adding to a work already here
### A season or another version
Work out what changed first, then search for who made each change and why. Searching for the season's influences directly mostly finds critics' comparisons, which can't establish one.
1. **Set up.** Name the branch `add-<work>-<version>` and edit the work's existing file.
2. **Pin down the version.** Find a source for its date, and check what the game was called and who led it then. Season numbers can restart, so make sure each source means the same one.
3. **List what changed** since the version just before it, even if that one isn't in the data. Use patch notes, the makers' posts and reviews from the time. Include:
   - every character or mode that was added or removed
   - any other change that gives the game or a character a concept, or takes one away, even for a while. When Overwatch's Cassidy had a homing grenade for a time, that is a concept with a `since` and an `until`.
   - any other change that a source you read says drew from another work or maker

   Leave out the rest, such as number changes and bug fixes, even if a source explains them. Losing that detail is fine. Don't search for those changes, and don't list them as "not searched" or as gaps.
4. **Search for each change.** Look in the five places in step 3 for this version, then search by name, with the changes as your list. In `nothing_found`, give each of them this `version`, once point 6 lists it. The same rules say when to stop.
5. **Record only what changed,** following steps 4 to 7. Use [`since` and `until`](README.md#versions-and-remakes): something removed has the version before as its `until`. Consider each concept for the changes only, and leave the work's `considered` date as it is.
6. **List the version only if a claim starts or ends in it.** If none does, add the sources you read and say so in the pull request. Name the empty searches there too, because `nothing_found` can't point to a version that isn't listed. That is a finished result.
7. **Verify and open a pull request** with steps 8 and 9. Under "What was added", list every change from point 3, including those that led to no claim. The finish list applies to what you added.

### Its characters or features
If nobody has searched for them by name, do that part of step 3, then steps 6 to 9. Name the branch `add-<work>-cast`, or after the feature. Skip the ones already in the work's `nothing_found`, unless you have a new source to try. If that explains one, remove its entry. If not, change its date.
