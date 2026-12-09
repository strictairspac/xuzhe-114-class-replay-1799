from dataclasses import dataclass
import re
from unicodedata import normalize


TOKENS = re.compile(r"[^\W_]+", re.UNICODE)
HANDLE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{1,30}$")


def words(value):
    if not isinstance(value, str) or len(value) > 250:
        raise ValueError("enter a short topic or question")
    return frozenset(TOKENS.findall(normalize("NFKC", value).casefold()))


def integer(value, name, least=0, most=100_000):
    if type(value) is not int or not least <= value <= most:
        raise ValueError(f"invalid {name}")
    return value


def labels(raw, field, limit=25):
    if not isinstance(raw, list) or len(raw) > limit or any(not isinstance(value, str) or not words(value) for value in raw):
        raise ValueError(f"invalid {field} list")
    return tuple(raw)


def policy_fields(policy):
    integer(policy.get("topic_max"), "max clips per topic", 1, 3)
    integer(policy.get("topic_bonus"), "topic bonus", 0, 30)
    integer(policy.get("fresh_days"), "freshness span", 0, 90)
    integer(policy.get("candidate_cap"), "candidate cap", 4, 16)
    integer(policy.get("as_of"), "catalog day")
    labels(policy.get("modules"), "module catalog")


@dataclass(frozen=True)
class Segment:
    key: str
    title: str
    video: str
    start: int
    end: int
    topic: str
    requirements: frozenset[str]
    lexicon: frozenset[str]
    revision: int
    day: int
    quality: int
    update: str | None

    @classmethod
    def parse(cls, row, policy):
        title, video, topic = (row.get(field) for field in ("title", "video", "topic"))
        if not words(title) or any(not isinstance(field, str) or not HANDLE.fullmatch(field) for field in (video, topic)):
            raise ValueError("invalid title, video or topic")
        start = integer(row.get("start"), "start second", 0, 7200)
        end = integer(row.get("end"), "end second", start + 10, min(7200, start + 900))
        requirements = frozenset(labels(row.get("requires"), "prerequisite"))
        if requirements - set(policy["modules"]):
            raise ValueError("unrecognized prerequisite module")
        terms = words(title).union(*(words(term) for term in labels(row.get("keywords"), "keyword")))
        revision = integer(row.get("revision"), "revision", 1)
        day = integer(row.get("day"), "release day")
        quality = integer(row.get("quality"), "tutor quality", 1, 10)
        note = row.get("correction_note")
        if note is not None and not words(note):
            raise ValueError("invalid correction note")
        return cls(row["id"], title, video, start, end, topic, requirements, terms, revision, day, quality, note)

    @property
    def duration(self):
        return self.end - self.start

    def overlaps(self, other):
        return self.video == other.video and self.start < other.end and other.start < self.end

    def display(self, score, matched):
        return {"id": self.key, "title": self.title, "topic": self.topic, "start_second": self.start,
                "end_second": self.end, "duration_seconds": self.duration, "video": self.video,
                "revision": self.revision, "matched_terms": sorted(matched), "rank_score": score,
                "corrections": self.update, "prerequisites": sorted(self.requirements)}
