### Repos

My repos are cloned under `~/repos`. If one isn't there, find it with `gh search repos --owner amdigital-co-uk <name>` and ask me before cloning.

If I mention using "feature branching" workflow/strategy/approach, it means that the current repo has `feature/*` protected. Thus create and push `feature/{name}` off main, then create `work/{name}` off the feature and commit to the work branch, then push and PR targeting the feature branch. Subsequent work should continue pushing fresh work branches off the feature branch, and PRs target the feature branch until such time as the feature branch is ready to merge to main.
