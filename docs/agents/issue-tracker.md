# Issue tracker: GitHub

Issues and PRs live on `github.com/DXkumaTeam/dxkuma-bot`, operated with the `gh` CLI.

## Conventions

- **Create**: `gh issue create --title "..." --body-file note.md --label "..."`
- **View**: `gh issue view <N> --comments`
- **List**: `gh issue list --state open --label "..."`
- **Comment**: `gh issue comment <N> --body "..."`
- **Label**: `gh issue edit <N> --add-label "..."`
- **Close vs resolve**: `gh issue close <N> --reason "not planned"` / `--reason completed`
- **PRs**: `gh pr create --fill`, read with `gh pr view <N>`, merge with `gh pr merge <N> --squash`

Labels are free-form; prefix state labels with `状态：`. Reference other issues/PRs with `#N`.

## When a skill says "publish to the issue tracker"

Create a GitHub issue with `gh issue create`.

## When a skill says "fetch the relevant ticket"

Run `gh issue view <N> --comments`.
