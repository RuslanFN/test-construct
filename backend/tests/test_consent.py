"""Вопрос-согласие: без оценки, аудит согласия, обязательность."""
import uuid

import pytest
from fastapi import HTTPException

from models.question import Question
from schemas.attempt import AttemptSubmit, GivenAnswer
from services import attempt_service, test_service
from tests.conftest import make_question


def _test_doc(questions: list) -> dict:
    return {'_id': uuid.uuid4(), 'title': 'Тест', 'questions': questions}


def _consent_question(**over) -> dict:
    data = dict(text='Согласие на обработку ПДн', required=False, points=5, answers=[])
    data.update(over)
    return make_question('consent', **data)


async def test_consent_question_is_always_unscored(fake_db):
    """Даже если в документе остался вес, согласие в зачёт не входит."""
    q = _consent_question(points=5)
    payload = AttemptSubmit(answers=[GivenAnswer(question_id=q['id'], selected=['1'])])
    result = await attempt_service.submit_attempt(_test_doc([q]), payload, None)
    assert result.total == 0
    assert result.score == 0
    assert result.percent == 0.0
    assert result.results[0].points == 0
    assert result.results[0].is_correct is False


async def test_consent_audit_recorded(fake_db):
    """Факт согласия хранится вместе с текстом, версией, IP и user-agent."""
    q = _consent_question()
    payload = AttemptSubmit(answers=[GivenAnswer(question_id=q['id'], selected=['1'])])
    await attempt_service.submit_attempt(
        _test_doc([q]), payload, None, ip='10.0.0.1', user_agent='Test UA'
    )
    consent = fake_db['attempts']._docs[0]['pd_consent']
    assert consent['granted'] is True
    assert consent['granted_at'] is not None
    assert consent['version'] == '1.0'
    assert consent['text'] == 'Согласие на обработку ПДн'
    assert str(consent['question_id']) == q['id']
    assert consent['ip'] == '10.0.0.1'
    assert consent['user_agent'] == 'Test UA'


async def test_no_consent_question_means_not_granted(fake_db):
    """Сервер не выдумывает согласие, которого участник не давал."""
    q = make_question('one', points=0, answers=[])
    await attempt_service.submit_attempt(_test_doc([q]), AttemptSubmit(answers=[]), None)
    consent = fake_db['attempts']._docs[0]['pd_consent']
    assert consent['granted'] is False
    assert consent['granted_at'] is None
    assert consent['question_id'] is None


async def test_required_consent_unchecked_400(fake_db):
    q = _consent_question(required=True)
    payload = AttemptSubmit(answers=[GivenAnswer(question_id=q['id'], selected=[])])
    with pytest.raises(HTTPException) as e:
        await attempt_service.submit_attempt(_test_doc([q]), payload, None)
    assert e.value.status_code == 400


async def test_required_consent_checked_ok(fake_db):
    q = _consent_question(required=True)
    payload = AttemptSubmit(answers=[GivenAnswer(question_id=q['id'], selected=['1'])])
    result = await attempt_service.submit_attempt(_test_doc([q]), payload, None)
    assert result.total == 0


def test_public_consent_has_zero_points():
    """Публичный API не показывает вес даже у «старого» документа с points=5."""
    doc = {
        '_id': uuid.uuid4(),
        'title': 'Тест',
        'questions': [_consent_question(points=5)],
    }
    public = test_service.test_to_public(doc)
    assert public.questions[0].type == 'consent'
    assert public.questions[0].points == 0
    assert public.questions[0].answers == []


def test_normalize_forces_zero_points_and_drops_answers():
    q = _consent_question(points=5, answers=[
        {'id': str(uuid.uuid4()), 'text': 'не используется', 'is_correct': True},
    ])
    model = Question(**q)
    test_service._normalize_questions([model])
    assert model.points == 0
    assert model.answers == []
    assert model.pairs == []
