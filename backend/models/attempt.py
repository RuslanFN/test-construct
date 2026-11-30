import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, Field


class QuestionResult(BaseModel):
    """
    Результат по одному вопросу.

    Хранит СНИМОК текстов на момент прохождения (`text`, `given_texts`,
    `correct_texts`). Благодаря этому правка или удаление вариантов ответа
    в тесте не искажает уже сохранённые результаты.

    Поля `given_answer` / `correct_answer` оставлены как id-ссылки
    (совместимость со старыми попытками).
    """
    question_id: uuid.UUID
    is_correct: bool
    # Вес вопроса на момент прохождения (0 — вопрос без оценки). Снимок нужен,
    # чтобы правка баллов в тесте позже не искажала уже сохранённый результат.
    points: int = 0
    # снимок текстов на момент прохождения
    text: str = ''
    given_texts: list[str] = Field(default_factory=list)
    correct_texts: list[str] = Field(default_factory=list)
    # id-ссылки (legacy, для старых попыток)
    given_answer: list[str] = Field(default_factory=list)  # id выбранных ответов/пар
    correct_answer: list[str] = Field(default_factory=list)


class Participant(BaseModel):
    """Данные участника (legacy).

    Раньше заполнялись отдельным блоком перед прохождением. Сейчас данные
    собираются вопросами теста, но поле оставлено, чтобы читать старые попытки
    и принимать совместимые запросы.
    """
    last_name: str
    first_name: str
    middle_name: str | None = None
    certificate_number: str  # номер сертификата, 10 цифр


class AttemptConsent(BaseModel):
    """
    Согласие на обработку ПДн, зафиксированное при отправке попытки.

    В текущей версии согласие даётся одной галочкой, которая появляется
    автоматически, если в тесте есть поля ПДн (`Attempt.pd_consent` ←
    `AttemptSubmit.pd_consent`). У старых тестов согласие могло быть отдельным
    вопросом типа `consent` — такой вариант по-прежнему читается и имеет
    приоритет. Для аудита 152-ФЗ храним не только факт/дату/версию, но и текст,
    который видел участник, id вопроса (если он был), IP и user-agent.
    """
    granted: bool = False
    granted_at: datetime | None = None
    version: str | None = None
    # снимок текста согласия и id вопроса, в котором оно было дано
    text: str | None = None
    question_id: uuid.UUID | None = None
    ip: str | None = None
    user_agent: str | None = None


class Attempt(BaseModel):
    """
    Попытка прохождения теста (коллекция `attempts`).

    Участник проходит без аккаунта. Идентификация — по ответам на вопросы
    теста (ФИО, сертификат и т.п. методист добавляет как поля-анкеты с
    `points=0`). Поле `participant` оставлено только для старых попыток.
    Хранит итоговый результат и разбивку по вопросам.
    """
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    test_id: uuid.UUID
    test_title: str

    user_id: uuid.UUID | None = None
    guest_name: str | None = None  # legacy, больше не заполняется
    participant: Participant | None = None  # legacy, новые попытки не заполняют

    # согласие на обработку ПДн из вопроса типа `consent`
    pd_consent: AttemptConsent = Field(default_factory=AttemptConsent)

    score: int = 0          # сумма баллов за верные вопросы
    total: int = 0          # максимум баллов по зачётным вопросам (points > 0)
    percent: float = 0.0    # процент набранных баллов от максимума

    results: list[QuestionResult] = Field(default_factory=list)

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
