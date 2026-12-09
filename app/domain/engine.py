from collections import Counter
from dataclasses import dataclass
from itertools import combinations

from .segments import Segment, integer, labels, policy_fields, words


@dataclass(frozen=True)
class Pick:
    segment: Segment
    score: int
    matched: frozenset[str]


@dataclass(frozen=True)
class Prepared:
    """A published snapshot parsed once so many queries can share it."""
    segments: tuple[tuple[Segment, bool], ...]
    viewings: tuple[tuple[str, str, int], ...]
    rejected: int


def prepare(records, policy):
    policy_fields(policy)
    segments = []
    viewings = []
    rejected = 0
    for record in records:
        if record.get("kind") == "viewing":
            if (record.get("actor") is not None
                    and type(record.get("percent")) is int and record["percent"] >= 90
                    and isinstance(record.get("segment"), str)
                    and type(record.get("segment_revision")) is int):
                viewings.append((record["actor"], record["segment"], record["segment_revision"]))
            continue
        if record.get("kind") != "segment":
            continue
        approved = record.get("state") == "approved"
        try:
            segment = Segment.parse(record, policy)
        except ValueError:
            # The live path only quarantines malformed rows that are otherwise eligible.
            if approved:
                rejected += 1
            continue
        segments.append((segment, approved))
    return Prepared(tuple(segments), tuple(viewings), rejected)


def slate_score(choices, budget, policy):
    runtime = sum(pick.segment.duration for pick in choices)
    if runtime > budget:
        return None
    frequency = Counter(pick.segment.topic for pick in choices)
    if max(frequency.values(), default=0) > policy["topic_max"]:
        return None
    if any(left.segment.overlaps(right.segment) for left, right in combinations(choices, 2)):
        return None
    score = sum(pick.score for pick in choices) + policy["topic_bonus"] * len(frequency)
    diversity = len(frequency)
    return (-score, -diversity, runtime, tuple(sorted(pick.segment.key for pick in choices)))


def best_slate(picks, budget, limit, policy):
    # The first-stage recall cap bounds combinations even for an hours-long recording.
    best = ()
    score = slate_score(best, budget, policy)
    for count in range(1, min(limit, len(picks)) + 1):
        for options in combinations(picks, count):
            candidate = slate_score(options, budget, policy)
            if candidate is not None and candidate < score:
                best, score = options, candidate
    return list(best)


def query_fields(query, policy):
    search_terms = words(query.get("text", ""))
    day = integer(query.get("day", policy["as_of"]), "study day")
    budget = integer(query.get("budget_seconds", 360), "budget seconds", 30, 1800)
    limit = integer(query.get("limit", 5), "clip limit", 1, 5)
    done = frozenset(labels(query.get("completed_modules", []), "completed module"))
    if done - set(policy["modules"]):
        raise ValueError("unknown completed module")
    return search_terms, day, budget, limit, done


def evaluate(query, records, policy, context, prepared=None):
    policy_fields(policy)
    prepared = prepare(records, policy) if prepared is None else prepared
    search_terms, day, budget, limit, done = query_fields(query, policy)
    if not search_terms:
        return {"items": [], "status": "need_question", "used_seconds": 0}
    viewed = {(segment, revision) for actor, segment, revision in prepared.viewings
              if actor == context["actor"]}
    candidates = []
    for segment, approved in prepared.segments:
        if not approved:
            continue
        if segment.day > day or segment.requirements - done or segment.duration > budget:
            continue
        if (segment.key, segment.revision) in viewed:
            continue
        matched = segment.lexicon & search_terms
        if not matched:
            continue
        fresh = max(0, policy["fresh_days"] - (day - segment.day))
        score = 9 * len(matched) + segment.quality + fresh // 3
        candidates.append(Pick(segment, score, matched))
    candidates.sort(key=lambda pick: (-pick.score, pick.segment.duration, pick.segment.key))
    capped = candidates[:policy["candidate_cap"]]
    picks = best_slate(capped, budget, limit, policy)
    items = [pick.segment.display(pick.score, pick.matched) for pick in picks]
    return {"items": items, "status": "scheduled" if items else "no_eligible_segments", "budget_seconds": budget,
            "used_seconds": sum(item["duration_seconds"] for item in items), "quarantined": prepared.rejected,
            "candidate_pool": len(capped), "coverage": sorted({item["topic"] for item in items})}
