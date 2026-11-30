import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator

from .question_type import QuestionType


class Answer(BaseModel):
    """Вариант ответа. Хранится внутри документа вопроса в MongoDB."""
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    text: str
    is_correct: bool = False


class MatchPair(BaseModel):
    """Пара для вопроса на сопоставление."""
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    left: str
    right: str


class Question(BaseModel):
    """
    Вопрос. Встраивается в документ теста (коллекция `tests`).

    Поле `type` определяет, какое из полей-ответов используется:
      - ONE / SOME / TEXT -> `answers`
      - SELECT            -> `answers` (только тексты вариантов, без правильного)
      - MATCH             -> `pairs`
      - FIO / CERTIFICATE / DATE / EMAIL / MUNICIPALITY / CHECKBOX / PHONE /
        TEXTAREA / CONSENT -> без вариантов
    Поле `text` может быть пустым для типа MATCH (там основной контент в `pairs`).
    """
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    type: QuestionType
    text: str = ""
    required: bool = False
    # Вес вопроса в баллах: 0 — вопрос без оценки (только сбор данных), 1..5 — зачётный.
    # Старые документы без этого поля читаются как 1 балл (default).
    points: int = Field(default=1)
    # Вопрос с весом 0 может быть помечен как сбор персональных данных. Зачётные
    # вопросы всегда false: сервер сбрасывает флаг в `_normalize_questions`.
    is_personal_data: bool = False

    @field_validator('points')
    @classmethod
    def validate_points(cls, v: int) -> int:
        # Диапазон проверяем вручную, чтобы сообщение было на русском.
        if v < 0 or v > 5:
            raise ValueError('Баллы должны быть целым числом от 0 до 5')
        return v

    answers: list[Answer] = Field(default_factory=list)
    pairs: list[MatchPair] = Field(default_factory=list)
    # изображения к вопросу (коллекция `media`), в порядке показа
    image_ids: list[uuid.UUID] = Field(default_factory=list)

    order: int = 0

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

