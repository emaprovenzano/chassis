# Releasing chassis

A release is a tag. `.github/workflows/release.yml` does the rest: it builds the UI and the package,
creates a GitHub Release with the wheel and the sdist, and publishes to PyPI.

## One-time setup on PyPI (trusted publishing, no token in the repo)

1. Sign in at <https://pypi.org>, then *Your projects* → *Publishing* → *Add a new pending
   publisher* (the project does not exist yet, so it is a **pending** publisher):
   - PyPI project name: `chassis-ai`
   - Owner: `emaprovenzano`
   - Repository name: `chassis`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
2. On GitHub, in the repository *Settings* → *Environments*, create an environment named `pypi`
   with yourself as required reviewer, so that nothing is published without your click.

The first successful publish turns the pending publisher into a normal one.

The workflows name every action by commit, not by tag: a tag can be moved to other code. To update one,
put the commit of the new version in its place, and the version in the comment beside it.

## Each release

1. Set the new version in `backend/pyproject.toml` and merge it to `main`.
2. Tag exactly that version and push the tag:

   ```sh
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```

The workflow fails at its first step, before anything is built or uploaded, when the tag is not
`v` + the version in `backend/pyproject.toml`. A failed run publishes nothing; fix it and tag again
(delete the failed tag first: `git push --delete origin vX.Y.Z`, `git tag -d vX.Y.Z`).
