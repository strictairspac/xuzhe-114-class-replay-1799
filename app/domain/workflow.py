from hashlib import sha256

from .segments import Segment, integer, words


def segment_row(payload, records):
    key = payload.get("segment_id")
    value = next((row for row in records if row["id"] == key and row.get("kind") == "segment"), None)
    if value is None or integer(payload.get("segment_revision"), "clip revision", 1) != value["revision"]:
        raise ValueError("clip revision changed or clip unavailable")
    return value


def note(raw):
    if not words(raw) or len(raw.strip()) < 8:
        raise ValueError("include an editorial timestamp or handout citation")
    return raw.strip()


def edit(command, payload, records, policy, context, current):
    if context["role"] != "publisher":
        raise ValueError("only a course publisher may change live segments")
    history = list(current.get("history", []))
    if command == "flag_correction":
        if current["state"] != "approved":
            raise ValueError("clip has already been held for correction")
        new = {**current, "state": "needs_recut", "correction_note": note(payload.get("citation"))}
    else:
        if current["state"] != "needs_recut":
            raise ValueError("only a flagged clip can be recut")
        if payload.get("video") == current["video"]:
            raise ValueError("use the corrected video asset, not the stale source identifier")
        day = integer(payload.get("day"), "recut day", current["day"])
        new = {**current, "video": payload.get("video"), "start": payload.get("start"), "end": payload.get("end"),
               "keywords": payload.get("keywords"), "day": day, "state": "approved",
               "correction_note": note(payload.get("citation"))}
    new["revision"] += 1
    Segment.parse(new, policy)
    history.append({"next_revision": new["revision"], "generation": context["generation"],
                    "state": new["state"], "actor": context["actor"], "citation": new["correction_note"]})
    new["history"] = history
    return {"changes": [new], "response": {"segment_id": new["id"], "revision": new["revision"],
                                           "state": new["state"], "citation": new["correction_note"]}}


def viewing(payload, records, context, current):
    if current["state"] != "approved":
        raise ValueError("corrected clip is no longer playable")
    percent = integer(payload.get("percent"), "percent watched", 1, 100)
    identity = f"{context['actor']}\0{current['id']}\0{current['revision']}"
    key = "VW-" + sha256(identity.encode()).hexdigest()[:26]
    previous = next((row for row in records if row["id"] == key and row.get("kind") == "viewing"), None)
    if previous and previous["percent"] >= percent:
        return {"response": {"percent": previous["percent"], "updated": False}}
    row = {"id": key, "kind": "viewing", "actor": context["actor"], "segment": current["id"],
           "segment_revision": current["revision"], "percent": percent, "seen_generation": context["generation"]}
    return {"changes": [row], "response": {"percent": percent, "updated": True, "segment": current["id"]}}


def apply(command, payload, records, policy, context):
    current = segment_row(payload, records)
    if command == "record_viewing":
        return viewing(payload, records, context, current)
    if command in {"flag_correction", "publish_recut"}:
        return edit(command, payload, records, policy, context, current)
    raise ValueError("unknown clip maintenance operation")
