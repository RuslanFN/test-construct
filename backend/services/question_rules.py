"""Правила интерпретации вопросов теста (общие для сохранения и прохождения).

Держим их в одном месте, чтобы публичный API, сохранение теста и проверка
попытки одинаково понимали, какие вопросы зачётные и какие собирают ПДн.
"""
from models.question_type import DATA_TYPES, PD_FLAG_TYPES, UNSCORED_TYPES


def question_points(question: dict) -> int:
    """Вес вопроса в баллах (0..5). Старые документы без поля — 1 балл.

    Поля анкеты и согласие не могут быть зачётными, даже если в старом
    документе остался вес.
    """
    if question.get('type') in UNSCORED_TYPES:
        return 0
    try:
        points = int(question.get('points', 1))
    except (TypeError, ValueError):
        points = 1
    return max(0, min(5, points))


def is_data_field(question: dict) -> bool:
    """Вопрос собирает персональные данные участника.

    Явные типы ПДн (`fio`, дата рождения, email, телефон, сертификат,
    муниципалитет) — всегда. Остальные поля могут быть помечены методистом, но
    только свободные/списочные (`text`, `textarea`, `select`, `checkbox`) и только
    при `points == 0`: зачётный вопрос не может быть полем ПДн.
    """
    if question.get('type') in DATA_TYPES:
        return True
    if question_points(question) > 0:
        return False
    if question.get('type') not in PD_FLAG_TYPES:
        return False
    return bool(question.get('is_personal_data'))
