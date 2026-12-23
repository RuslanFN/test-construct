"""Тесты валидации схемы сохранения теста (описание)."""
import pytest
from pydantic import ValidationError

from schemas.test import TestCreate


def _make(**over):
    data = dict(title='Мой тест', description=None)
    data.update(over)
    return data


def test_description_defaults_to_none():
    t = TestCreate(**_make())
    assert t.description is None


def test_description_accepts_multiline_and_markup():
    # Храним как есть: переносы строк, отступы и маркеры ** / * не трогаем,
    # разметку разбирает клиент при показе.
    v = 'Первая строка\n    с отступом\n**жирный** и *курсив*'
    t = TestCreate(**_make(description=v))
    assert t.description == v


def test_description_too_long_rejected():
    with pytest.raises(ValidationError) as e:
        TestCreate(**_make(description='а' * 2001))
    assert 'слишком длинное' in str(e.value)


def test_description_max_length_allowed():
    t = TestCreate(**_make(description='а' * 2000))
    assert len(t.description) == 2000
