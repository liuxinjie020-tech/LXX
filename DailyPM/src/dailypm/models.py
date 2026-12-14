from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class ExtractedQuestion:
    question_text: str
    company: str | None = None
    role: str | None = None
    source_url: str | None = None
    source_type: str = "text"
    source_excerpt: str | None = None
    confidence: float = 0.0
    tags: list[str] = field(default_factory=list)

    def validate(self) -> None:
        self.question_text = " ".join(self.question_text.split()).strip()
        if not self.question_text:
            raise ValueError("question_text is required")
        if len(self.question_text) > 10000:
            raise ValueError("question_text is too long")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")


@dataclass
class Grade:
    dimensions: dict[str, float]
    total: float
    feedback: str
    improvements: list[str] = field(default_factory=list)


@dataclass
class Question:
    question_id: str
    question_text: str
    company: str | None
    role: str | None
    status: str
    created_at: datetime
    answer_count: int = 0
    last_answered_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
