"""File-layout adapters for existing discovery and single-pass reconstruction."""

import hashlib
import io
from contextlib import redirect_stdout
from pathlib import Path

from remit.declarations import transport as authorization_transport
from remit.interactions import native, prepare, provider, single_pass
from remit.interactions.prompts import DISCOVERY
from remit.interactions.schema import Discovery
from remit.reconstruction.curation import start_curation
from remit.reconstruction.file_basis import read_native_blobs
from remit.reconstruction.files import load_document, publish_document
from remit.settings import (
    CALL_TIMEOUT_SECONDS,
    INTERACTION_MAX_OUTPUT_TOKENS,
    MODEL,
    REASONING_EFFORT,
)
from remit.storage.immutable_json_store import (
    load_immutable_bytes,
    publish_immutable_bytes,
)

CASE = "PACKAGE"
RULES = Path(__file__).parents[1] / "interactions" / "rules"


def reconstruction_payload(root, case, bundle):
    # Models see short aliases; retained observations retain full content identities.
    sources = provider.source_payload(root / "inputs" / case)
    spans = {s["id"]: s for s in bundle["source_spans"]}
    sources["observations"] = [
        {
            "alias": o["alias"],
            "kind": o["kind"],
            "structure": o["structure"],
            "sources": [spans[s] for s in o["source_refs"]],
        }
        for o in bundle["observations"]
    ]
    sources["processing"] = bundle["processing"]
    sources["independent_discovery_hints"] = bundle["native_semantic_hints"]
    return sources


def workspace_sources(root, sources):
    """Translate one verified manifest to the existing native source/view layout."""
    case = {
        "case_id": CASE,
        "package_ref": sources.package_ref,
        "source_manifest_ref": sources.source_set_id,
        "source_scope": "explicit-retained-source-files",
        "sources": [],
        "views": [],
        "unexamined_files": sources.to_dict()["unretained_paths"],
    }
    for number, (path, raw) in enumerate(sources.retained, 1):
        alias = f"S{number}"
        publish_immutable_bytes(
            root / "inputs" / CASE / "sources",
            path,
            payload=raw,
            maximum=2_000_000,
            private=True,
        )
        case["sources"].append(
            {
                "alias": alias,
                "path": path,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "lines": len(raw.splitlines()),
            }
        )
        for ordinal, view in enumerate(prepare.views_for(path, raw), 1):
            body, suffix = view.pop("data"), view.pop("suffix")
            view.update(source_alias=alias, path=None)
            if not view["skip_reason"] and suffix not in set(prepare.SUFFIXES.values()):
                view["skip_reason"] = "unsupported-or-missing-file-extension"
            if not view["skip_reason"] and suffix in set(prepare.SUFFIXES.values()):
                view.update(
                    path=f"view-{number}-{ordinal}{suffix}",
                    sha256=hashlib.sha256(body).hexdigest(),
                    line_count=len(body.splitlines()),
                )
                publish_immutable_bytes(
                    root / "inputs" / CASE / "code",
                    view["path"],
                    payload=body,
                    maximum=2_000_000,
                    private=True,
                )
            case["views"].append(view)
    publish_document(root / "inputs" / CASE / "sources.json", case)
    return case


def copy_native_tree(source, destination):
    """Copy retained native records, not a database, package executable or symlink."""
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if "database" in relative.parts or path.suffix == ".bqrs":
            continue
        if path.is_file():
            raw = load_immutable_bytes(source, relative, maximum=32_000_000)
            publish_immutable_bytes(
                destination, relative, payload=raw, maximum=32_000_000, private=True
            )


def scan_sources(attempt, sources, tooling):
    root = attempt / "work"
    workspace_sources(root, sources)
    with redirect_stdout(io.StringIO()):
        status = native.scan(root, CASE, RULES, tooling)
    return {
        "native_status": status,
        "analysis_status": status["scope"]["analysis_status"],
    }


def discover_sources(attempt, sources):
    root = attempt / "work"
    workspace_sources(root, sources)
    proposal, producer = provider.call(
        root,
        "discovery",
        DISCOVERY,
        provider.source_payload(root / "inputs" / CASE),
        Discovery,
        model=MODEL,
        reasoning_effort=REASONING_EFFORT,
    )
    publish_document(attempt / "proposal.json", proposal)
    return {"clues": len(proposal["clues"]), "producer": producer}


