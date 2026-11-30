"""Поля анкеты: date/email/select/municipality/checkbox/phone.

Все они всегда без оценки (points=0), не входят в total/percent, но их
значения проверяются на сервере и сохраняются в снимке попытки.
"""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from constants import MUNICIPALITIES
from models.question import Question
from schemas.attempt import AttemptSubmit, GivenAnswer
from services import attempt_service, test_service
from tests.conftest import make_question


def _test_doc(questions: list) -> dict:
    return {'_id': uuid.uuid4(), 'title': 'Тест', 'questions': questions}


def _question(qtype: str, *, answers: list | None = None, points: int = 5, required: bool = False) -> dict:
    return make_question(qtype, answers=answers or [], points=points, required=required)


def _payload(q: dict, value: str | None, *, consent: bool = True) -> AttemptSubmit:
    answers = [] if value is None else [
        GivenAnswer(question_id=q['id'], selected=[value]),
    ]
    # Поля ПДн требуют согласия; в тестах полей оно всегда дано.
    return AttemptSubmit(answers=answers, pd_consent=consent)


async def _submit(q: dict, value: str | None):
    return await attempt_service.submit_attempt(_test_doc([q]), _payload(q, value), None)


def test_municipalities_list_has_22_unique_values():
    assert len(MUNICIPALITIES) == 22
    assert len(set(MUNICIPALITIES)) == 22
    assert 'г. Нижневартовск' in MUNICIPALITIES
    assert 'Сургутский район' in MUNICIPALITIES


# ---------- всегда без оценки ----------

@pytest.mark.parametrize('qtype', [
    'fio', 'certificate', 'date', 'email', 'select', 'municipality',
    'checkbox', 'phone', 'textarea', 'consent',
])
def test_field_types_forced_unscored_on_save(qtype):
    answers = [
        {'id': str(uuid.uuid4()), 'text': 'Вариант', 'is_correct': True},
    ] if qtype == 'select' else [
        {'id': str(uuid.uuid4()), 'text': 'Лишнее', 'is_correct': True},
    ]
    model = Question(**_question(qtype, answers=answers, points=5))
    test_service._normalize_questions([model])

    assert model.points == 0
    assert model.pairs == []
    if qtype == 'select':
        # Варианты — справочник для выбора, но правильного ответа нет.
        assert [a.text for a in model.answers] == ['Вариант']
        assert all(a.is_correct is False for a in model.answers)
    else:
        assert model.answers == []
    is_data = qtype in ('fio', 'certificate', 'date', 'email', 'municipality', 'phone')
    assert model.is_personal_data is is_data


def test_scored_question_cannot_be_marked_personal_data():
    """Клиент не может «назначить» зачётный вопрос полем ПДн."""
    model = Question(**_question('one', points=3))
    model.is_personal_data = True
    test_service._normalize_questions([model])
    assert model.is_personal_data is False


def test_unscored_text_keeps_personal_data_flag():
    """Свободный вопрос без оценки может собирать ПДн — флаг сохраняется."""
    data = _question('text', points=0)
    data['is_personal_data'] = True
    model = Question(**data)
    test_service._normalize_questions([model])
    assert model.points == 0
    assert model.is_personal_data is True


def test_unscored_choice_cannot_be_personal_data():
    """one/some/match остаются вопросами с вариантами — флаг ПДн сбрасывается."""
    data = _question('one', points=0)
    data['is_personal_data'] = True
    model = Question(**data)
    test_service._normalize_questions([model])
    assert model.is_personal_data is False


def test_select_empty_options_dropped_on_save():
    model = Question(**_question('select', answers=[
        {'id': str(uuid.uuid4()), 'text': '  ', 'is_correct': False},
        {'id': str(uuid.uuid4()), 'text': '  Первый  ', 'is_correct': False},
    ]))
    test_service._normalize_questions([model])
    assert [a.text for a in model.answers] == ['Первый']


# ---------- date ----------

async def test_date_valid_saved(fake_db):
    q = _question('date')
    result = await _submit(q, '2010-05-12')

    assert result.total == 0
    assert result.score == 0
    assert result.results[0].points == 0
    assert result.results[0].is_correct is False
    assert result.results[0].given_answer == ['2010-05-12']
    assert fake_db['attempts']._docs[0]['results'][0]['given_texts'] == ['2010-05-12']


