"""What LEKAS remembers about its owner, and where each memory came from.

Every memory carries its provenance: the run that wrote it, when, and whether the owner said it or the agent
concluded it (with a confidence). One memory lives under one topic; the rules here decide what a new memory does to
the one already under its topic.
"""

import re
import unicodedata
from datetime import UTC, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Origin = Literal["owner_said", "inferred"]
SaveStatus = Literal["saved", "replaced", "kept"]

MAX_TOPIC_CHARS = 80
MAX_TEXT_CHARS = 1000
MIN_TOKEN_CHARS = 2


class MemoryDraft(BaseModel):
    """A memory that is about to be stored: what is remembered and where it came from."""

    model_config = ConfigDict(frozen=True)
    topic: str = Field(min_length=1, max_length=MAX_TOPIC_CHARS)
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    origin: Origin
    confidence: float | None
    run_id: str = Field(min_length=1)
    created_at: float

    @model_validator(mode="after")
    def _confidence_matches_origin(self) -> Self:
        if self.origin == "owner_said" and self.confidence is not None:
            message = f"memory '{self.topic}': an owner_said memory has no confidence, got {self.confidence}"
            raise ValueError(message)
        if self.origin == "inferred" and (self.confidence is None or not 0 < self.confidence <= 1):
            message = f"memory '{self.topic}': an inferred memory needs a confidence in (0, 1], got {self.confidence}"
            raise ValueError(message)
        return self


class Memory(MemoryDraft):
    """A stored memory."""

    memory_id: str


class SaveOutcome(BaseModel):
    """What saving did, and the memory that is stored under the topic afterwards."""

    model_config = ConfigDict(frozen=True)
    status: SaveStatus
    memory: Memory


def stored_memory(draft: MemoryDraft, memory_id: str) -> Memory:
    """The draft as a stored memory with its id."""
    return Memory(
        memory_id=memory_id,
        topic=draft.topic,
        text=draft.text,
        origin=draft.origin,
        confidence=draft.confidence,
        run_id=draft.run_id,
        created_at=draft.created_at,
    )


def fold(text: str) -> str:
    """Text for matching: lower case with Turkish and other diacritics removed (İ, I, ı all become i)."""
    decomposed = unicodedata.normalize("NFKD", text)
    bare = "".join(char for char in decomposed if not unicodedata.combining(char))
    return bare.replace("ı", "i").casefold()


def topic_key(topic: str) -> str:
    """The identity of a topic: its folded words, so "Şehir" and " sehir " are the same topic."""
    words: list[str] = re.findall(r"\w+", fold(topic))
    return " ".join(words)


def search_text(topic: str, text: str) -> str:
    """What the full-text index holds for one memory."""
    return fold(f"{topic} {text}")


def match_query(query: str) -> str | None:
    """An FTS5 query for a free-text question: any word, as a prefix (so Turkish suffixes still match).

    One-letter words are dropped; None when no word is left.
    """
    found: list[str] = re.findall(r"\w+", fold(query))
    words = [word for word in found if len(word) >= MIN_TOKEN_CHARS]
    return " OR ".join(f'"{word}"*' for word in words) if words else None


def decide_save(existing: Memory | None, draft: MemoryDraft) -> SaveStatus:
    """What a new memory does to the one under its topic: nothing there saves; an inferred one never replaces
    what the owner said; anything else replaces."""
    if existing is None:
        return "saved"
    if existing.origin == "owner_said" and draft.origin == "inferred":
        return "kept"
    return "replaced"


class SaveInput(BaseModel):
    """What memory_save takes: one fact about the owner under a short topic."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    topic: str = Field(
        max_length=MAX_TOPIC_CHARS, description="Short label, e.g. 'şehir' or 'kahve'; one memory per topic"
    )
    text: str = Field(max_length=MAX_TEXT_CHARS, description="The fact, one or two sentences, in the owner's language")
    origin: Origin = Field(
        description="owner_said only when the owner wrote it or asked you to remember it; else inferred"
    )
    confidence: float | None = Field(default=None, description="0 to 1, required for inferred, left out for owner_said")


class SearchInput(BaseModel):
    """What memory_search takes: free text in Turkish or English."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str = Field(description="Words to look for; any of them matches, diacritics and word endings are ignored")
    limit: int = Field(default=5, ge=1, le=20, description="Most memories to return")


class ForgetInput(BaseModel):
    """What memory_forget takes: the id memory_search printed in brackets."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    memory_id: str


def draft_of(args: SaveInput, run_id: str, created_at: float) -> MemoryDraft:
    """The memory a save call asks for, stamped with the run that makes it and the time."""
    return MemoryDraft(
        topic=args.topic,
        text=args.text,
        origin=args.origin,
        confidence=args.confidence,
        run_id=run_id,
        created_at=created_at,
    )


def memory_line(memory: Memory) -> str:
    """One memory as a line for the model: its id, topic, text and provenance."""
    source = "owner_said" if memory.confidence is None else f"inferred {memory.confidence:.2f}"
    day = datetime.fromtimestamp(memory.created_at, UTC).strftime("%Y-%m-%d")
    return f"[{memory.memory_id}] {memory.topic}: {memory.text} ({source}, run {memory.run_id[:8]}, {day})"


def save_answer(outcome: SaveOutcome) -> str:
    """What memory_save tells the model: what happened, and the memory that stands under the topic."""
    said = {
        "saved": "Saved.",
        "replaced": "Saved; it replaced the earlier memory under this topic.",
        "kept": "Not saved: the owner said something else under this topic, and a guess never replaces it. Kept:",
    }
    return f"{said[outcome.status]}\n{memory_line(outcome.memory)}"


def search_answer(found: list[Memory]) -> str:
    """The memories a search found, best first, or a plain no."""
    return "\n".join(memory_line(memory) for memory in found) if found else "No memory matches."
