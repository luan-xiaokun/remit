"""Exact-revision curation for two native forms, without automatic human decisions."""

from __future__ import annotations

from dataclasses import dataclass

from remit.reconstruction import native
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    closed,
    identified,
    text,
)
from remit.reconstruction.sources import SourceSet
from remit.reconstruction.verification import (
    fast_copy,
    reuse_verified,
    verification_session,
)
from remit.storage.serialization import canonical_json_bytes


def _bounded_native(call, *args):
    try:
        return call(*args)
    except CurationError:
        raise
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as error:
        raise CurationError("curation.native_contract") from error


def _blob_items(value):
    if value is None:
        return ()
    if type(value) is not dict or len(value) > 4096:
        raise CurationError("curation.native_blobs")
    total = 0
    for path, raw in value.items():
        if type(path) is not str or type(raw) is not bytes or len(raw) > 32_000_000:
            raise CurationError("curation.native_blobs")
        total += len(raw)
        if total > 64_000_000:
            raise CurationError("curation.native_blobs")
    return tuple(sorted(value.items()))


@dataclass(frozen=True, slots=True)
class CurationContext(JsonRecord):
    """Original native proposal and checked source context; never an admission."""

    sources: SourceSet
    native_blobs: tuple[tuple[str, bytes], ...] = ()

    def __post_init__(self):
        JsonRecord.__post_init__(self)
        doc = self.to_dict()
        if doc.get("schema") == "reconstructed-spec-source-only-context/1":
            closed(
                doc,
                {
                    "schema",
                    "context_id",
                    "kind",
                    "source_set",
                    "native_input",
                    "synthetic",
                    "annotator",
                    "workspace_name",
                },
            )
            text(doc["annotator"], 120)
            text(doc["workspace_name"], 64)
            if (
                not isinstance(self.sources, SourceSet)
                or doc["source_set"] != self.sources.to_dict()
                or type(doc["synthetic"]) is not bool
                or self.native_blobs != ()
                or doc["native_input"]
                != native.source_only_input(doc["kind"], self.sources)
            ):
                raise CurationError("curation.source_only_binding")
            body = {k: v for k, v in doc.items() if k != "context_id"}
            if identified("curation-context", body, "context_id") != doc:
                raise CurationError("curation.context_identity")
            return
        closed(
            doc,
            {
                "schema",
                "context_id",
                "kind",
                "source_set",
                "native_input",
                "proposal",
                "producer",
                "native_packet",
                "synthetic",
            },
        )
        if (
            doc["schema"] != "reconstructed-spec-curation-context/1"
            or type(doc["synthetic"]) is not bool
        ):
            raise CurationError("curation.context")
        if (
            not isinstance(self.sources, SourceSet)
            or doc["source_set"] != self.sources.to_dict()
        ):
            raise CurationError("curation.source_binding")
        if type(self.native_blobs) is not tuple or any(
            type(p) is not tuple
            or len(p) != 2
            or type(p[0]) is not str
            or type(p[1]) is not bytes
            for p in self.native_blobs
        ):
            raise CurationError("curation.native_blobs")
        if (
            len(dict(self.native_blobs)) != len(self.native_blobs)
            or _blob_items(dict(self.native_blobs)) != self.native_blobs
        ):
            raise CurationError("curation.native_blobs")
        _bounded_native(
            native.check_input,
            doc["kind"],
            doc["native_input"],
            self.sources,
            dict(self.native_blobs),
        )
        packet = _bounded_native(
            native.compile_initial,
            doc["kind"],
            doc["native_input"],
            doc["proposal"],
            doc["producer"],
        )
        if packet != doc["native_packet"]:
            raise CurationError("curation.packet_binding")
        body = {k: v for k, v in doc.items() if k != "context_id"}
        if identified("curation-context", body, "context_id") != doc:
            raise CurationError("curation.context_identity")

    @property
    def context_id(self):
        return self.to_dict()["context_id"]

    def review_sources(self):
        """Available source aliases for human additions, not new extraction coverage."""
        doc = self.to_dict()
        return _bounded_native(
            native.review_input, doc["kind"], doc["native_input"], self.sources
        )


def _record(body):
    return JsonRecord(canonical_json_bytes(body))


def _revision(
    context,
    content,
    native_record,
    *,
    parents,
    change,
    origin,
    source_observations=(),
    inherited_fields=None,
):
    doc = context.to_dict()
    return identified(
        "curation-revision",
        {
            "schema": "reconstructed-spec-curation-revision/1",
            "kind": doc["kind"],
            "package_id": context.sources.package_id,
            "context_id": context.context_id,
            "content": content,
            "native_revision": native_record,
            "parent_revision_refs": list(parents),
            "change_kind": change,
            "origin": origin,
            "source_observations": list(source_observations),
            "inherited_fields": inherited_fields or {},
            "source_spans": _bounded_native(
                native.source_support,
                doc["kind"],
                native_record,
                doc["native_input"],
                context.sources,
                source_observations,
            ),
        },
        "revision_id",
    )


