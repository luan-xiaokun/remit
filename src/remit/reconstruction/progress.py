"""Pure review progress for named-package runs."""


def covered_pair_refs(journal):
    """Pairs already put to the model by an imported proposal run."""
    return {
        ref for item in journal["proposal_runs"] for ref in item["run"]["pair_refs"]
    }


def needed_pair_refs(worklist, covered):
    """Pairs that still need a targeting proposal.

    Proposals are positive-only: a pair the model was asked about (``covered``)
    but did not report is not re-proposed. It awaits human review or declaration
    closure, and model omission is never a judgment.
    """
    return {
        p["pair_id"]
        for p in worklist
        if p["status"] == "unexamined" and p["pair_id"] not in covered
    }


def review_progress(specification, covered):
    """Classify already-verified review work; no filesystem or model calls."""
    work = specification["review_work"]
    if any(refs for item in work["endpoints"].values() for refs in item.values()):
        return "awaiting-endpoint-review"
    if work["complete"]:
        return "complete"
    if needed_pair_refs(work["pairs"], covered):
        return "awaiting-relationship-proposals"
    return "awaiting-relationship-review"