@pytest.mark.parametrize('value', ['12.05.2010', '1899-12-31', '2101-01-01', 'не дата'])
async def test_date_invalid_400(fake_db, value):
    q = _question('date')
    with pytest.raises(HTTPException) as e:
        await _submit(q, value)
    assert e.value.status_code == 400
    assert 'дату' in e.value.detail


# ---------- email ----------

async def test_email_valid_saved(fake_db):
    q = _question('email')
    result = await _submit(q, '  test@example.com  ')
    assert result.total == 0
    assert result.results[0].given_answer == ['test@example.com']


@pytest.mark.parametrize('value', ['test@example', 'test example@mail.ru', '@mail.ru'])
async def test_email_invalid_400(fake_db, value):
    q = _question('email')
    with pytest.raises(HTTPException) as e:
        await _submit(q, value)
    assert e.value.status_code == 400
    assert 'почты' in e.value.detail


# ---------- phone ----------

@pytest.mark.parametrize('value, expected', [
    ('8 (912) 345-67-89', '+79123456789'),
    ('+7 912 345-67-89', '+79123456789'),
    ('9123456789', '+79123456789'),
])
async def test_phone_normalized(fake_db, value, expected):
    q = _question('phone')
    result = await _submit(q, value)
    assert result.total == 0
    assert result.results[0].given_answer == [expected]


@pytest.mark.parametrize('value', ['123', '891234567890', '+1 912 345-67-89'])
async def test_phone_invalid_400(fake_db, value):
    q = _question('phone')
    with pytest.raises(HTTPException) as e:
        await _submit(q, value)
    assert e.value.status_code == 400
    assert 'телефона' in e.value.detail


# ---------- select ----------

def _select_question() -> dict:
    return _question('select', answers=[
        {'id': str(uuid.uuid4()), 'text': 'Первый', 'is_correct': False},
        {'id': str(uuid.uuid4()), 'text': 'Второй', 'is_correct': False},
    ])


async def test_select_valid_option_saved(fake_db):
    q = _select_question()
    result = await _submit(q, 'Второй')
    assert result.total == 0
    assert result.results[0].given_answer == ['Второй']


async def test_select_value_not_in_options_400(fake_db):
    q = _select_question()
    with pytest.raises(HTTPException) as e:
        await _submit(q, 'Третий')
    assert e.value.status_code == 400
    assert 'из списка' in e.value.detail


# ---------- municipality ----------

async def test_municipality_valid_saved(fake_db):
    q = _question('municipality')
    value = MUNICIPALITIES[0]
    result = await _submit(q, value)
    assert result.total == 0
    assert result.results[0].given_answer == [value]


async def test_municipality_not_from_list_400(fake_db):
    q = _question('municipality')
    with pytest.raises(HTTPException) as e:
        await _submit(q, 'Москва')
    assert e.value.status_code == 400
    assert 'муниципалитет' in e.value.detail


# ---------- checkbox ----------

async def test_checkbox_checked_saved(fake_db):
    q = _question('checkbox')
    result = await _submit(q, '1')
    assert result.total == 0
    assert result.results[0].given_answer == ['да']


async def test_checkbox_unchecked_optional_ok(fake_db):
    q = _question('checkbox')
    result = await _submit(q, None)
    assert result.total == 0
    assert result.results[0].given_answer == []


async def test_checkbox_required_unchecked_400(fake_db):
    q = _question('checkbox', required=True)
    with pytest.raises(HTTPException) as e:
        await _submit(q, None)
    assert e.value.status_code == 400


# ---------- обязательность полей ----------

@pytest.mark.parametrize('qtype', ['date', 'email', 'select', 'municipality', 'phone'])
async def test_required_field_blank_400(fake_db, qtype):
    q = _question(qtype, required=True)
    with pytest.raises(HTTPException) as e:
        await _submit(q, None)
    assert e.value.status_code == 400
    assert 'обязательные' in e.value.detail



# ---------- публичный API ----------

