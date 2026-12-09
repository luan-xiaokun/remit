# Source-only Reference Annotation

For the current simplified human-reference trial, use the [short Web
UI](core_reference.md). The instructions below describe the earlier full-model
annotation entry, not the new short forms. Its saved workspaces remain unchanged.

Start with a selected static package and empty Interaction, Authorization and
Relationship lists. This entry does not run extraction, read system proposals or
offer model suggestions. It shares frozen models and human revision machinery
with Assisted Review, but uses a separate workspace.

## Start and reopen

From the repository root with its local environment:

```sh
.venv/bin/python \
  -m remit.reconstruction.reference_command start reviewer-one-sample \
  --package path/to/selected-skill --annotator reviewer-one

.venv/bin/python \
  -m remit.reconstruction.reference_command serve reviewer-one-sample \
  --annotator reviewer-one --port 8768
```

Open the private loopback URL printed by the server. `serve` reopens saved work;
do not `start` again on the same name. Ctrl+C stops only the server. Default
storage is ignored `outputs/reference-annotations`; all commands accept
`--workspaces-dir`. For a second annotator, create a different name and annotator
from the same package without copying journals or browser drafts.

The source reader shares canonical identity and inert byte retention with the
normal runner. No package program is executed. Non-retained files remain explicit
inventory entries. The native Auth source form currently supports at most 99
retained files; larger packages fail, rather than silently narrowing the scope.

## Annotate

1. Read source first. Reference supplies no system citation marks.
2. Choose **Add missing object**. Collections start empty and fields unchecked/
   unknown, not filled from an existing system candidate.
3. Select source lines and **Use selected lines as evidence**. In the relevant
   Source support section, **Attach selected source lines** and explain the
   interpretation. Top-level Interaction grouping and Auth primary support also
   have this control. Auth primary support needs a corresponding source-role row.
4. Fill supported semantics; unknown fields may require an explanatory note.
   Mechanical validation checks structure/evidence references, not interpretation.
5. **Save pending revision**, inspect it, then accept/reject/defer explicitly.
   Edit creates a new revision. Split/merge preserve lineage; merge starts from
   one parent and requires manual reconciliation. A complete accepted split group
   replaces its parent, not its first accepted child alone.
6. After accepting both endpoint kinds, manually add Relationships. The map and
   worklist distinguish unexamined pairs from reviewed does_not_apply. Accepting
   unresolved applicability is not deferring review. Applicability is neither
   permission nor satisfaction.

An accepted endpoint replacement makes previous links stale; pending edits do
not. Rebinding creates new Relationship content and requires another decision.
Source jumps, diffs, keyboard shortcuts and draft recovery remain available.
There is no automatic acceptance, Relationship proposal or LLM assistant.

## Export and audit

Use **Export reference annotation**, or:

```sh
.venv/bin/python \
  -m remit.reconstruction.reference_command show reviewer-one-sample

.venv/bin/python \
  -m remit.reconstruction.reference_command export reviewer-one-sample \
  --output outputs/reviewer-one-reference.json
```

Exports include current accepted contents, unresolved/review/stale accounts and
exact audit references. Unsaved browser drafts are excluded. These are private
source-bearing annotations, **not adjudicated gold**. Preserve the workspace for
full revision/decision replay. `read_annotation_export` verifies against current
journals; old exports are not current after additional annotation.

The server uses loopback tokens and exact Host/Origin checks, not multi-user
authentication. Keep its URL private. Drafts may contain source-derived content;
clear browser storage on shared devices. Separate timestamped intent/applied
receipts accompany immutable journals. On uncertain writes, reload before retry.
Source-open events do not prove reading or measure work saved.

Independent gold construction still requires unexposed annotators, independent
samples, an annotation protocol and explicit disagreement adjudication. UI
isolation does not itself establish those research conditions.
