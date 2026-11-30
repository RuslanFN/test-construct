"""Интеграционные тесты /api/public: тест по токену, прохождение, капча, согласие."""
import uuid

from tests.conftest import make_question, make_test_doc


def _published_test_with_one_question(fake_db, token='publictok'):
    correct_id = str(uuid.uuid4())
    wrong_id = str(uuid.uuid4())
    q = make_question('one', answers=[
        {'id': correct_id, 'text': 'Верно', 'is_correct': True},
        {'id': wrong_id, 'text': 'Неверно', 'is_correct': False},
    ])
    doc = make_test_doc(
        author_id=uuid.uuid4(), status='published', public_token=token, questions=[q]
    )
    fake_db['tests']._docs.append(doc)
    return doc, q, correct_id, wrong_id


def _published_test_with_consent(fake_db, token='publictok', required=True):
    q = make_question(
        'consent',
        text='Согласие на обработку ПДн',
        required=required,
        points=0,
        answers=[],
    )
    doc = make_test_doc(
        author_id=uuid.uuid4(), status='published', public_token=token, questions=[q]
    )
    fake_db['tests']._docs.append(doc)
    return doc, q


_WORDS = {
    'ноль': 0, 'один': 1, 'два': 2, 'три': 3, 'четыре': 4, 'пять': 5, 'шесть': 6,
    'семь': 7, 'восемь': 8, 'девять': 9, 'десять': 10, 'одиннадцать': 11,
    'двенадцать': 12, 'тринадцать': 13, 'четырнадцать': 14, 'пятнадцать': 15,
    'шестнадцать': 16, 'семнадцать': 17, 'восемнадцать': 18, 'девятнадцать': 19,
    'двадцать': 20,
}


def _captcha(api_client, honeypot=None):
    """Получить задачу капчи и вернуть готовые поля captcha_token/captcha_answer.

    Вопрос приходит словами («семь плюс три»), ответ — цифрами.
    Отправка теста на публичном эндпоинте требует капчу на КАЖДЫЙ запрос,
    поэтому перед каждым submit берём свежую задачу и решаем её.
    """
    resp = api_client.get('/api/auth/captcha')
    assert resp.status_code == 200, resp.text
    data = resp.json()
    a, _, b = data['question'].partition(' плюс ')
    out = {
        'captcha_token': data['token'],
        'captcha_answer': str(_WORDS[a] + _WORDS[b]),
    }
    if honeypot is not None:
        out['captcha_honeypot'] = honeypot
    return out


# ---------- получение теста ----------

def test_get_public_test_hides_answers(api_client, fake_db):
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    resp = api_client.get('/api/public/tests/publictok')
    assert resp.status_code == 200
    body = resp.json()
    assert body['title'] == doc['title']
    # нет поля is_correct
    assert 'is_correct' not in body['questions'][0]['answers'][0]


def test_get_public_test_unknown_404(api_client, fake_db):
    resp = api_client.get('/api/public/tests/nonexistent')
    assert resp.status_code == 404


def test_get_public_draft_404(api_client, fake_db):
    fake_db['tests']._docs.append(
        make_test_doc(author_id=uuid.uuid4(), status='draft', public_token='drafttok')
    )
    resp = api_client.get('/api/public/tests/drafttok')
    assert resp.status_code == 404


# ---------- прохождение ----------

def test_submit_correct(api_client, fake_db):
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': [correct]}],
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body['score'] == 1
    assert body['percent'] == 100.0
    assert len(fake_db['attempts']._docs) == 1


def test_submit_incorrect(api_client, fake_db):
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': [wrong]}],
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200
    assert resp.json()['score'] == 0


def test_submit_without_participant_saves_attempt(api_client, fake_db):
    """Блок участника убран: отправка без participant принимается."""
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': [correct]}],
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200, resp.text
    saved = fake_db['attempts']._docs[0]
    assert saved['participant'] is None
    # согласия в тесте нет — не выдумываем его
    assert saved['pd_consent']['granted'] is False


def test_submit_with_legacy_participant_still_accepted(api_client, fake_db):
    """Старый клиент может прислать participant — читаем и сохраняем."""
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'participant': {
                'last_name': 'Иванов',
                'first_name': 'Иван',
                'middle_name': None,
                'certificate_number': '1234567890',
            },
            'answers': [{'question_id': q['id'], 'selected': [correct]}],
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200, resp.text
    saved = fake_db['attempts']._docs[0]
    assert saved['participant']['last_name'] == 'Иванов'
    assert saved['participant']['certificate_number'] == '1234567890'


def test_submit_invalid_participant_422(api_client, fake_db):
    """Если participant передан, его поля по-прежнему валидируются."""
    _published_test_with_one_question(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'participant': {
                'last_name': 'Иванов',
                'first_name': 'Иван',
                'certificate_number': '123',
            },
            'answers': [],
        },
    )
    assert resp.status_code == 422


def test_submit_requires_captcha(api_client, fake_db):
    """Без капчи отправка отклоняется с машиночитаемым кодом."""
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': [correct]}],
        },
    )
    assert resp.status_code == 400
    assert resp.json()['detail']['code'] == 'captcha_required'
    # попытка не сохранена
    assert len(fake_db['attempts']._docs) == 0


def test_submit_wrong_captcha_rejected(api_client, fake_db):
    """Неверный ответ капчи — 400, попытка не сохраняется."""
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    campos = _captcha(api_client)
    campos['captcha_answer'] = '999999'
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': [correct]}],
            **campos,
        },
    )
    assert resp.status_code == 400
    assert resp.json()['detail']['code'] == 'captcha_required'


