"""Шаблон сертификата (коллекция `certificates`).

Шаблон — личный объект методиста: владелец видит и редактирует только свои,
администратор — все. Файл сертификата не хранится на диске и не имеет публичной
ссылки: PNG рендерится на сервере по данным попытки, поэтому подменить ФИО или
результат на клиенте нельзя.

Координаты полей (`x`, `y`) заданы в пикселях холста шаблона (`width` x
`height`). `x` — точка привязки с учётом выравнивания: левый край для `left`,
центр для `center`, правый край для `right`.
"""
import uuid
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


class CertificateFieldKey(str, Enum):
    """Что подставляется в поле сертификата."""
    FIO = 'fio'                # ФИО участника
    RESULT = 'result'          # баллы и процент
    DATE = 'date'              # дата прохождения
    TEST_TITLE = 'test_title'  # название теста
    FREE = 'free'              # произвольный текст методиста


class CertificateField(BaseModel):
    """Одно поле на макете сертификата."""
    key: CertificateFieldKey
    # Текст для `free`; для остальных ключей значение берётся из попытки.
    text: str = ''
    x: int
    y: int
    font_size: int = 48
    color: str = '#1f2937'
    align: str = 'left'          # left | center | right
    max_width: int = 600
    max_lines: int = 1           # используется при wrap=True
    wrap: bool = False           # переносить по словам
    bold: bool = False


class CertificateTemplate(BaseModel):
    """Документ шаблона сертификата."""
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str
    owner_id: uuid.UUID
    background_media_id: uuid.UUID | None = None
    width: int = 1600
    height: int = 1131
    fields: list[CertificateField] = Field(default_factory=list)

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
