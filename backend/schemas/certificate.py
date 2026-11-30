"""Контракты API для шаблонов сертификатов.

Диапазоны проверяются здесь, чтобы сообщения об ошибках были на русском, а в
документ Mongo не попадали заведомо неверные координаты и размеры.
"""
import re
import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

_ALLOWED_KEYS = {'fio', 'result', 'date', 'test_title', 'free'}
_ALLOWED_ALIGNS = {'left', 'center', 'right'}
_HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')

MAX_NAME_LENGTH = 120
MAX_FIELDS = 20
MAX_FREE_TEXT = 500
MIN_CANVAS = 200
MAX_CANVAS = 4000
MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 300
MIN_FIELD_WIDTH = 40
MIN_LINES = 1
MAX_LINES = 6


class CertificateFieldIn(BaseModel):
    """Поле макета, как его присылает и получает редактор."""
    key: str
    text: str = ''
    x: int
    y: int
    font_size: int = 48
    color: str = '#1f2937'
    align: str = 'left'
    max_width: int = 600
    max_lines: int = 1
    wrap: bool = False
    bold: bool = False

    @field_validator('key')
    @classmethod
    def validate_key(cls, v: str) -> str:
        if v not in _ALLOWED_KEYS:
            raise ValueError('Неизвестное поле сертификата')
        return v

    @field_validator('text')
    @classmethod
    def validate_text(cls, v: str) -> str:
        v = (v or '').strip()
        if len(v) > MAX_FREE_TEXT:
            raise ValueError(f'Текст поля слишком длинный (максимум {MAX_FREE_TEXT} символов)')
        return v

    @field_validator('x', 'y')
    @classmethod
    def validate_coordinate(cls, v: int) -> int:
        if v < 0 or v > MAX_CANVAS:
            raise ValueError(f'Координата должна быть от 0 до {MAX_CANVAS}')
        return v

    @field_validator('font_size')
    @classmethod
    def validate_font_size(cls, v: int) -> int:
        if v < MIN_FONT_SIZE or v > MAX_FONT_SIZE:
            raise ValueError(
                f'Размер шрифта должен быть от {MIN_FONT_SIZE} до {MAX_FONT_SIZE}'
            )
        return v

    @field_validator('color')
    @classmethod
    def validate_color(cls, v: str) -> str:
        if not _HEX_COLOR.fullmatch(v or ''):
            raise ValueError('Цвет должен быть в формате #RRGGBB')
        return v.lower()

    @field_validator('align')
    @classmethod
    def validate_align(cls, v: str) -> str:
        if v not in _ALLOWED_ALIGNS:
            raise ValueError('Выравнивание должно быть left, center или right')
        return v

    @field_validator('max_width')
    @classmethod
    def validate_max_width(cls, v: int) -> int:
        if v < MIN_FIELD_WIDTH or v > MAX_CANVAS:
            raise ValueError(
                f'Ширина поля должна быть от {MIN_FIELD_WIDTH} до {MAX_CANVAS}'
            )
        return v

    @field_validator('max_lines')
    @classmethod
    def validate_max_lines(cls, v: int) -> int:
        if v < MIN_LINES or v > MAX_LINES:
            raise ValueError(f'Число строк должно быть от {MIN_LINES} до {MAX_LINES}')
        return v


class CertificateTemplateCreate(BaseModel):
    """Создание/изменение шаблона."""
    name: str
    background_media_id: uuid.UUID | None = None
    width: int = 1600
    height: int = 1131
    fields: list[CertificateFieldIn] = Field(default_factory=list)

    @field_validator('name')
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = (v or '').strip()
        if not v:
            raise ValueError('Укажите название шаблона')
        if len(v) > MAX_NAME_LENGTH:
            raise ValueError(
                f'Название слишком длинное (максимум {MAX_NAME_LENGTH} символов)'
            )
        return v

    @field_validator('width', 'height')
    @classmethod
    def validate_canvas(cls, v: int) -> int:
        if v < MIN_CANVAS or v > MAX_CANVAS:
            raise ValueError(f'Размер холста должен быть от {MIN_CANVAS} до {MAX_CANVAS}')
        return v

    @field_validator('fields')
    @classmethod
    def validate_fields_count(cls, v: list[CertificateFieldIn]) -> list[CertificateFieldIn]:
        if len(v) > MAX_FIELDS:
            raise ValueError(f'Слишком много полей (максимум {MAX_FIELDS})')
        return v

    @model_validator(mode='after')
    def validate_bounds(self):
        # Поля не должны выходить за холст: иначе на PNG они обрежутся.
        for field in self.fields:
            if field.x > self.width:
                raise ValueError('Поле выходит за границы холста по горизонтали')
            if field.y > self.height:
                raise ValueError('Поле выходит за границы холста по вертикали')
            if field.max_width > self.width:
                raise ValueError('Ширина поля не может быть больше ширины холста')
        return self


class CertificateTemplateSummary(BaseModel):
    """Краткая карточка для списка шаблонов."""
    id: str
    name: str
    background_media_id: str | None = None
    background_url: str | None = None
    width: int
    height: int
    fields_count: int
    updated_at: datetime


class CertificateTemplateDetail(BaseModel):
    """Шаблон для редактора."""
    id: str
    name: str
    background_media_id: str | None = None
    background_url: str | None = None
    width: int
    height: int
    fields: list[CertificateFieldIn] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