def test_submit_captcha_answer_as_number(api_client, fake_db):
    """Поле type="number" присылает число — схема должна его принять (не 422)."""
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    campos = _captcha(api_client)
    campos['captcha_answer'] = int(campos['captcha_answer'])  # число, не строка
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': [correct]}],
            **campos,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()['score'] == 1


def test_submit_honeypot_filled_rejected(api_client, fake_db):
    """Заполненное скрытое поле-ловушка — 400, попытка не сохраняется."""
    doc, q, correct, wrong = _published_test_with_one_question(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': [correct]}],
            **_captcha(api_client, honeypot='bot@spam.example'),
        },
    )
    assert resp.status_code == 400
    assert resp.json()['detail']['code'] == 'captcha_required'
    assert len(fake_db['attempts']._docs) == 0


def test_submit_to_draft_404(api_client, fake_db):
    fake_db['tests']._docs.append(
        make_test_doc(author_id=uuid.uuid4(), status='draft', public_token='drafttok')
    )
    resp = api_client.post(
        '/api/public/tests/drafttok/submit',
        json={'answers': []},
    )
    assert resp.status_code == 404


# ---------- согласие как вопрос ----------

def test_submit_consent_question_records_audit(api_client, fake_db):
    """Галочка согласия пишется в попытку вместе с текстом, IP и user-agent."""
    doc, q = _published_test_with_consent(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': ['1']}],
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()['total'] == 0  # согласие не входит в зачёт

    consent = fake_db['attempts']._docs[0]['pd_consent']
    assert consent['granted'] is True
    assert consent['granted_at'] is not None
    assert consent['version'] == '1.0'
    assert consent['text'] == 'Согласие на обработку ПДн'
    assert str(consent['question_id']) == q['id']
    assert consent['ip']
    assert consent['user_agent']


def test_submit_required_consent_unchecked_400(api_client, fake_db):
    doc, q = _published_test_with_consent(fake_db, required=True)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [{'question_id': q['id'], 'selected': []}],
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 400
    assert 'обязательные' in resp.json()['detail']
    assert len(fake_db['attempts']._docs) == 0


def test_submit_optional_consent_unchecked_ok(api_client, fake_db):
    """Необязательное согласие: отправка проходит, аудит фиксирует отказ."""
    doc, q = _published_test_with_consent(fake_db, required=False)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={'answers': [], **_captcha(api_client)},
    )
    assert resp.status_code == 200, resp.text
    consent = fake_db['attempts']._docs[0]['pd_consent']
    assert consent['granted'] is False
    assert consent['granted_at'] is None


def test_public_field_types_return_options_and_accept_values(api_client, fake_db):
    """select/municipality отдают options, значения сохраняются без оценки."""
    select = make_question('select', points=0, answers=[
        {'id': str(uuid.uuid4()), 'text': 'Первый', 'is_correct': False},
        {'id': str(uuid.uuid4()), 'text': 'Второй', 'is_correct': False},
    ])
    municipality = make_question('municipality', points=0, answers=[])
    fake_db['tests']._docs.append(make_test_doc(
        author_id=uuid.uuid4(), status='published', public_token='publictok',
        questions=[select, municipality],
    ))

    got = api_client.get('/api/public/tests/publictok')
    assert got.status_code == 200
    questions = {q['id']: q for q in got.json()['questions']}
    assert questions[select['id']]['options'] == ['Первый', 'Второй']
    assert len(questions[municipality['id']]['options']) == 22
    assert questions[select['id']]['points'] == 0

    value = 'г. Нижневартовск'
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [
                {'question_id': select['id'], 'selected': ['Второй']},
                {'question_id': municipality['id'], 'selected': [value]},
            ],
            'pd_consent': True,
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()['total'] == 0
    saved = fake_db['attempts']._docs[0]['results']
    by_id = {str(r['question_id']): r for r in saved}
    assert by_id[select['id']]['given_texts'] == ['Второй']
    assert by_id[municipality['id']]['given_texts'] == [value]


# ---------- автоматическое согласие при полях ПДн ----------

def _published_test_with_fio(fake_db, token='publictok'):
    q = make_question('fio', text='ФИО', required=True, points=0, answers=[])
    doc = make_test_doc(
        author_id=uuid.uuid4(), status='published', public_token=token, questions=[q]
    )
    fake_db['tests']._docs.append(doc)
    return doc, q


def test_public_test_marks_consent_required_for_data_fields(api_client, fake_db):
    _published_test_with_fio(fake_db)
    body = api_client.get('/api/public/tests/publictok').json()
    assert body['pd_consent_required'] is True
    assert body['questions'][0]['is_data_field'] is True


def test_submit_data_fields_without_consent_400(api_client, fake_db):
    doc, q = _published_test_with_fio(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [
                {'question_id': q['id'], 'selected': ['Иванов', 'Иван', 'Иванович']},
            ],
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 400
    assert 'согласие' in resp.json()['detail'].lower()
    assert len(fake_db['attempts']._docs) == 0


def test_submit_data_fields_with_consent_records_audit(api_client, fake_db):
    doc, q = _published_test_with_fio(fake_db)
    resp = api_client.post(
        '/api/public/tests/publictok/submit',
        json={
            'answers': [
                {'question_id': q['id'], 'selected': ['Иванов', 'Иван', 'Иванович']},
            ],
            'pd_consent': True,
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200, resp.text
    consent = fake_db['attempts']._docs[0]['pd_consent']
    assert consent['granted'] is True
    assert consent['granted_at'] is not None
    assert consent['question_id'] is None
    assert consent['text']
    assert consent['ip']
    assert consent['user_agent']
