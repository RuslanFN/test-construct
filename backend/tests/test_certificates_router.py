"""Интеграционные тесты /api/certificates и перевыпуска сертификата."""
import base64
import uuid
from datetime import datetime, timezone

from tests.conftest import make_question, make_test_doc, make_user_doc

_WORDS = {
    'ноль': 0, 'один': 1, 'два': 2, 'три': 3, 'четыре': 4, 'пять': 5, 'шесть': 6,
    'семь': 7, 'восемь': 8, 'девять': 9, 'десять': 10, 'одиннадцать': 11,
    'двенадцать': 12, 'тринадцать': 13, 'четырнадцать': 14, 'пятнадцать': 15,
    'шестнадцать': 16, 'семнадцать': 17, 'восемнадцать': 18, 'девятнадцать': 19,
    'двадцать': 20,
}


def _captcha(api_client):
    resp = api_client.get('/api/auth/captcha')
    assert resp.status_code == 200, resp.text
    data = resp.json()
    a, _, b = data['question'].partition(' плюс ')
    return {
        'captcha_token': data['token'],
        'captcha_answer': str(_WORDS[a] + _WORDS[b]),
    }


def _field(**over):
    data = {
        'key': 'fio',
        'text': '',
        'x': 400,
        'y': 200,
        'font_size': 48,
        'color': '#000000',
        'align': 'center',
        'max_width': 600,
        'max_lines': 2,
        'wrap': True,
        'bold': False,
    }
    data.update(over)
    return data


def _template_payload(**over):
    data = {
        'name': 'Шаблон',
        'width': 800,
        'height': 600,
        'fields': [_field()],
    }
    data.update(over)
    return data


def _template_doc(owner_id: uuid.UUID, **over) -> dict:
    now = datetime.now(timezone.utc)
    data = {
        '_id': uuid.uuid4(),
        'name': 'Шаблон',
        'owner_id': owner_id,
        'background_media_id': None,
        'width': 800,
        'height': 600,
        'fields': [_field()],
        'created_at': now,
        'updated_at': now,
    }
    data.update(over)
    return data


def _question_payload():
    return {
        'id': str(uuid.uuid4()),
        'type': 'one',
        'text': 'Вопрос?',
        'required': False,
        'points': 1,
        'answers': [
            {'id': str(uuid.uuid4()), 'text': 'Верно', 'is_correct': True},
            {'id': str(uuid.uuid4()), 'text': 'Неверно', 'is_correct': False},
        ],
        'pairs': [],
        'image_ids': [],
        'order': 0,
    }


def _test_payload(**over):
    data = {
        'title': 'Тест',
        'description': None,
        'status': 'draft',
        'questions': [_question_payload()],
    }
    data.update(over)
    return data


# ---------- доступ ----------

def test_certificates_require_auth(api_client):
    assert api_client.get('/api/certificates').status_code == 401
    assert api_client.post('/api/certificates', json=_template_payload()).status_code == 401


# ---------- CRUD ----------

