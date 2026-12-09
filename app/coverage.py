"""Coverage retrospective for one published generation.

A report reads the same immutable release snapshot, policy revision and
checksum that the live query path uses. Every row can therefore be reconciled
with the slate returned for that exact generation: the covered topics are the
union of the scheduled clips' topics, and the missing topics are published
topics the slate did not cover.

Two missing calibers are reported side by side:

* ``missing_unscheduled`` — topics that exist in the published catalog but no
  slate for this request scheduled them (the clip was not ranked/budgeted in).
* ``missing_no_candidates`` — topics with no schedulable clip at all, even
  before per-request filters. This is the stricter "not even a clip exists"
  caliber.

Late-arriving recordings stay in the draft and never rewrite a report that was
already issued for a generation; once a new generation is published the next
batch recognizes any newly published topics.
"""

from sys import intern

from app import releases
from app.domain.engine import prepare
from app.errors import BusinessError
from app.jsoncodec import object_value, text
from app.policies import get
from app.search import execute


def _published_topics(rows):
    topics = set()
    for _, _, record in rows:
        if record.get("kind") != "segment":
            continue
        topic = record.get("topic")
        if isinstance(topic, str) and topic:
            topics.add(intern(topic))
    return sorted(topics)


def _schedulable(prepared, policy):
    """Topics that have at least one clip any request could ever schedule.

    A clip is schedulable when it is approved, its prerequisites are all in
    the policy's module catalog, its release day does not exceed the catalog
    horizon and its duration fits the largest accepted budget. Per-request
    gates (search terms, watched progress, the chosen budget, the recall cap)
    are intentionally not applied — this answers whether a clip of the topic
    exists at all.
    """
    # A clip released beyond the catalog's own horizon cannot be scheduled at
    # the catalog's as-of day, so it is not counted as an existing difficulty.
    horizon = policy["as_of"]
    modules = set(policy["modules"])
    result = {}
    for segment, is_approved in prepared.segments:
        if not is_approved or result.get(segment.topic, False):
            continue
        if segment.day <= horizon and not (segment.requirements - modules) \
                and segment.duration <= 1800:
            result[segment.topic] = True
    return result


def _requests(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 2000:
        raise BusinessError("Supply between 1 and 2000 coverage requests")
    queries = []
    for index, item in enumerate(raw):
        item = object_value(item, f"coverage request {index}")
        if set(item) - {"query", "actor"}:
            raise BusinessError("Coverage request has unknown fields")
        query = object_value(item.get("query"), f"coverage request {index} query")
        queries.append((query, item.get("actor")))
    return queries


def report(db, actor, payload):
    payload = object_value(payload)
    if set(payload) - {"requests"}:
        raise BusinessError("Coverage body has unknown fields")
    current = releases.active(db)
    if current is None:
        raise BusinessError("Publish a catalog before reporting coverage")
    rows = releases.checked_snapshot(db, current)
    policy = get(db, current["revision"])
    prepared = prepare([body for _, _, body in rows], policy)
    topics = _published_topics(rows)
    can_schedule = _schedulable(prepared, policy)

    entries = []
    covered_counts = {topic: 0 for topic in topics}
    unscheduled_counts = {topic: 0 for topic in topics}
    uncandidate_counts = {topic: 0 for topic in topics}
    covered_total = 0
    for index, (query, actor_name) in enumerate(_requests(payload.get("requests"))):
        who = text(actor_name if actor_name is not None else actor.name,
                   f"coverage request {index} actor", 80)
        context = {"actor": who, "role": actor.role,
                   "revision": current["revision"], "generation": current["generation"]}
        if "minute" in query:
            context["minute"] = query["minute"]
        try:
            result = execute(query, [], policy, context, prepared=prepared)
        except BusinessError as error:
            raise BusinessError(f"Coverage request {index}: {error}") from error
        covered = result.get("coverage", [])
        slate = [{"id": item["id"], "topic": item["topic"], "start_second": item["start_second"],
                  "end_second": item["end_second"]} for item in result.get("items", [])]
        covered_set = set(covered)
        missing = [topic for topic in topics if topic not in covered_set]
        unscheduled = [topic for topic in missing if can_schedule.get(topic, False)]
        no_candidates = [topic for topic in missing if not can_schedule.get(topic, False)]
        for topic in topics:
            if topic in covered_set:
                covered_counts[topic] += 1
            else:
                unscheduled_counts[topic] += topic in unscheduled
                uncandidate_counts[topic] += topic in no_candidates
        covered_total += len(covered_set)
        entries.append({
            "index": index, "actor": who, "query": query,
            "generation": current["generation"], "revision": current["revision"],
            "snapshot": current["checksum"],
            "status": result["status"], "used_seconds": result["used_seconds"],
            "slate": slate, "covered": covered, "missing": missing,
            "missing_unscheduled": unscheduled, "missing_no_candidates": no_candidates,
        })

    queries = len(entries)
    ratio = round(covered_total / (len(topics) * queries), 6) if topics and queries else None
    return {
        "generation": current["generation"], "revision": current["revision"],
        "snapshot": current["checksum"],
        "topics": topics, "requests": entries,
        "summary": {
            "queries": queries, "topics": len(topics),
            "covered_total": covered_total, "coverage_ratio": ratio,
            "topics_report": [
                {"topic": topic, "schedulable": can_schedule.get(topic, False),
                 "queries_covered": covered_counts[topic],
                 "queries_missing": queries - covered_counts[topic],
                 "queries_missing_unscheduled": unscheduled_counts[topic],
                 "queries_missing_no_candidates": uncandidate_counts[topic]}
                for topic in topics
            ],
        },
    }
