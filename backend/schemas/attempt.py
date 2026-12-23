import re
import uuid
from datetime import datetime

from pydantic import BaseModel, BeforeValidator, Field, field_validator
from typing import Annotated

# Ответ капчи приходит и числом (поле type="number"), и строкой — приводим к строке
# ДО валидации типа, иначе Pydantic отвергает int для поля str (422).
_CaptchaAnswer = Annotated[str | None, BeforeValidator(lambda v: None if v is None else str(v))]


class ParticipantIn(BaseModel):
    """Данные участника (legacy, необязательны).

    Новый интерфейс не собирает ФИО/сертификат отдельным блоком — методист
    добавляет их вопросами-полями (`points=0`). Схема оставлена, чтобы старые
    клиенты и сохранённые попытки продолжали читаться.
    """
    last_name: str
    first_name: str
    middle_name: str | None = None
    certificate_number: str

    @field_validator('last_name', 'first_name')
    @classmethod
    def not_empty(cls, v: str) -> str:
        v = (v or '').strip()
        if not v:
            raise ValueError('Поле обязательно для заполнения')
        if len(v) > 30:
            raise ValueError('Значение слишком длинное (максимум 30 символов)')
        return v

    @field_validator('middle_name')
    @classmethod
    def strip_middle(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if len(v) > 30:
            raise ValueError('Значение слишком длинное (максимум 30 символов)')
        return v or None

    @field_validator('certificate_number')
    @classmethod
    def validate_certificate(cls, v: str) -> str:
        v = (v or '').strip()
        if not re.fullmatch(r'\d{10}', v):
            raise ValueError('Номер сертификата должен состоять из 10 цифр')
        return v


class ParticipantOut(BaseModel):
    last_name: str
    first_name: str
    middle_name: str | None = None
    certificate_number: str


class GivenAnswer(BaseModel):
    """Ответ пользователя на один вопрос при прохождении."""
    question_id: str
    # для one/some/text: id выбранных вариантов; для text — текст ответа в selected
    selected: list[str] = Field(default_factory=list)
    # для match: пары (left_index -> right_index)
    matches: list[tuple[int, int]] = Field(default_factory=list)


class AttemptSubmit(BaseModel):
    # Необязателен: данные участника теперь собираются вопросами теста.
    participant: ParticipantIn | None = None
    answers: list[GivenAnswer] = Field(default_factory=list)
    # Согласие на обработку ПДн. Если в тесте есть поля ПДн, сервер требует
    # явное `true`; галочка в интерфейсе одна на всю форму.
    pd_consent: bool = False
    # проверка «я не робот» — на каждую отправку (проверяется в роутере)
    captcha_token: str | None = None
    # ответ вводится цифрами: поле type="number" присылает число — принимаем оба типа
    captcha_answer: _CaptchaAnswer = None
    # скрытое поле-ловушка (honeypot) для отсева ботов
    captcha_honeypot: str | None = None


class QuestionResultOut(BaseModel):
    question_id: str
    is_correct: bool
    # вес вопроса: 0 — вопрос без оценки (в зачёт не идёт)
    points: int = 0
    given_answer: list[str]
    correct_answer: list[str]


class AttemptResult(BaseModel):
    id: str
    test_id: str
    test_title: str
    score: int
    total: int
    percent: float
    results: list[QuestionResultOut]
    created_at: datetime
    # PNG сертификата в виде data URL. Отдаётся ровно один раз — в ответе на
    # submit; на сервере файл не сохраняется. None — сертификат не настроен
    # или рендер не удался (попытка при этом сохранена).
    certificate: str | None = None


class AttemptSummary(BaseModel):
    """Краткая попытка для списка результатов у владельца теста."""
    id: str
    test_id: str
    user_id: str | None = None
    guest_name: str | None = None
    participant: ParticipantOut | None = None
    # Подпись для таблицы результатов, если participant нет (новые попытки):
    # первые непустые ответы на вопросы-поля теста.
    respondent: str | None = None
    score: int
    total: int
    percent: float
    created_at: datetime


class TestAttemptsOut(BaseModel):
    """Страница попыток по тесту + сводка по всем попыткам."""
    test_id: str
    test_title: str
    attempts: list[AttemptSummary]
    attempts_count: int
    average_percent: float
    # У теста настроен сертификат: методист может перевыпустить PNG по попытке.
    certificate_enabled: bool = False
    # Запрошенная страница и её размер (attempts — только эта страница).
    page: int = 1
    page_size: int = 20


class QuestionDetail(BaseModel):
    """Разбор одного вопроса в попытке (человекочитаемо)."""
    question_id: str
    type: str
    text: str
    is_correct: bool
    # вес вопроса: 0 — вопрос без оценки (показываем ввод, а не ✓/✗)
    points: int = 0
    given: list[str] = Field(default_factory=list)     # что ответил (текстом)
    correct: list[str] = Field(default_factory=list)   # правильный ответ (текстом)


class AttemptDetail(BaseModel):
    """Детальный просмотр одной попытки для владельца теста."""
    id: str
    test_id: str
    test_title: str
    guest_name: str | None = None
    participant: ParticipantOut | None = None
    respondent: str | None = None
    user_id: str | None = None
    score: int
    total: int
    percent: float
    created_at: datetime
    questions: list[QuestionDetail] = Field(default_factory=list)

