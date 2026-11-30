# Scholar-Agent Workflow

This skill now follows a fail-closed workflow for paper-note generation.

## State machine
1. Scope Contract
2. Inventory
3. Metadata Gate
4. Canary Generation
5. Batch Generation
6. Validation
7. Promotion
8. Blocked / Remediation

Step numbers follow `SKILL.md`. Validation is not a single pass: the canary is validated inside step 4 and must pass before step 5 starts, and every note in a batch is validated on its own in step 6 before step 7.

## Mandatory rules
- New jobs must generate a single-paper canary and validate it before batch generation.
- Every note in a batch is validated on its own; a pass on one note never covers another.
- Initial outputs go to staging only.
- Validation is required before promotion.
- Validation failure blocks promotion.
- Missing metadata blocks full-note generation.
- Quick summaries are allowed only when explicitly requested and must be labeled as non-scholar deliverables.

## Suggested staging layout
- `paper-notes/.staging/<job-id>/`

## Suggested canonical layout
- `paper-notes/<domain>/<paper-folder>/<paper-folder>.md`
- or `paper-notes/<domain>/<paper-folder>/note.md`

The important property is uniqueness and stability, not the exact filename choice.
