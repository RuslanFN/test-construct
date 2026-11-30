"""Тесты разбаловки: вес вопроса 0..5 и вопросы без оценки.

Правило: вопрос с points=0 не идёт в зачёт — ни в числитель, ни в знаменатель,
и правильного ответа у него нет. Проверка веса выполняется на сервере, поэтому
подделка `points`/`is_correct` на клиенте не даёт баллов.
"""
import uuid

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from models.question import Question
from schemas.attempt import AttemptSubmit, GivenAnswer, ParticipantIn
from services import attempt_service, test_service
from tests.conftest import make_question


def _participant() -> ParticipantIn:
    return ParticipantIn(
        last_name='Иванов',
        first_name='Иван',
        certificate_number='1234567890',
    )


def _test_doc(questions: list) -> dict:
    return {'_id': uuid.uuid4(), 'title': 'Тест', 'questions': questions}


def _one_question(points: int = 1):
    """Вопрос с одним правильным ответом. Возвращает (вопрос, id верного, id неверного)."""
    correct_id = str(uuid.uuid4())
    wrong_id = str(uuid.uuid4())
    q = make_question('one', points=points, answers=[
        {'id': correct_id, 'text': 'Верно', 'is_correct': True},
        {'id': wrong_id, 'text': 'Неверно', 'is_correct': False},
    ])
    return q, correct_id, wrong_id


# ---------- взвешенный подсчёт ----------

async def test_weighted_score_sums_points(fake_db):
    q1, c1, _ = _one_question(points=2)
    q2, c2, _ = _one_question(points=3)
    doc = _test_doc([q1, q2])
    payload = AttemptSubmit(participant=_participant(), answers=[
        GivenAnswer(question_id=q1['id'], selected=[c1]),
        GivenAnswer(question_id=q2['id'], selected=[c2]),
    ])
    result = await attempt_service.submit_attempt(doc, payload, None)
    assert result.total == 5
    assert result.score == 5
    assert result.percent == 100.0


async def test_partial_weight_gives_ratio(fake_db):
    q1, c1, _ = _one_question(points=2)
    q2, _, w2 = _one_question(points=3)
    doc = _test_doc([q1, q2])
    payload = AttemptSubmit(participant=_participant(), answers=[
        GivenAnswer(question_id=q1['id'], selected=[c1]),   # верно, 2 балла
        GivenAnswer(question_id=q2['id'], selected=[w2]),   # неверно, 0 из 3
    ])
    result = await attempt_service.submit_attempt(doc, payload, None)
    assert result.total == 5
    assert result.score == 2
    assert result.percent == 40.0


# ---------- вопросы без оценки ----------

async def test_points_zero_excluded_from_total(fake_db):
    q1, c1, _ = _one_question(points=2)
    q2, _, _ = _one_question(points=0)
    doc = _test_doc([q1, q2])
    payload = AttemptSubmit(participant=_participant(), answers=[
        GivenAnswer(question_id=q1['id'], selected=[c1]),
    ])
    result = await attempt_service.submit_attempt(doc, payload, None)
    assert result.total == 2          # только зачётный вопрос
    assert result.score == 2
    assert result.percent == 100.0     # вопрос-поле не «размывает» процент
    unscored = next(r for r in result.results if r.question_id == q2['id'])
    assert unscored.points == 0
    assert unscored.correct_answer == []


async def test_unscored_correct_flag_ignored(fake_db):
    """Попадание в правильный ответ не даёт баллов, если вопрос без оценки."""
    q, correct, _ = _one_question(points=0)
    doc = _test_doc([q])
    payload = AttemptSubmit(participant=_participant(), answers=[
        GivenAnswer(question_id=q['id'], selected=[correct]),
    ])
    result = await attempt_service.submit_attempt(doc, payload, None)
    assert result.score == 0
    assert result.total == 0
    assert result.results[0].is_correct is False
    assert result.results[0].points == 0


async def test_all_unscored_percent_zero(fake_db):
    q1, _, _ = _one_question(points=0)
    q2, _, _ = _one_question(points=0)
    doc = _test_doc([q1, q2])
    payload = AttemptSubmit(participant=_participant(), answers=[])
    result = await attempt_service.submit_attempt(doc, payload, None)
    assert result.total == 0
    assert result.score == 0
    assert result.percent == 0.0


