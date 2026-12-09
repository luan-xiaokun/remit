# Current specification export

Specification export composes existing source, native candidate, human review,
accepted snapshot and Relationship contracts. It does not execute Skill content
or migrate the production pipeline.

## Export

`specification.build_reconstructed_specification(snapshot, journal, history=())`
returns immutable current accepted contents. The record is bound to its exact
snapshot and journal bases: constructing it from different bytes is refused.
The standalone reader (`read_reconstructed_specification`) was removed on
2026-10-10 because no current command reads an export back.

The private output contains package identity, accepted Interactions and full Auth
content, accepted current relationships, unresolved applicability, review work
and audit/revision references. It preserves negative judgments without interpreting
them as permission. It does not flatten a declaration to its top-level effect.
Pending/rejected/history contents stay in journals, not the current sets.
Stale relationship references and reasons are separate. Unknown fields remain in
endpoint content; `unresolved_items` is not a second field taxonomy.

`python -m remit.reconstruction run export NAME --out FILE` writes it for a
named run. Files are private (0600), not public source-free evaluation
artifacts. Keep full audit dependencies; their evidence is not erased by export.

## Removed retained-input runner

The retained-input plan runner (`runner.py`, `runner_files.py`, `run --plan`,
`verify-run`) and the file-level `specification-export` / `specification-verify`
commands were removed on 2026-10-10. They only accepted relationship prompt
versions 1-2. [Named runs](orchestration.md) cover the same pauses
(`awaiting-endpoint-review`, `awaiting-relationship-proposals`,
`awaiting-relationship-review`, `complete`).