def test_public_fields_unscored_and_options():
    select = _select_question()
    select['points'] = 5
    municipality = _question('municipality', points=5)
    email = _question('email', points=5)
    public = test_service.test_to_public({
        '_id': uuid.uuid4(),
        'title': 'Тест',
        'questions': [select, municipality, email],
    })

    by_type = {q.type: q for q in public.questions}
    assert by_type['select'].points == 0
    assert by_type['select'].options == ['Первый', 'Второй']
    # id вариантов в публичный API не уходят — только тексты
    assert by_type['select'].answers == []
    assert by_type['municipality'].points == 0
    assert by_type['municipality'].options == list(MUNICIPALITIES)
    assert by_type['email'].points == 0
    assert by_type['email'].options == []


# ---------- текстовые поля и подпись попытки ----------

async def test_text_snapshot_preserves_case(fake_db):
    q = _question('text', points=0)
    result = await _submit(q, 'Иванов Иван')
    assert result.total == 0
    assert fake_db['attempts']._docs[0]['results'][0]['given_texts'] == ['Иванов Иван']


@pytest.mark.parametrize('value', ['=1+1', '+1', '-1', '@SUM(A1)', '=HYPERLINK("http://evil")'])
async def test_xlsx_escapes_formula_like_values(fake_db, value):
    """Excel-инъекция: значения и заголовки не должны исполняться как формулы."""
    import io

    from openpyxl import load_workbook

    q = _question('textarea')
    q['text'] = value
    doc = _test_doc([q])
    await attempt_service.submit_attempt(doc, _payload(q, value), None)

    data = await attempt_service.attempts_to_xlsx({
        '_id': doc['_id'],
        'title': 'Тест',
        'questions': [q],
    })
    ws = load_workbook(io.BytesIO(data)).active
    # 5 служебных колонок, затем ответ на единственный вопрос.
    # Заголовок начинается с номера вопроса — формулой не станет.
    assert str(ws.cell(row=1, column=6).value).startswith('1. ')
    # Значение экранировано апострофом.
    assert str(ws.cell(row=2, column=6).value).startswith("'")


async def test_xlsx_contains_normalized_field_value(fake_db):
    import io

    from openpyxl import load_workbook

    q = _question('phone')
    doc = _test_doc([q])
    await attempt_service.submit_attempt(doc, _payload(q, '8 (912) 345-67-89'), None)

    data = await attempt_service.attempts_to_xlsx({
        '_id': doc['_id'],
        'title': 'Тест',
        'questions': [q],
    })
    ws = load_workbook(io.BytesIO(data)).active
    row = [cell.value for cell in ws[2]]
    # Ведущий «+» экранируется апострофом, чтобы Excel не принял номер за формулу.
    assert "'+79123456789" in row


async def test_xlsx_formats_date_field_as_day_month_year(fake_db):
    import io

    from openpyxl import load_workbook

    q = _question('date')
    doc = _test_doc([q])
    await attempt_service.submit_attempt(doc, _payload(q, '2026-11-30'), None)

    data = await attempt_service.attempts_to_xlsx({
        '_id': doc['_id'],
        'title': 'Тест',
        'questions': [q],
    })
    ws = load_workbook(io.BytesIO(data)).active
    row = [cell.value for cell in ws[2]]
    assert '30.11.2026' in row


async def test_xlsx_formats_created_at_in_project_timezone(fake_db):
    import io

    from openpyxl import load_workbook

    test_id = uuid.uuid4()
    fake_db['attempts']._docs.append({
        '_id': uuid.uuid4(), 'test_id': test_id, 'score': 0, 'total': 0, 'percent': 0.0,
        'created_at': datetime(2026, 11, 30, 9, 5, tzinfo=timezone.utc),
    })

    data = await attempt_service.attempts_to_xlsx({'_id': test_id, 'title': 'T'})
    ws = load_workbook(io.BytesIO(data)).active
    # UTC 09:05 -> ХМАО (UTC+5) 14:05, формат ДД.ММ.ГГГГ ЧЧ:ММ.
    assert ws.cell(row=2, column=4).value == '30.11.2026 14:05'


