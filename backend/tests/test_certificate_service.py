"""Тесты сервиса сертификатов: значения полей, автоподбор шрифта, рендер PNG."""
import base64
import io
import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from PIL import Image, ImageDraw

from services import certificate_service as cs
from services import media_service
from tests.conftest import make_question, make_test_doc


def _template_doc(owner_id: uuid.UUID, *, fields: list[dict] | None = None) -> dict:
    now = datetime.now(timezone.utc)
    return {
        '_id': uuid.uuid4(),
        'name': 'Шаблон',
        'owner_id': owner_id,
        'background_media_id': None,
        'width': 800,
        'height': 600,
        'fields': fields if fields is not None else [_field()],
        'created_at': now,
        'updated_at': now,
    }


def _field(**over) -> dict:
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


def _attempt_doc(test_doc: dict, fio: str = 'Иванов Иван Иванович') -> dict:
    q = test_doc['questions'][0]
    return {
        '_id': uuid.uuid4(),
        'test_id': test_doc['_id'],
        'test_title': test_doc['title'],
        'participant': None,
        'score': 1,
        'total': 1,
        'percent': 100.0,
        'results': [
            {'question_id': q['id'], 'given_texts': [fio], 'points': 0},
        ],
        'created_at': datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc),
    }


# ---------- значения полей ----------

def test_fio_value_from_snapshot():
    q = make_question('fio', points=0, answers=[])
    test_doc = make_test_doc(author_id=uuid.uuid4(), questions=[q])
    attempt = _attempt_doc(test_doc, 'Петров Пётр Петрович')
    assert cs._fio_value(test_doc, attempt) == 'Петров Пётр Петрович'


def test_fio_value_legacy_participant_fallback():
    test_doc = make_test_doc(author_id=uuid.uuid4(), questions=[])
    attempt = {
        'participant': {
            'last_name': 'Сидоров',
            'first_name': 'Сидор',
            'middle_name': None,
        },
        'results': [],
    }
    assert cs._fio_value(test_doc, attempt) == 'Сидоров Сидор'


def test_result_value_scored_and_unscored():
    assert cs._result_value({'score': 4, 'total': 5, 'percent': 80.0}) == '4 из 5 (80%)'
    # Тест без зачётных вопросов: сертификат всё равно выдаётся.
    assert cs._result_value({'score': 0, 'total': 0, 'percent': 0.0}) == 'Участник'


def test_date_value_uses_project_timezone():
    attempt = {'created_at': datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)}
    # UTC+5: вечер 30 ноября по UTC — уже 1 декабря в ХМАО.
    assert cs._date_value(attempt) == '01.12.2026'


# ---------- автоподбор шрифта ----------

def test_fit_lines_wraps_long_fio_within_bounds():
    draw = ImageDraw.Draw(Image.new('RGB', (800, 600), 'white'))
    text = (
        'Константинопольский Константин Константинович '
        'Александро-Невский-Старший'
    )
    font, lines = cs._fit_lines(draw, text, _field(max_width=500, max_lines=2))
    assert 1 <= len(lines) <= 2
    assert font.size >= cs.MIN_FONT_SIZE
    assert all(cs._text_width(draw, line, font) <= 500 for line in lines)


def test_fit_lines_ellipsizes_when_too_narrow():
    draw = ImageDraw.Draw(Image.new('RGB', (800, 600), 'white'))
    text = 'Оченьдлинноесловобезпробелов' * 5
    font, lines = cs._fit_lines(
        draw, text, _field(max_width=40, max_lines=1, wrap=False)
    )
    assert len(lines) == 1
    assert lines[0].endswith('…')
    assert cs._text_width(draw, lines[0], font) <= 40


# ---------- рендер ----------

async def test_render_for_submit_returns_png_data_url(fake_db):
    owner = uuid.uuid4()
    template = _template_doc(owner)
    fake_db['certificates']._docs.append(template)

    q = make_question('fio', points=0, answers=[])
    test_doc = make_test_doc(author_id=owner, title='Тест', questions=[q])
    test_doc['certificate_template_id'] = template['_id']

    data_url = await cs.render_for_submit(test_doc, _attempt_doc(test_doc))
    assert data_url is not None
    assert data_url.startswith('data:image/png;base64,')
    png = base64.b64decode(data_url.split(',', 1)[1])
    assert png.startswith(b'\x89PNG\r\n\x1a\n')


async def test_render_for_submit_without_template_is_none(fake_db):
    test_doc = make_test_doc(author_id=uuid.uuid4(), questions=[])
    attempt = {'_id': uuid.uuid4(), 'test_id': test_doc['_id']}
    assert await cs.render_for_submit(test_doc, attempt) is None


async def test_render_uses_background_image(fake_db, tmp_path):
    """Фон берётся с диска и подгоняется под холст шаблона."""
    source = io.BytesIO()
    Image.new('RGB', (800, 600), (255, 0, 0)).save(source, format='PNG')
    media = await media_service.store_media(source.getvalue(), 'bg.png')

    template = _template_doc(uuid.uuid4())
    template['background_media_id'] = media['_id']
    fake_db['certificates']._docs.append(template)

    q = make_question('fio', points=0, answers=[])
    test_doc = make_test_doc(author_id=uuid.uuid4(), questions=[q])
    test_doc['certificate_template_id'] = template['_id']

    data_url = await cs.render_for_submit(test_doc, _attempt_doc(test_doc))
    png = base64.b64decode(data_url.split(',', 1)[1])
    with Image.open(io.BytesIO(png)) as img:
        assert img.size == (800, 600)
        assert img.convert('RGB').getpixel((5, 5)) == (255, 0, 0)


async def test_render_attempt_certificate_idor_other_test(fake_db):
    """Попытка другого теста не должна отдаваться через этот test_id."""
    owner = uuid.uuid4()
    template = _template_doc(owner)
    fake_db['certificates']._docs.append(template)

    q = make_question('fio', points=0, answers=[])
    test_a = make_test_doc(author_id=owner, questions=[q])
    test_a['certificate_template_id'] = template['_id']
    test_b = make_test_doc(author_id=owner, questions=[q])
    test_b['certificate_template_id'] = template['_id']

    attempt = _attempt_doc(test_b)
    fake_db['attempts']._docs.append(attempt)

    with pytest.raises(HTTPException) as e:
        await cs.render_attempt_certificate(test_a, attempt['_id'])
    assert e.value.status_code == 404


async def test_render_attempt_certificate_without_template_404(fake_db):
    test_doc = make_test_doc(author_id=uuid.uuid4(), questions=[])
    with pytest.raises(HTTPException) as e:
        await cs.render_attempt_certificate(test_doc, uuid.uuid4())
    assert e.value.status_code == 404
