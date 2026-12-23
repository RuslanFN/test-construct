import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from models.question import Question
from models.test import TestStatus


class TestCreate(BaseModel):
    """Что присылает конструктор при сохранении/публикации теста."""
    title: str
    description: str | None = None
    status: TestStatus = TestStatus.DRAFT
    questions: list[Question] = Field(default_factory=list)
    # Шаблон сертификата (None — без сертификата). Сервер проверит, что шаблон
    # существует и доступен автору теста.
    certificate_template_id: uuid.UUID | None = None
    # Обложка теста (изображение из /api/media). Сервер проверит, что файл
    # загружен этим пользователем. None — обложки нет.
    cover_media_id: uuid.UUID | None = None
    # для защиты от затирания: версия, которую видел клиент при загрузке
    expected_updated_at: datetime | None = None

    @field_validator('description')
    @classmethod
    def validate_description(cls, v: str | None) -> str | None:
        # Многострочное описание с простой разметкой (**жирный**, *курсив*).
        # Храним текст как есть (форматирование разбирает клиент), но длину
        # ограничиваем — чтобы описание не раздувало документ и страницу.
        if v is None:
            return None
        if len(v) > 2000:
            raise ValueError('Описание слишком длинное (максимум 2000 символов)')
        return v


class TestSummary(BaseModel):
    """Краткая карточка теста для списка в профиле."""
    id: str
    title: str
    status: TestStatus
    public_token: str | None = None  # ссылка, только если опубликован
    questions_count: int


class TestDetail(BaseModel):
    """Тест для конструктора (владелец)."""
    id: str
    title: str
    description: str | None = None
    status: TestStatus
    public_token: str
    questions: list[Question]
    # id шаблона сертификата (None — сертификат не выдается)
    certificate_template_id: str | None = None
    # id обложки (None — обложки нет); нужен конструктору для превью
    cover_media_id: str | None = None
    updated_at: datetime


class TestPublic(BaseModel):
    """Тест для прохождения по ссылке: без правильных ответов."""
    id: str
    title: str
    description: str | None = None
    # Готовая ссылка на обложку (/api/media/{id}); None — обложки нет.
    cover_media_url: str | None = None
    # true, если в тесте есть поля персональных данных: участник обязан дать
    # согласие на их обработку (одна галочка на всю форму).
    pd_consent_required: bool = False
    questions: list['QuestionPublic']


class AnswerPublic(BaseModel):
    id: str
    text: str


class QuestionPublic(BaseModel):
    id: str
    type: str
    text: str
    required: bool = False
    # вес вопроса для показа результата: 0 — вопрос без оценки
    points: int = 1
    # серверный признак поля ПДн (не доверяем клиенту): такие поля показываются
    # отдельной карточкой «Данные участника» и требуют согласия
    is_data_field: bool = False
    answers: list[AnswerPublic] = Field(default_factory=list)
    # готовые варианты для select/municipality: id не нужны, только текст
    options: list[str] = Field(default_factory=list)
    pairs_left: list[str] = Field(default_factory=list)
    pairs_right: list[str] = Field(default_factory=list)
    image_urls: list[str] = Field(default_factory=list)  # готовые ссылки /api/media/{id}


TestPublic.model_rebuild()