def test_create_list_get_template(api_client, metodist_doc, auth_headers):
    resp = api_client.post(
        '/api/certificates', json=_template_payload(), headers=auth_headers(metodist_doc)
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body['name'] == 'Шаблон'
    assert body['fields'][0]['key'] == 'fio'

    listed = api_client.get('/api/certificates', headers=auth_headers(metodist_doc)).json()
    assert [t['id'] for t in listed] == [body['id']]

    detail = api_client.get(
        f"/api/certificates/{body['id']}", headers=auth_headers(metodist_doc)
    ).json()
    assert detail['width'] == 800
    assert detail['fields'][0]['max_width'] == 600


def test_update_template(api_client, metodist_doc, auth_headers):
    created = api_client.post(
        '/api/certificates', json=_template_payload(), headers=auth_headers(metodist_doc)
    ).json()
    resp = api_client.put(
        f"/api/certificates/{created['id']}",
        json=_template_payload(name='Новый шаблон'),
        headers=auth_headers(metodist_doc),
    )
    assert resp.status_code == 200
    assert resp.json()['name'] == 'Новый шаблон'


def test_foreign_template_hidden_from_metodist(api_client, fake_db, metodist_doc, admin_doc, auth_headers):
    other = make_user_doc(username='other')
    fake_db['users']._docs.append(other)

    created = api_client.post(
        '/api/certificates', json=_template_payload(), headers=auth_headers(metodist_doc)
    ).json()

    assert api_client.get(
        f"/api/certificates/{created['id']}", headers=auth_headers(other)
    ).status_code == 404
    assert api_client.delete(
        f"/api/certificates/{created['id']}", headers=auth_headers(other)
    ).status_code == 404
    # Админ видит чужой шаблон.
    assert api_client.get(
        f"/api/certificates/{created['id']}", headers=auth_headers(admin_doc)
    ).status_code == 200


def test_background_must_be_owned(api_client, fake_db, metodist_doc, auth_headers):
    other = make_user_doc(username='other')
    fake_db['users']._docs.append(other)
    media_id = uuid.uuid4()
    fake_db['media']._docs.append({
        '_id': media_id,
        'filename': 'bg.png',
        'stored_name': 'bg.png',
        'content_type': 'image/png',
        'size': 1,
        'width': 800,
        'height': 600,
        'uploaded_by': other['_id'],
        'created_at': datetime.now(timezone.utc),
    })

    resp = api_client.post(
        '/api/certificates',
        json=_template_payload(background_media_id=str(media_id)),
        headers=auth_headers(metodist_doc),
    )
    assert resp.status_code == 403


# ---------- связь с тестом ----------

def test_create_test_with_certificate(api_client, metodist_doc, auth_headers):
    template = api_client.post(
        '/api/certificates', json=_template_payload(), headers=auth_headers(metodist_doc)
    ).json()

    resp = api_client.post(
        '/api/tests',
        json=_test_payload(certificate_template_id=template['id']),
        headers=auth_headers(metodist_doc),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()['certificate_template_id'] == template['id']


def test_create_test_with_foreign_template_404(api_client, fake_db, metodist_doc, auth_headers):
    other = make_user_doc(username='other')
    fake_db['users']._docs.append(other)
    template = api_client.post(
        '/api/certificates', json=_template_payload(), headers=auth_headers(metodist_doc)
    ).json()

    resp = api_client.post(
        '/api/tests',
        json=_test_payload(certificate_template_id=template['id']),
        headers=auth_headers(other),
    )
    assert resp.status_code == 404


def test_delete_template_unlinks_test(api_client, metodist_doc, auth_headers):
    template = api_client.post(
        '/api/certificates', json=_template_payload(), headers=auth_headers(metodist_doc)
    ).json()
    test = api_client.post(
        '/api/tests',
        json=_test_payload(certificate_template_id=template['id']),
        headers=auth_headers(metodist_doc),
    ).json()

    assert api_client.delete(
        f"/api/certificates/{template['id']}", headers=auth_headers(metodist_doc)
    ).status_code == 204

    # Тест остаётся, но без сертификата.
    got = api_client.get(f"/api/tests/{test['id']}", headers=auth_headers(metodist_doc))
    assert got.status_code == 200
    assert got.json()['certificate_template_id'] is None


# ---------- выдача сертификата ----------

def test_submit_returns_certificate_once_and_reexport(api_client, fake_db, metodist_doc, auth_headers):
    template = _template_doc(metodist_doc['_id'])
    fake_db['certificates']._docs.append(template)

    q = make_question('fio', text='ФИО', required=True, points=0, answers=[])
    test_doc = make_test_doc(
        author_id=metodist_doc['_id'],
        status='published',
        public_token='certtok',
        questions=[q],
    )
    test_doc['certificate_template_id'] = template['_id']
    fake_db['tests']._docs.append(test_doc)

    resp = api_client.post(
        '/api/public/tests/certtok/submit',
        json={
            'answers': [
                {'question_id': q['id'], 'selected': ['Иванов', 'Иван', 'Иванович']},
            ],
            'pd_consent': True,
            **_captcha(api_client),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body['certificate'].startswith('data:image/png;base64,')
    png = base64.b64decode(body['certificate'].split(',', 1)[1])
    assert png.startswith(b'\x89PNG\r\n\x1a\n')

    # Сертификат не сохраняется на сервере: он есть только в ответе.
    assert 'certificate' not in fake_db['attempts']._docs[0]

    # Методист перевыпускает PNG по попытке.
    cert = api_client.get(
        f"/api/tests/{test_doc['_id']}/attempts/{body['id']}/certificate",
        headers=auth_headers(metodist_doc),
    )
    assert cert.status_code == 200
    assert cert.headers['content-type'] == 'image/png'
    assert cert.headers['cache-control'] == 'private, no-store'
    assert cert.content.startswith(b'\x89PNG\r\n\x1a\n')

    attempts = api_client.get(
        f"/api/tests/{test_doc['_id']}/attempts", headers=auth_headers(metodist_doc)
    ).json()
    assert attempts['certificate_enabled'] is True


def test_reexport_requires_auth(api_client, fake_db, metodist_doc):
    test_doc = make_test_doc(author_id=metodist_doc['_id'], questions=[])
    fake_db['tests']._docs.append(test_doc)
    resp = api_client.get(
        f"/api/tests/{test_doc['_id']}/attempts/{uuid.uuid4()}/certificate"
    )
    assert resp.status_code == 401


def test_reexport_idor_attempt_from_other_test(api_client, fake_db, metodist_doc, auth_headers):
    """По чужому attempt_id нельзя получить сертификат другого теста."""
    template = _template_doc(metodist_doc['_id'])
    fake_db['certificates']._docs.append(template)

    q = make_question('fio', points=0, answers=[])
    test_a = make_test_doc(author_id=metodist_doc['_id'], questions=[q])
    test_a['certificate_template_id'] = template['_id']
    test_b = make_test_doc(author_id=metodist_doc['_id'], questions=[q])
    test_b['certificate_template_id'] = template['_id']
    fake_db['tests']._docs.extend([test_a, test_b])

    attempt = {
        '_id': uuid.uuid4(),
        'test_id': test_b['_id'],
        'test_title': test_b['title'],
        'participant': None,
        'score': 0,
        'total': 0,
        'percent': 0.0,
        'results': [],
        'created_at': datetime.now(timezone.utc),
    }
    fake_db['attempts']._docs.append(attempt)

    resp = api_client.get(
        f"/api/tests/{test_a['_id']}/attempts/{attempt['_id']}/certificate",
        headers=auth_headers(metodist_doc),
    )
    assert resp.status_code == 404


def test_reexport_without_template_404(api_client, fake_db, metodist_doc, auth_headers):
    test_doc = make_test_doc(author_id=metodist_doc['_id'], questions=[])
    fake_db['tests']._docs.append(test_doc)
    resp = api_client.get(
        f"/api/tests/{test_doc['_id']}/attempts/{uuid.uuid4()}/certificate",
        headers=auth_headers(metodist_doc),
    )
    assert resp.status_code == 404
