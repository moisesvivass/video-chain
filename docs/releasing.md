# Cut a release

For the maintainer. A release is a git tag `vX.Y.Z` on `main`. Pushing the tag starts the `release`
workflow, which builds `video-chain.mcpb`, checks it, and publishes a GitHub release with two files:
`video-chain.mcpb` and `video-chain.mcpb.sha256`. Nothing is built or uploaded by hand.

The download link in the docs always points at the newest release:
https://github.com/moisesvivass/video-chain/releases/latest/download/video-chain.mcpb

## The six steps

1. **Pick the version** (`X.Y.Z`, [Semantic Versioning](https://semver.org/)). Start a branch.
2. **Set the version in three places**, all the same (the tag in step 5 is `v` plus this number):
   - `pyproject.toml`: `version = "X.Y.Z"`
   - `extension/manifest.json`: `"version": "X.Y.Z"`
   - `src/videochain/__init__.py`: `__version__ = "X.Y.Z"`

   Then refresh the lock file:
   ```
   uv lock
   ```
3. **Write the changelog section.** In `CHANGELOG.md`, rename `## [Unreleased]` to `## [X.Y.Z]` and add an
   empty `## [Unreleased]` above it. The release notes are this section, word for word, so write it for the
   people who use video-chain.
4. **Check it locally**, then open the pull request and merge it once every check is green:
   ```
   uv sync --locked
   uv run pytest -q
   uv run python scripts/build_extension.py
   uv run python scripts/smoke_extension.py dist/video-chain.mcpb
   uv run python scripts/smoke_extension.py dist/video-chain.mcpb --clean
   ```
   The build stops if the two versions differ or the manifest's tools do not match the server's. The last two
   commands unpack the bundle, start it the way Claude Desktop does, and call its `setup` tool. `--clean` does it as
   on a computer with no uv and no Python.
5. **Tag the merge commit on `main` and push the tag:**
   ```
   git switch main
   git pull --ff-only
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
6. **Watch the `release` workflow**, then check the result:
   ```
   gh run watch
   gh release view vX.Y.Z
   ```
   The release must list both files. Download the bundle from the link at the top of this page and install it
   in Claude Desktop once.

## What the workflow refuses

| It stops when | What to do |
|---|---|
| The tag is not `v` plus the version in `pyproject.toml` | Delete the tag, fix the version or the tag, tag again. |
| `extension/manifest.json` has another version | Make it equal to `pyproject.toml`. |
| `CHANGELOG.md` has no `## [X.Y.Z]` section, or it is empty | Write it, merge, tag again. |
| The bundle holds a file that must not ship, or the manifest does not validate | Fix `scripts/build_extension.py` or the manifest. |
| A release for this tag already exists | A published release is never replaced. Cut the next patch version instead. |

To delete a tag that produced no release:

```
git push origin --delete vX.Y.Z
git tag -d vX.Y.Z
```

## Try the build without publishing

On GitHub: **Actions**, then **release**, then **Run workflow**. It builds and checks the bundle and keeps it
as a workflow artifact for 7 days. It publishes nothing.

## Check a download

Each release carries the bundle's SHA-256. With both files in one folder:

```
sha256sum -c video-chain.mcpb.sha256
```

On a Mac use `shasum -a 256 -c video-chain.mcpb.sha256`. On Windows, compare the output of
`Get-FileHash video-chain.mcpb` with the first word of the `.sha256` file.

The bundle is not signed. The checksum proves the file is the one the workflow built from the tagged commit.