def _initial(context):
    doc = context.to_dict()
    if doc["schema"] == "reconstructed-spec-source-only-context/1":
        return []
    pairs = native.initial_forms(doc["kind"], doc["native_packet"], doc["proposal"])
    return [
        _revision(
            context,
            content,
            record,
            parents=[],
            change="extraction",
            origin=doc["producer"],
        )
        for content, record in pairs
    ]


def start_curation(
    *,
    kind,
    sources,
    native_input,
    proposal,
    producer,
    synthetic=False,
    native_blobs=None,
):
    """Import native proposals into a new empty review journal; no old decision migration."""
    supplied = checked_json(
        {
            "kind": kind,
            "native_input": native_input,
            "proposal": proposal,
            "producer": producer,
            "synthetic": synthetic,
        }
    )
    packet = _bounded_native(
        native.compile_initial,
        kind,
        supplied["native_input"],
        supplied["proposal"],
        supplied["producer"],
    )
    body = identified(
        "curation-context",
        {
            "schema": "reconstructed-spec-curation-context/1",
            "source_set": sources.to_dict(),
            **supplied,
            "native_packet": packet,
        },
        "context_id",
    )
    context = CurationContext(
        canonical_json_bytes(body), sources, _blob_items(native_blobs)
    )
    return context, _journal(context, [])


def read_context(document, *, sources, native_blobs=None):
    return CurationContext(
        canonical_json_bytes(checked_json(document)),
        sources,
        _blob_items(native_blobs),
    )


def start_source_only_curation(
    *, kind, sources, annotator, workspace_name, synthetic=False
):
    """Start blank human annotation; no fabricated extraction or producer context."""
    body = identified(
        "curation-context",
        {
            "schema": "reconstructed-spec-source-only-context/1",
            "kind": kind,
            "source_set": sources.to_dict(),
            "native_input": native.source_only_input(kind, sources),
            "annotator": annotator,
            "workspace_name": workspace_name,
            "synthetic": synthetic,
        },
        "context_id",
    )
    context = CurationContext(canonical_json_bytes(body), sources)
    return context, _journal(context, [])


def _journal(context, events):
    return _record(
        identified(
            "curation-journal",
            {
                "schema": "reconstructed-spec-curation-journal/1",
                "context_id": context.context_id,
                "events": events,
            },
            "journal_id",
        )
    )


def _read(context, journal):
    if not isinstance(context, CurationContext):
        raise CurationError("curation.context")
    doc = (
        journal.to_dict() if isinstance(journal, JsonRecord) else checked_json(journal)
    )
    key = ("endpoint-journal", canonical_json_bytes(doc), context.canonical_bytes)
    return reuse_verified(key, lambda: _read_uncached(context, doc), fast_copy)


