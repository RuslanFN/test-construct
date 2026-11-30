from enum import Enum


class QuestionType(str, Enum):
    """Тип вопроса. Значения совпадают с фронтендом (schemas.ts)."""
    ONE = 'one'                     # один правильный ответ
    SOME = 'some'                   # несколько правильных ответов
    MATCH = 'match'                 # сопоставление
    TEXT = 'text'                   # текстовый ответ
    TEXTAREA = 'textarea'           # многострочный ответ (всегда без оценки)
    FIO = 'fio'                     # ФИО: фамилия, имя, отчество
    CERTIFICATE = 'certificate'     # номер сертификата ПФДО (10 цифр, 86…)
    DATE = 'date'                   # поле «дата»
    EMAIL = 'email'                 # поле «электронная почта»
    SELECT = 'select'               # выбор одного значения из списка
    MUNICIPALITY = 'municipality'   # муниципалитет ХМАО (фиксированный список)
    CHECKBOX = 'checkbox'           # одиночный чекбокс-подтверждение
    PHONE = 'phone'                 # поле «телефон»
    CONSENT = 'consent'             # согласие на обработку ПДн (legacy, без оценки)


# Поля персональных данных: собирают сведения об участнике, а не ответы теста.
# Всегда без оценки и включают автоматическое согласие на обработку ПДн.
DATA_TYPES = frozenset({
    QuestionType.FIO,
    QuestionType.DATE,
    QuestionType.EMAIL,
    QuestionType.PHONE,
    QuestionType.CERTIFICATE,
    QuestionType.MUNICIPALITY,
})

# Поля анкеты: всегда без оценки, в числитель/знаменатель не входят.
# `text` сюда не входит: он может быть как зачётным, так и полем с points=0.
UNSCORED_TYPES = DATA_TYPES | frozenset({
    QuestionType.SELECT,
    QuestionType.CHECKBOX,
    QuestionType.TEXTAREA,
    QuestionType.CONSENT,
})

# Типы, у которых методист может включить флаг «персональные данные» при
# points=0. Это свободные/списочные поля, а не one/some/match: последние
# остаются вопросом с вариантами и в карточку данных не попадают.
PD_FLAG_TYPES = frozenset({
    QuestionType.TEXT,
    QuestionType.TEXTAREA,
    QuestionType.SELECT,
    QuestionType.CHECKBOX,
})