async def test_unscored_question_still_can_be_required(fake_db):
    """Вопрос без баллов может быть обязательным (сбор данных)."""
    q, _, _ = _one_question(points=0)
    q['required'] = True
    doc = _test_doc([q])
    payload = AttemptSubmit(participant=_participant(), answers=[])
    with pytest.raises(HTTPException) as e:
        await attempt_service.submit_attempt(doc, payload, None)
    assert e.value.status_code == 400


async def test_legacy_question_without_points_counts_as_one(fake_db):
    """Старые документы без поля points читаются как 1 балл."""
    correct_id = str(uuid.uuid4())
    q = make_question('one', answers=[
        {'id': correct_id, 'text': 'Верно', 'is_correct': True},
    ])
    q.pop('points')
    doc = _test_doc([q])
    payload = AttemptSubmit(participant=_participant(), answers=[
        GivenAnswer(question_id=q['id'], selected=[correct_id]),
    ])
    result = await attempt_service.submit_attempt(doc, payload, None)
    assert result.total == 1
    assert result.score == 1


# ---------- серверная нормализация при сохранении ----------

def test_normalize_strips_correct_answer_when_zero_points():
    correct_id = str(uuid.uuid4())
    q = make_question('one', points=0, answers=[
        {'id': correct_id, 'text': 'A', 'is_correct': True},
    ])
    model = Question(**q)
    test_service._normalize_questions([model])
    assert all(a.is_correct is False for a in model.answers)


def test_normalize_keeps_correct_answer_when_positive_points():
    correct_id = str(uuid.uuid4())
    q = make_question('one', points=2, answers=[
        {'id': correct_id, 'text': 'A', 'is_correct': True},
    ])
    model = Question(**q)
    test_service._normalize_questions([model])
    assert any(a.is_correct for a in model.answers)


# ---------- детали попытки отдают вес вопроса ----------

async def test_detail_exposes_points_from_snapshot(fake_db):
    from datetime import datetime, timezone

    test_id = uuid.uuid4()
    qid = str(uuid.uuid4())
    attempt_id = uuid.uuid4()
    fake_db['attempts']._docs.append({
        '_id': attempt_id, 'test_id': test_id, 'test_title': 'T',
        'score': 0, 'total': 0, 'percent': 0.0,
        'created_at': datetime.now(timezone.utc),
        'results': [{
            'question_id': qid, 'is_correct': False, 'points': 0,
            'text': 'Как вас зовут?', 'given_texts': ['Иван'], 'correct_texts': [],
            'given_answer': [], 'correct_answer': [],
        }],
    })
    detail = await attempt_service.get_attempt_detail(
        {'_id': test_id, 'title': 'T', 'questions': []}, attempt_id
    )
    assert detail.questions[0].points == 0
    assert detail.questions[0].given == ['Иван']


async def test_average_ignores_attempts_without_scored_questions(fake_db):
    """Попытки-анкеты (total == 0) не занижают средний процент."""
    from datetime import datetime, timezone

    test_id = uuid.uuid4()
    fake_db['attempts']._docs.append({
        '_id': uuid.uuid4(), 'test_id': test_id, 'score': 1, 'total': 2, 'percent': 50.0,
        'created_at': datetime.now(timezone.utc),
    })
    fake_db['attempts']._docs.append({
        '_id': uuid.uuid4(), 'test_id': test_id, 'score': 0, 'total': 0, 'percent': 0.0,
        'created_at': datetime.now(timezone.utc),
    })
    out = await attempt_service.list_test_attempts({'_id': test_id, 'title': 'T'})
    assert out.attempts_count == 2
    assert out.average_percent == 50.0


# ---------- валидация веса ----------

@pytest.mark.parametrize('bad_points', [-1, 6, 100])
def test_points_out_of_range_rejected_in_russian(bad_points):
    q = make_question('one', points=bad_points)
    with pytest.raises(ValidationError) as e:
        Question(**q)
    assert 'от 0 до 5' in str(e.value)


@pytest.mark.parametrize('good_points', [0, 1, 5])
def test_points_in_range_accepted(good_points):
    q = make_question('one', points=good_points)
    assert Question(**q).points == good_points