def _read_uncached(context, doc):
    closed(doc, {"schema", "context_id", "journal_id", "events"})
    if type(doc["events"]) is not list:
        raise CurationError("curation.events")
    if _journal(context, doc["events"]).to_dict() != doc:
        raise CurationError("curation.journal_binding")
    revisions = {r["revision_id"]: r for r in _initial(context)}
    decisions, groups = {}, []
    previous = None
    for event in doc["events"]:
        common = {
            "event_id",
            "previous_event_ref",
            "context_id",
            "kind",
            "author",
            "reason",
        }
        if type(event) is not dict:
            raise CurationError("curation.event")
        kind = event.get("kind")
        closed(
            event,
            common
            | (
                {"subject", "decision", "authority"}
                | ({"corrects_event_ref"} if kind == "decision-correction" else set())
                if kind in ("decision", "decision-correction")
                else {"parents", "outputs", "author_kind"}
            ),
        )
        body = {k: v for k, v in event.items() if k != "event_id"}
        if (
            identified("curation-event", body, "event_id") != event
            or event["previous_event_ref"] != previous
            or event["context_id"] != context.context_id
        ):
            raise CurationError("curation.event_binding")
        text(event["author"], 120)
        text(event["reason"])
        context_doc = context.to_dict()
        if context_doc["schema"] == "reconstructed-spec-source-only-context/1" and (
            event["author"] != context_doc["annotator"]
            or (
                kind not in ("decision", "decision-correction")
                and event.get("author_kind") != "human"
            )
        ):
            raise CurationError("curation.source_only_author")
        if kind in ("decision", "decision-correction"):
            subject = event["subject"]
            if (
                type(subject) is not str
                or subject not in revisions
                or event["decision"] not in ("accept", "reject", "defer")
            ):
                raise CurationError("curation.decision_subject")
            prior = decisions.get(subject)
            if kind == "decision-correction":
                if prior is None or event["corrects_event_ref"] != prior["event_id"]:
                    raise CurationError("curation.stale_decision_correction")
            elif prior and prior["decision"] in ("accept", "reject"):
                raise CurationError("curation.decision_subject")
            allowed = (
                {"synthetic-test"}
                if context.to_dict()["synthetic"]
                else {"human", "automatic"}
            )
            if event["authority"] not in allowed:
                raise CurationError("curation.decision_authority")
            before, already_replaced = _selection(revisions, decisions, groups)
            if subject in already_replaced:
                raise CurationError("curation.superseded_subject")
            decisions[subject] = event
            if kind == "decision-correction":
                after, _ = _selection(revisions, decisions, groups)
                if set(after) - set(before) - {subject}:
                    raise CurationError(
                        "curation.correction_restores_replaced_revision"
                    )
                if event["decision"] != "accept" and set(before) - set(after) - {
                    subject
                }:
                    raise CurationError("curation.correction_changes_other_revisions")
        elif kind in ("add", "edit", "split", "merge"):
            parents, outputs = event["parents"], event["outputs"]
            _cardinality(kind, parents, outputs, revisions)
            _, already_replaced = _selection(revisions, decisions, groups)
            if set(parents) & already_replaced:
                raise CurationError("curation.superseded_parent")
            if any(
                type(r) is not dict or not {"content", "source_observations"} <= set(r)
                for r in outputs
            ):
                raise CurationError("curation.revision_shape")
            expected = _outputs(
                context,
                revisions,
                parents,
                [r["content"] for r in outputs],
                kind,
                event["author"],
                event["author_kind"],
                event["reason"],
                outputs[0]["source_observations"],
            )
            if outputs != expected or any(
                r["revision_id"] in revisions for r in outputs
            ):
                raise CurationError("curation.revision_binding")
            revisions.update({r["revision_id"]: r for r in outputs})
            groups.append(
                {"parents": parents, "outputs": [r["revision_id"] for r in outputs]}
            )
        else:
            raise CurationError("curation.change_kind")
        _selection(revisions, decisions, groups)
        previous = event["event_id"]
    current, replaced = _selection(revisions, decisions, groups)
    return doc, revisions, decisions, current, sorted(replaced)


def _selection(revisions, decisions, groups):
    accepted = {r for r, d in decisions.items() if d["decision"] == "accept"}
    replaced, completed = set(), set()
    # Later refinement can stand for a draft, but all split outputs still need
    # acceptance (directly or through their own completed replacement).
    for _ in range(len(groups) + 1):
        ready = {
            i for i, g in enumerate(groups) if set(g["outputs"]) <= accepted | replaced
        }
        if ready <= completed:
            break
        completed |= ready
        replaced |= {p for i in completed for p in groups[i]["parents"]}
    consumed = [p for i in completed for p in groups[i]["parents"]]
    if len(consumed) != len(set(consumed)):
        raise CurationError("curation.competing_replacement")
    held = {o for i, g in enumerate(groups) if i not in completed for o in g["outputs"]}
    for _ in range(len(groups) + 1):
        more = {o for g in groups if set(g["parents"]) & held for o in g["outputs"]}
        if more <= held:
            break
        held |= more
    return sorted(accepted - replaced - held), replaced


def _cardinality(change, parents, outputs, revisions):
    if (
        type(change) is not str
        or type(parents) is not list
        or type(outputs) is not list
        or len(parents) > 24
        or len(outputs) > 24
    ):
        raise CurationError("curation.revision_parents")
    if any(type(p) is not str or p not in revisions for p in parents) or len(
        set(parents)
    ) != len(parents):
        raise CurationError("curation.revision_parents")
    valid = {
        "add": len(parents) == 0 and len(outputs) == 1,
        "edit": len(parents) == 1 and len(outputs) == 1,
        "split": len(parents) == 1 and len(outputs) >= 2,
        "merge": len(parents) >= 2 and len(outputs) == 1,
    }
    if not valid.get(change, False):
        raise CurationError("curation.revision_parents")


def _outputs(
    context,
    revisions,
    parents,
    contents,
    change,
    author,
    author_kind,
    reason,
    source_observations,
):
    if author_kind not in ("human", "assistant"):
        raise CurationError("curation.author_kind")
    text(author, 120)
    text(reason)
    origin = {"kind": author_kind + "-revision", "author": author, "reason": reason}
    doc = context.to_dict()
    selections = {}
    for row in [r for p in parents for r in revisions[p]["source_observations"]] + list(
        source_observations
    ):
        closed(row, {"alias", "path", "start_line", "end_line"})
        if type(row["alias"]) is not str:
            raise CurationError("curation.observation_alias")
        if row["alias"] in selections and selections[row["alias"]] != row:
            raise CurationError("curation.source_selection_conflict")
        selections[row["alias"]] = row
    source_observations = [selections[a] for a in sorted(selections)]
    return [
        _revision(
            context,
            content,
            _bounded_native(
                native.compile_revision,
                doc["kind"],
                content,
                doc["native_input"],
                context.sources,
                origin,
                [revisions[p] for p in parents],
                change,
                source_observations,
            ),
            parents=parents,
            change=change,
            origin=origin,
            source_observations=source_observations,
            inherited_fields=_inherited_fields(
                content, [revisions[p] for p in parents]
            ),
        )
        for content in contents
    ]