async def test_respondent_prefers_fio_over_other_fields(fake_db):
    test_id = uuid.uuid4()
    fio_q = _question('fio', points=0)
    email_q = _question('email', points=0)
    fake_db['attempts']._docs.append({
        '_id': uuid.uuid4(),
        'test_id': test_id,
        'test_title': 'T',
        'score': 0, 'total': 0, 'percent': 0.0,
        'created_at': datetime.now(timezone.utc),
        'results': [
            {
                'question_id': email_q['id'], 'is_correct': False, 'points': 0,
                'text': 'Email', 'given_texts': ['test@example.com'], 'correct_texts': [],
                'given_answer': [], 'correct_answer': [],
            },
            {
                'question_id': fio_q['id'], 'is_correct': False, 'points': 0,
                'text': 'ФИО', 'given_texts': ['Иванов Иван Иванович'], 'correct_texts': [],
                'given_answer': [], 'correct_answer': [],
            },
        ],
    })

    out = await attempt_service.list_test_attempts({
        '_id': test_id,
        'title': 'T',
        'questions': [email_q, fio_q],
    })
    assert out.attempts[0].respondent == 'Иванов Иван Иванович'


# ---------- fio ----------

async def test_fio_valid_saved_as_single_text(fake_db):
    q = _question('fio')
    payload = AttemptSubmit(
        answers=[GivenAnswer(question_id=q['id'], selected=[' Иванов ', ' Иван ', ' Иванович '])],
        pd_consent=True,
    )
    result = await attempt_service.submit_attempt(_test_doc([q]), payload, None)
    assert result.total == 0
    assert result.results[0].given_answer == ['Иванов Иван Иванович']
    assert fake_db['attempts']._docs[0]['results'][0]['given_texts'] == ['Иванов Иван Иванович']


async def test_fio_without_middle_name_saved(fake_db):
    q = _question('fio')
    payload = AttemptSubmit(
        answers=[GivenAnswer(question_id=q['id'], selected=['Иванов', 'Иван', ''])],
        pd_consent=True,
    )
    result = await attempt_service.submit_attempt(_test_doc([q]), payload, None)
    assert result.results[0].given_answer == ['Иванов Иван']


async def test_fio_part_too_long_400(fake_db):
    q = _question('fio')
    payload = AttemptSubmit(
        answers=[GivenAnswer(question_id=q['id'], selected=['И' * 31, 'Иван', ''])],
        pd_consent=True,
    )
    with pytest.raises(HTTPException) as e:
        await attempt_service.submit_attempt(_test_doc([q]), payload, None)
    assert e.value.status_code == 400


async def test_required_fio_without_first_name_400(fake_db):
    q = _question('fio', required=True)
    payload = AttemptSubmit(
        answers=[GivenAnswer(question_id=q['id'], selected=['Иванов', '', ''])],
        pd_consent=True,
    )
    with pytest.raises(HTTPException) as e:
        await attempt_service.submit_attempt(_test_doc([q]), payload, None)
    assert e.value.status_code == 400


# ---------- certificate ----------

@pytest.mark.parametrize('value', ['8612345678', '86 12 345678', '86-12345678'])
async def test_certificate_valid_normalized(fake_db, value):
    q = _question('certificate')
    result = await _submit(q, value)
    assert result.total == 0
    assert result.results[0].given_answer == ['8612345678']


@pytest.mark.parametrize('value', ['1234567890', '861234567', '86123456789', '86ABC45678'])
async def test_certificate_invalid_400(fake_db, value):
    q = _question('certificate')
    with pytest.raises(HTTPException) as e:
        await _submit(q, value)
    assert e.value.status_code == 400
    assert 'сертификата' in e.value.detail


# ---------- textarea ----------

async def test_textarea_unscored_and_length_limited(fake_db):
    q = _question('textarea')
    result = await _submit(q, '  Многострочный ответ  ')
    assert result.total == 0
    assert result.results[0].points == 0
    assert result.results[0].given_answer == ['Многострочный ответ']

    q2 = _question('textarea')
    with pytest.raises(HTTPException) as e:
        await _submit(q2, 'x' * 2001)
    assert e.value.status_code == 400


def test_public_api_marks_data_fields():
    fio = _question('fio')
    text_data = _question('text', points=0)
    text_data['is_personal_data'] = True
    scored = _question('one', points=2)
    public = test_service.test_to_public({
        '_id': uuid.uuid4(),
        'title': 'Тест',
        'questions': [fio, text_data, scored],
    })
    by_type = {q.type: q for q in public.questions}
    assert public.pd_consent_required is True
    assert by_type['fio'].is_data_field is True
    assert by_type['text'].is_data_field is True
    assert by_type['one'].is_data_field is False