def reconstruct_interaction(
    attempt, sources, static_attempt, discovery_attempt, synthetic
):
    root = attempt / "work"
    workspace_sources(root, sources)
    copy_native_tree(static_attempt / "work" / "native", root / "native")
    copy_native_tree(discovery_attempt / "work" / "api", root / "api")
    bundle = native.normalize(root, CASE, "discovery")
    payload = reconstruction_payload(root, CASE, bundle)
    proposal, producer = provider.call(
        root,
        "reconstruction",
        single_pass.PROMPT,
        payload,
        single_pass.Reconstruction,
        model=MODEL,
        reasoning_effort=REASONING_EFFORT,
        max_output_tokens=INTERACTION_MAX_OUTPUT_TOKENS,
        timeout=CALL_TIMEOUT_SECONDS,
    )
    if load_document(
        root / "api/reconstruction/request.json"
    ) != single_pass.request_for(payload):
        from remit.reconstruction.records import CurationError

        raise CurationError("run.interaction_request_binding")
    context, journal = start_curation(
        kind="interaction",
        sources=sources,
        native_input=bundle,
        proposal=proposal,
        producer=producer,
        synthetic=synthetic,
        native_blobs=read_native_blobs("interaction", bundle, root),
    )
    publish_document(attempt / "context.json", context.to_dict())
    publish_document(attempt / "journal.json", journal.to_dict())
    return {
        "candidate_count": len(proposal["candidates"]),
        "action_count": len(proposal["action_dispositions"]),
    }


def reconstruct_authorization(attempt, sources, synthetic):
    payload = {
        "case_id": CASE,
        "package_ref": {"content_tree_id": sources.package_ref},
        "scope": "Only the retained source files; not a completeness claim.",
        "unexamined_files": sources.to_dict()["unretained_paths"],
        "sources": [
            {
                "alias": f"S{i}",
                "path": path,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "text": raw.decode(),
            }
            for i, (path, raw) in enumerate(sources.retained, 1)
        ],
    }
    proposal, producer = authorization_transport.call(attempt / "work", payload)
    context, journal = start_curation(
        kind="authorization",
        sources=sources,
        native_input=payload,
        proposal=proposal,
        producer=producer,
        synthetic=synthetic,
    )
    publish_document(attempt / "context.json", context.to_dict())
    publish_document(attempt / "journal.json", journal.to_dict())
    return {"candidate_count": len(proposal["declarations"])}


def replay_endpoint(attempt, sources, kind):
    """Recover publication only when completed API evidence and context both verify."""
    from remit.reconstruction.curation import curation_view
    from remit.reconstruction.file_basis import read_curation_file_basis
    from remit.reconstruction.records import CurationError

    context = read_curation_file_basis(
        context=attempt / "context.json",
        source_root=attempt.parents[2] / "source",
        native_root=attempt / "work",
    )
    doc = context.to_dict()
    if context.sources.to_dict() != sources.to_dict() or doc["kind"] != kind:
        raise CurationError("run.recovery_source_binding")
    root = attempt / "work"
    if kind == "interaction":
        request, response, proposal = provider.load_call(root, "reconstruction")
        payload = reconstruction_payload(root, CASE, doc["native_input"])
        if request != single_pass.request_for(payload):
            raise CurationError("run.recovery_request_binding")
        receipt = load_document(root / "api/reconstruction/receipt.json")
        producer = {
            "kind": "openai",
            "model": response["model"],
            "request_sha256": receipt["request_sha256"],
            "response_sha256": receipt["response_file_sha256"],
            "native_path": "api/reconstruction/response.json",
        }
    else:
        proposal, producer = authorization_transport.replay(root, doc["native_input"])
    if proposal != doc["proposal"] or producer != doc["producer"]:
        raise CurationError("run.recovery_response_binding")
    view = curation_view(context, load_document(attempt / "journal.json")).to_dict()
    if view["decisions"]:
        raise CurationError("run.recovery_initial_journal")
    return {
        "candidate_count": len(view["revisions"]),
        "recovered_retained_products": True,
        "original_elapsed_time_unknown": True,
    }
