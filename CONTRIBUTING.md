# Working with this repository (git basics)

You don't need to be a git expert. These are the few commands you'll use.

## Keep your work separate: use a branch

```bash
git checkout -b my-experiments        # once: create your own branch
# ... edit files, run things ...
git status                            # what changed?
git add ffkit/plotting.py docs/       # stage the files you want to save
git commit -m "Plot perimeters every hour instead of every 30 min"
```

Commit small, working changes with a message that says *why*. Run
`pytest` before committing.

## Get updates from the main version

```bash
git checkout main
git pull
git submodule update                  # in case the pinned ForeFire changed
git checkout my-experiments
git merge main
```

## Share your changes

If you have write access, push your branch and open a pull request on GitHub:

```bash
git push -u origin my-experiments
gh pr create            # or use the "Compare & pull request" button on github.com
```

Otherwise, fork the repository on GitHub first, then push to your fork.

## What not to commit

`.gitignore` already excludes these:
- `cases/`, which holds run outputs (regenerate them with `ffkit-all`);
- downloaded LANDFIRE data (`data/landfire_*`);
- your own config files in `config/` (only `example_run.yaml` is tracked).
  To share a config, add it explicitly: `git add -f config/my_run.yaml`.

Never commit passwords or tokens. Avoid committing large files (> 50 MB).

## Code conventions

- Every module starts with a docstring explaining what it does, its inputs
  and outputs. Keep that up to date when you change behaviour.
- Comments explain *why*, especially workarounds. Link to the relevant
  `docs/06_known_issues.md` entry.
- New behaviour gets a test in `tests/`.
