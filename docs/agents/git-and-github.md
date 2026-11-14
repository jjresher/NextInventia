# Git and GitHub guide

Applies when the user asks for branches, commits, pushes, issues, pull requests, reviews, or merges.

## Branches and commits

- The usual base branch is `develop`; verify the current branch, worktree state, and remote state before acting.
- Do not mix or overwrite unrelated user changes.
- When an issue exists, name the branch `<type>/<issue>-<short-description>` as defined in `SPEC_DRIVEN_DEVELOPMENT.md`.
- Do not work directly on `main` or `develop` when preparing a branch or pull request.
- Keep commits cohesive and exclude unrelated formatting, generated artifacts, secrets, and private data.
- Put small changes and corrections (follow-up tweaks, fixes that unblock a pull request's CI) as new commits on the branch and pull request already in progress for that feature or issue, and update that pull request's description. Open a new branch or pull request only for independent work, such as another feature or issue; when unsure, ask the user.

## Publishing

Creating or modifying issues, labels, or milestones requires an explicit request, except when SDD is invoked: SDD authorizes automatic issue creation through `gh` unless the user asks for a draft only. Branches, commits, pushes, and pull requests still require an explicit request. Local implementation does not imply permission to publish it.

Before pushing or opening a pull request:

1. Review the complete diff.
2. Run the checks relevant to the changed areas.
3. Check for secrets, sensitive data, generated files, and unrelated changes.
4. Link the issue and record verification evidence in the pull request.
5. Use a draft pull request when the work is incomplete.

## Definition of Done

Every issue and every pull request has a Definition of Done (in older issues, the "Criterios de aceptación" section). Follow the rules in the "Definition of Done y cierre" section of `SPEC_DRIVEN_DEVELOPMENT.md`:

- Merge a pull request only when 100% of its Definition of Done is checked and CI passes. Pull requests use `.github/pull_request_template.md`.
- Close an issue only when 100% of its Definition of Done is checked, with the evidence for each criterion recorded in the pull request or a closing comment. Verify each criterion against the current code before checking it; do not check a box on trust.
- Criteria that can only be checked once the change is on the target branch go under "Después de fusionar" in the pull request template. Right after every merge you perform, re-read the pull request description, verify each remaining unchecked box against real state, check the ones that now hold (with dated evidence), and report which stay pending and what they wait for. Never check a box that cannot be verified yet.
- Never drop a criterion silently: strike it through with the date, the reason, and its replacement, if any.
- Issues merged into `develop` are not closed automatically by GitHub; close them manually after verifying their Definition of Done.

Every merge into `main`, including `develop` → `main`, requires explicit user authorization and must never be automatic. For other target branches, follow the workflow requested by the user. Do not merge while required CI fails, acceptance criteria remain incomplete, review threads or decisions are unresolved, blocking dependencies are open, or a migration lacks a safe execution and rollback plan.

Do not rewrite shared history or use destructive Git operations unless the user explicitly requests the exact operation.
