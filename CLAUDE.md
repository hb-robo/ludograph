# Stemma
- **Asked to add a work ("add Overwatch")?** Follow [CONTRIBUTING.md](CONTRIBUTING.md) from step 1 to the finish list, without skipping or reordering steps. Use its steps as your progress checklist.
- **Asked to add a season, a version or characters to a work that is already here?** Follow [its last section](CONTRIBUTING.md#adding-to-a-work-already-here) the same way.
- **Changing any data?** Read the [README](README.md) first. It holds the rules for evidence, versions, credits and sources, and the code enforces only some of them.
- **Never mark anything as reviewed on your own.** Run `stemma review` only for what Hayden says they have reviewed. [Merging](CONTRIBUTING.md#merging) says which pull requests wait for them.
- **Never check a quote against WebFetch or any other summary.** Download the page with `curl` and run `stemma quotes` on the file.
- **If a site is blocked, don't work around it.** For a host the network refuses, list all the hosts you need and ask for them at once. For a site that turns away automated readers, add the source and let the `archive` job look for a saved copy.