def _inherited_fields(content, parents):
    """Preserve exact unchanged subtrees, not just a coarse revision author."""
    inherited = {}
    for parent in parents:

        def visit(after, before, pointer):
            if after == before:
                inherited.setdefault(pointer, []).append(parent["revision_id"])
            elif type(after) is dict and type(before) is dict:
                # A changed semantic field belongs to the new proposal author;
                # do not mistake an unchanged support member for the whole fact.
                if "presence" in after:
                    return
                for key in after.keys() & before.keys():
                    visit(
                        after[key],
                        before[key],
                        pointer + "/" + key.replace("~", "~0").replace("/", "~1"),
                    )
            elif type(after) is list and type(before) is list:
                # Structural arrays can move/split; unchanged elements at the
                # same position are the only mechanically inherited assertions.
                for index, (left, right) in enumerate(zip(after, before)):
                    visit(left, right, pointer + "/" + str(index))

        visit(content, parent["content"], "")
    return {pointer: sorted(refs) for pointer, refs in sorted(inherited.items())}


def _append(context, journal, body):
    doc = (
        journal.to_dict() if isinstance(journal, JsonRecord) else checked_json(journal)
    )
    event = identified(
        "curation-event",
        {
            "context_id": context.context_id,
            "previous_event_ref": doc["events"][-1]["event_id"]
            if doc["events"]
            else None,
            **body,
        },
        "event_id",
    )
    result = _journal(context, doc["events"] + [event])
    curation_view(context, result)
    return result


@verification_session
def propose_revision(
    context,
    journal,
    *,
    change,
    parents,
    contents,
    author,
    author_kind,
    reason,
    source_observations=(),
):
    """Create a draft; neither assistant nor human authorship implies acceptance."""
    _, revisions, _, _, _ = _read(context, journal)
    if type(source_observations) not in (list, tuple) or len(source_observations) > 64:
        raise CurationError("curation.source_observations")
    supplied = checked_json(
        {
            "parents": parents,
            "contents": contents,
            "source_observations": list(source_observations),
        }
    )
    _cardinality(change, supplied["parents"], supplied["contents"], revisions)
    outputs = _outputs(
        context,
        revisions,
        supplied["parents"],
        supplied["contents"],
        change,
        author,
        author_kind,
        reason,
        supplied["source_observations"],
    )
    return _append(
        context,
        journal,
        {
            "kind": change,
            "parents": supplied["parents"],
            "outputs": outputs,
            "author": author,
            "author_kind": author_kind,
            "reason": reason,
        },
    )


@verification_session
def record_decision(
    context,
    journal,
    *,
    subject,
    decision,
    reviewer,
    reason,
    human_confirmed=False,
    corrects_event_ref=None,
):
    """Record a review decision; reviewers named "auto:..." are automatic steps."""
    _read(context, journal)
    return _append(
        context,
        journal,
        {
            "kind": "decision" if corrects_event_ref is None else "decision-correction",
            **(
                {"corrects_event_ref": corrects_event_ref}
                if corrects_event_ref is not None
                else {}
            ),
            "subject": subject,
            "decision": decision,
            "author": reviewer,
            "reason": reason,
            "authority": "synthetic-test"
            if context.to_dict()["synthetic"]
            else "automatic"
            if reviewer.startswith("auto:")
            else "human",
        },
    )


@verification_session
def curation_view(context, journal):
    """Reconstruct current accepted content and complete audit history."""
    doc, revisions, decisions, current, replaced = _read(context, journal)
    return _record(
        {
            "journal_id": doc["journal_id"],
            "context_id": context.context_id,
            "revisions": list(revisions.values()),
            "decisions": decisions,
            "current_accepted": current,
            "superseded": replaced,
            "unreviewed": sorted(set(revisions) - set(decisions) - set(replaced)),
            "deferred": sorted(
                r
                for r, d in decisions.items()
                if d["decision"] == "defer" and r not in replaced
            ),
        }
    )


__all__ = [
    "CurationContext",
    "start_curation",
    "start_source_only_curation",
    "read_context",
    "curation_view",
    "propose_revision",
    "record_decision",
]
