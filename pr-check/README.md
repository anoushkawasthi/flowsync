# BuildBerry Review

The pull request check. When a pull request goes against a decision the team made, it leaves one comment: which decision, why the team made it, and the file and line that goes against it. With a valid `site-address`, it also links to the decision's page.

- It reads the decisions in `.buildberry/decisions/` on the default branch, never the ones in the pull request.
- It reads the pull request through GitHub's API. It never checks out, builds or runs the pull request's code.
- It comments only when the judge is sure. "Fine" and "not sure" leave no new comment.
- A new push edits the same comment. Only a "fine" verdict changes it to say the conflict is fixed. "Not sure" leaves an earlier comment as it is.
- It never fails, blocks or merges a pull request. If GitHub or Claude can't be reached, it prints one line in the log.

## Add it to a project

1. Make sure the project's default branch has decision files in `.buildberry/decisions/`. BuildBerry writes them there after a meeting.
2. In the project on GitHub, open **Settings → Secrets and variables → Actions → New repository secret**. Name it `BUILDBERRY_CLAUDE_KEY` and paste the Claude key.
3. Add the file `.github/workflows/decision-check.yml`:

   ```yaml
   name: Decision check
   on:
     pull_request:
       types: [opened, synchronize, reopened, edited]

   # Read the code, write the comment, nothing else.
   permissions:
     contents: read
     pull-requests: write

   # A new push stops the run for the one before, so two runs never write at once.
   concurrency:
     group: decision-check-${{ github.event.pull_request.number }}
     cancel-in-progress: true

   jobs:
     check:
       runs-on: ubuntu-latest
       timeout-minutes: 10
       steps:
         - uses: anoushkawasthi/buildberry/pr-check@<commit>
           with:
             claude-key: ${{ secrets.BUILDBERRY_CLAUDE_KEY }}
             site-address: https://your-board.example.com
             limit-usd: "0.50"
   ```

   Put a whole commit ID in place of `<commit>`, such as the newest one on `main`: `gh api repos/anoushkawasthi/buildberry/commits/main --jq .sha`. Don't add `actions/checkout`, because the check doesn't need the code.
4. Open a pull request. The run shows up under **Checks**, and its log ends with one line that says what it did.

| Input | What it does | Default |
|---|---|---|
| `claude-key` | The Claude key. Without it the run prints one line and stops. | empty |
| `site-address` | The decision site. The comment links to `<site-address>/decision?id=<id>`. Only `http` and `https` work, and while it's empty or wrong there's no link. | empty |
| `limit-usd` | The most one run may spend on Claude. Each run starts with an empty counter. | `0.50` |
| `github-token` | Reads the pull request and writes the comment. | the run's own token |

Pull requests from forks get no secrets and a token that can't write, so the check prints one line and leaves no comment there.

## Try it from your own computer

In `agent/`, with `BUILDBERRY_CLAUDE_KEY=...` in `agent/.env` and `gh` signed in:

```sh
uv run buildberry check-pr owner/name 12
```

It uses the same code as the Action, and the settings in `agent/settings/prcheck.toml`. It comments as you, so try it on a test project.

## How it was checked

`scripts/check agent prcheck` runs the tests in `agent/tests/prcheck/`. They use a made-up GitHub and saved Claude replies, so they need no key and no network.
