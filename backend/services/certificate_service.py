"""Шаблоны сертификатов и серверный рендер PNG.

Сертификат не хранится на диске и не имеет публичной ссылки: PNG собирается
на сервере из шаблона и данных попытки. Участник получает его **один раз** в
ответе `submit`, методист может перевыпустить его под авторизацией. Поэтому
подменить ФИО/результат в DevTools или открыть чужой сертификат по URL нельзя.
"""
import asyncio
import base64
import io
import logging
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, status
from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from constants import PROJECT_TIMEZONE
from db import get_db
from models.certificate import CertificateField, CertificateFieldKey, CertificateTemplate
from models.question_type import QuestionType
from schemas.certificate import (
    CertificateFieldIn,
    CertificateTemplateCreate,
    CertificateTemplateDetail,
    CertificateTemplateSummary,
)
from services.audit import audit
from services.media_service import delete_media_files, get_media, save_path
from services.permissions import is_admin

log = logging.getLogger(__name__)

DEFAULT_WIDTH = 1600
DEFAULT_HEIGHT = 1131
MIN_FONT_SIZE = 8
MAX_LINES = 6

_FONT_DIR = Path(__file__).resolve().parent.parent / 'assets' / 'fonts'
_FONT_REGULAR = _FONT_DIR / 'DejaVuSans.ttf'
_FONT_BOLD = _FONT_DIR / 'DejaVuSans-Bold.ttf'


# ---------------------------------------------------------------------------
# CRUD шаблонов
# ---------------------------------------------------------------------------

def _ownership_filter(user: dict) -> dict:
    """Админ видит любые шаблоны, методист — только свои."""
    if is_admin(user):
        return {}
    return {'owner_id': user['_id']}


def _background_url(media_id) -> str | None:
    return f'/api/media/{media_id}' if media_id else None


def _build_doc(
    template_id: uuid.UUID,
    payload: CertificateTemplateCreate,
    owner_id: uuid.UUID,
    created_at: datetime,
    now: datetime,
) -> dict:
    """Собирает документ Mongo из проверенного запроса."""
    template = CertificateTemplate(
        id=template_id,
        name=payload.name,
        owner_id=owner_id,
        background_media_id=payload.background_media_id,
        width=payload.width,
        height=payload.height,
        fields=[
            CertificateField(
                key=f.key,
                text=f.text,
                x=f.x,
                y=f.y,
                font_size=f.font_size,
                color=f.color,
                align=f.align,
                max_width=f.max_width,
                # Без переноса вторая строка не нужна — храним 1, чтобы превью
                # и сервер одинаково понимали шаблон.
                max_lines=f.max_lines if f.wrap else 1,
                wrap=f.wrap,
                bold=f.bold,
            )
            for f in payload.fields
        ],
        created_at=created_at,
        updated_at=now,
    )
    doc = template.model_dump()
    doc['_id'] = doc.pop('id')
    for field in doc['fields']:
        key = field['key']
        field['key'] = key.value if hasattr(key, 'value') else key
    return doc


def template_to_summary(doc: dict) -> CertificateTemplateSummary:
    media_id = doc.get('background_media_id')
    return CertificateTemplateSummary(
        id=str(doc['_id']),
        name=doc.get('name', ''),
        background_media_id=str(media_id) if media_id else None,
        background_url=_background_url(media_id),
        width=int(doc.get('width') or DEFAULT_WIDTH),
        height=int(doc.get('height') or DEFAULT_HEIGHT),
        fields_count=len(doc.get('fields') or []),
        updated_at=doc.get('updated_at') or doc.get('created_at'),
    )


def template_to_detail(doc: dict) -> CertificateTemplateDetail:
    media_id = doc.get('background_media_id')
    return CertificateTemplateDetail(
        id=str(doc['_id']),
        name=doc.get('name', ''),
        background_media_id=str(media_id) if media_id else None,
        background_url=_background_url(media_id),
        width=int(doc.get('width') or DEFAULT_WIDTH),
        height=int(doc.get('height') or DEFAULT_HEIGHT),
        fields=[CertificateFieldIn(**field) for field in doc.get('fields') or []],
        created_at=doc.get('created_at'),
        updated_at=doc.get('updated_at') or doc.get('created_at'),
    )


async def list_templates(user: dict) -> list[CertificateTemplateSummary]:
    cursor = get_db()['certificates'].find(_ownership_filter(user)).sort('updated_at', -1)
    result: list[CertificateTemplateSummary] = []
    async for doc in cursor:
        result.append(template_to_summary(doc))
    return result


async def get_owned_template(template_id: uuid.UUID, user: dict) -> dict:
    doc = await get_db()['certificates'].find_one(
        {'_id': template_id, **_ownership_filter(user)}
    )
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Шаблон сертификата не найден')
    return doc


async def _check_background(media_id: uuid.UUID | None, user: dict) -> None:
    """Фон можно взять только из своего файла.

    Иначе методист подставил бы чужой `media_id`, а при удалении шаблона сервис
    удалил бы чужой файл (очистка идёт по id, без проверки владельца).
    """
    if media_id is None:
        return
    media = await get_media(media_id)
    if media is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Файл фона не найден')
    if is_admin(user):
        return
    owner = media.get('uploaded_by')
    if owner is None or owner != user['_id']:
        raise HTTPException(status.HTTP_403_FORBIDDEN, 'Нет доступа к этому файлу')


async def _delete_background_if_unused(
    media_id: uuid.UUID | None,
    *,
    exclude_template_id: uuid.UUID | None = None,
) -> None:
    """Удаляет фон шаблона, если он больше нигде не используется."""
    if media_id is None:
        return
    db = get_db()
    if await db['tests'].find_one({'questions.image_ids': media_id}):
        return
    query: dict = {'background_media_id': media_id}
    if exclude_template_id is not None:
        query['_id'] = {'$ne': exclude_template_id}
    if await db['certificates'].find_one(query):
        return
    await delete_media_files([media_id])


async def create_template(payload: CertificateTemplateCreate, owner: dict) -> dict:
    await _check_background(payload.background_media_id, owner)
    now = datetime.now(timezone.utc)
    doc = _build_doc(uuid.uuid4(), payload, owner['_id'], now, now)
    await get_db()['certificates'].insert_one(doc)
    audit(
        'certificate.created',
        actor=owner,
        template_id=str(doc['_id']),
        name=doc.get('name'),
    )
    return doc


async def update_template(
    template_id: uuid.UUID,
    payload: CertificateTemplateCreate,
    user: dict,
) -> dict:
    existing = await get_owned_template(template_id, user)
    await _check_background(payload.background_media_id, user)

    doc = _build_doc(
        template_id,
        payload,
        existing['owner_id'],
        existing.get('created_at') or datetime.now(timezone.utc),
        datetime.now(timezone.utc),
    )
    await get_db()['certificates'].replace_one({'_id': template_id}, doc)

    old_background = existing.get('background_media_id')
    if old_background and old_background != payload.background_media_id:
        await _delete_background_if_unused(old_background, exclude_template_id=template_id)

    audit(
        'certificate.updated',
        actor=user,
        template_id=str(template_id),
        name=doc.get('name'),
    )
    return doc


async def delete_template(template_id: uuid.UUID, user: dict) -> None:
    existing = await get_owned_template(template_id, user)
    db = get_db()

    # Сначала отвязываем шаблон от тестов: удаление шаблона не должно удалять
    # тест, но и ссылка на несуществующий шаблон не должна оставаться.
    await db['tests'].update_many(
        {'certificate_template_id': template_id},
        {'$set': {'certificate_template_id': None}},
    )
    await db['certificates'].delete_one({'_id': template_id})
    await _delete_background_if_unused(existing.get('background_media_id'))

    audit(
        'certificate.deleted',
        actor=user,
        template_id=str(template_id),
        name=existing.get('name'),
    )


# ---------------------------------------------------------------------------
# Рендер PNG
# ---------------------------------------------------------------------------

@lru_cache(maxsize=128)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = _FONT_BOLD if bold and _FONT_BOLD.exists() else _FONT_REGULAR
    return ImageFont.truetype(str(path), size)


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> float:
    return draw.textlength(text, font=font)


def _split_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    """Переносит текст по словам; слишком длинное слово режет по символам."""
    lines: list[str] = []
    for paragraph in str(text).split('\n'):
        words = paragraph.split(' ')
        line = ''
        for word in words:
            candidate = word if not line else f'{line} {word}'
            if _text_width(draw, candidate, font) <= max_width:
                line = candidate
                continue
            if line:
                lines.append(line)
                line = ''
            if _text_width(draw, word, font) <= max_width:
                line = word
                continue
            piece = ''
            for char in word:
                if _text_width(draw, piece + char, font) <= max_width:
                    piece += char
                else:
                    if piece:
                        lines.append(piece)
                    piece = char
            line = piece
        lines.append(line)
    return lines


def _ellipsize(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> str:
    """Обрезает строку с многоточием, если она шире поля."""
    if _text_width(draw, text, font) <= max_width:
        return text
    suffix = '…'
    while text and _text_width(draw, text + suffix, font) > max_width:
        text = text[:-1]
    return text + suffix


def _fit_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    field: dict,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Подбирает максимальный размер шрифта, при котором текст влезает в поле.

    Бинарный поиск: ширина строки монотонно убывает с размером шрифта. Если не
    влезает даже минимальный — обрезаем с многоточием (для ФИО при запасе в две
    строки этого практически не случается).
    """
    base = max(MIN_FONT_SIZE, int(field.get('font_size') or 48))
    max_width = max(10, int(field.get('max_width') or 600))
    max_lines = max(1, min(MAX_LINES, int(field.get('max_lines') or 1)))
    wrap = bool(field.get('wrap'))
    bold = bool(field.get('bold'))

    def layout(size: int) -> tuple[ImageFont.FreeTypeFont, list[str]]:
        font = _font(size, bold)
        lines = _split_to_width(draw, text, font, max_width) if wrap else [text]
        return font, lines

    def fits(lines: list[str], font: ImageFont.FreeTypeFont) -> bool:
        return len(lines) <= max_lines and all(
            _text_width(draw, line, font) <= max_width for line in lines
        )

    best: tuple[ImageFont.FreeTypeFont, list[str]] | None = None
    lo, hi = MIN_FONT_SIZE, base
    while lo <= hi:
        mid = (lo + hi) // 2
        font, lines = layout(mid)
        if fits(lines, font):
            best = (font, lines)
            lo = mid + 1
        else:
            hi = mid - 1
    if best is not None:
        return best

    font, lines = layout(MIN_FONT_SIZE)
    truncated = len(lines) > max_lines
    lines = lines[:max_lines]
    result = [_ellipsize(draw, line, font, max_width) for line in lines]
    if truncated and result:
        # Показываем, что текст обрезан, а не потерялся молча.
        result[-1] = _ellipsize(draw, result[-1] + '…', font, max_width)
    return font, result


def _color(value: str) -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(value or '#1f2937')[:3]
    except ValueError:
        return (31, 41, 55)


def _draw_field(draw: ImageDraw.ImageDraw, field: dict, text: str) -> None:
    if not text:
        return
    font, lines = _fit_lines(draw, text, field)
    anchor = {'left': 'la', 'center': 'ma', 'right': 'ra'}.get(
        field.get('align') or 'left', 'la'
    )
    x = int(field.get('x') or 0)
    y = int(field.get('y') or 0)
    ascent, descent = font.getmetrics()
    line_height = ascent + descent
    for index, line in enumerate(lines):
        draw.text(
            (x, y + index * line_height),
            line,
            font=font,
            fill=_color(field.get('color') or '#1f2937'),
            anchor=anchor,
        )


def _field_text(field: dict, values: dict[str, str]) -> str:
    key = field.get('key')
    key_value = key.value if hasattr(key, 'value') else key
    if key_value == CertificateFieldKey.FREE.value:
        return str(field.get('text') or '')
    return str(values.get(key_value) or '')


def _fio_value(test_doc: dict, attempt_doc: dict) -> str:
    """ФИО из ответа на вопрос `fio`; для старых попыток — из `participant`."""
    types = {
        str(q.get('id')): q.get('type')
        for q in test_doc.get('questions', [])
    }
    for result in attempt_doc.get('results', []):
        if types.get(str(result.get('question_id'))) != QuestionType.FIO.value:
            continue
        for value in result.get('given_texts') or []:
            text = str(value).strip()
            if text:
                return text
    participant = attempt_doc.get('participant') or {}
    parts = [
        str(participant.get(key) or '').strip()
        for key in ('last_name', 'first_name', 'middle_name')
    ]
    return ' '.join(part for part in parts if part)


def _result_value(attempt_doc: dict) -> str:
    total = int(attempt_doc.get('total') or 0)
    if total <= 0:
        return 'Участник'
    score = int(attempt_doc.get('score') or 0)
    percent = int(round(float(attempt_doc.get('percent') or 0)))
    return f'{score} из {total} ({percent}%)'


def _date_value(attempt_doc: dict) -> str:
    value = attempt_doc.get('created_at')
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return ''
    if not isinstance(value, datetime):
        return ''
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(PROJECT_TIMEZONE).strftime('%d.%m.%Y')


def _attempt_values(test_doc: dict, attempt_doc: dict) -> dict[str, str]:
    return {
        CertificateFieldKey.FIO.value: _fio_value(test_doc, attempt_doc),
        CertificateFieldKey.RESULT.value: _result_value(attempt_doc),
        CertificateFieldKey.DATE.value: _date_value(attempt_doc),
        CertificateFieldKey.TEST_TITLE.value: str(test_doc.get('title') or ''),
    }


def _canvas_size(template_doc: dict) -> tuple[int, int]:
    width = int(template_doc.get('width') or DEFAULT_WIDTH)
    height = int(template_doc.get('height') or DEFAULT_HEIGHT)
    return max(200, min(4000, width)), max(200, min(4000, height))


def _to_rgb(image: Image.Image) -> Image.Image:
    """Прозрачный PNG кладём на белый фон, а не на чёрный."""
    if image.mode in ('RGBA', 'LA', 'P'):
        rgba = image.convert('RGBA')
        canvas = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        return canvas.convert('RGB')
    return image.convert('RGB')


def _load_background_sync(stored_name: str, width: int, height: int) -> Image.Image:
    """Чтение, декодирование и ресайз фона — выполняется в рабочем потоке.

    Всё это блокирующие операции (диск + CPU): `ImageOps.fit` фото 3000×2000
    занимает десятки миллисекунд и на event loop подвесил бы обслуживание
    остальных запросов. Поэтому вызывающий код оборачивает это в
    `asyncio.to_thread`. Для фона достаточно BILINEAR — он в разы быстрее
    LANCZOS при визуально неотличимом результате под текстом.
    """
    data = save_path(stored_name).read_bytes()
    with Image.open(io.BytesIO(data)) as source:
        rgb = _to_rgb(source)
    return ImageOps.fit(rgb, (width, height), method=Image.Resampling.BILINEAR)


async def _load_background(template_doc: dict) -> Image.Image:
    width, height = _canvas_size(template_doc)
    media_id = template_doc.get('background_media_id')
    if media_id:
        media = await get_media(media_id)
        if media is not None and media.get('stored_name'):
            try:
                return await asyncio.to_thread(
                    _load_background_sync, media['stored_name'], width, height
                )
            except (OSError, UnidentifiedImageError, KeyError) as err:
                log.warning('Не удалось прочитать фон сертификата %s: %s', media_id, err)
    return Image.new('RGB', (width, height), (255, 255, 255))


def _render_canvas(background: Image.Image, fields: list[dict], values: dict[str, str]) -> bytes:
    image = background
    draw = ImageDraw.Draw(image)
    for field in fields or []:
        text = _field_text(field, values)
        if not text:
            continue
        _draw_field(draw, field, text)
    buffer = io.BytesIO()
    image.save(buffer, format='PNG', compress_level=6)
    return buffer.getvalue()


def _as_uuid(value) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    if isinstance(value, str):
        try:
            return uuid.UUID(value)
        except ValueError:
            return None
    return None


async def _render_docs(test_doc: dict, attempt_doc: dict) -> bytes:
    template_id = _as_uuid(test_doc.get('certificate_template_id'))
    if template_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Для теста не настроен сертификат')
    template = await get_db()['certificates'].find_one({'_id': template_id})
    if template is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Шаблон сертификата не найден')

    background = await _load_background(template)
    values = _attempt_values(test_doc, attempt_doc)
    return await asyncio.to_thread(
        _render_canvas, background, template.get('fields') or [], values
    )


async def render_attempt_certificate(test_doc: dict, attempt_id: uuid.UUID) -> bytes:
    """PNG сертификата для методиста (тест уже проверен на доступ)."""
    if not test_doc.get('certificate_template_id'):
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Для теста не настроен сертификат')
    # IDOR: попытка обязательно должна принадлежать этому тесту, иначе по чужому
    # attempt_id можно было бы получить сертификат другого теста.
    attempt = await get_db()['attempts'].find_one(
        {'_id': attempt_id, 'test_id': test_doc['_id']}
    )
    if attempt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Попытка не найдена')
    return await _render_docs(test_doc, attempt)


def png_data_url(png: bytes) -> str:
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')


async def render_for_submit(test_doc: dict, attempt_doc: dict) -> str | None:
    """Сертификат для ответа участнику: ровно один раз, без сохранения файла.

    Ошибка рендера не должна ломать отправку попытки: данные уже сохранены,
    поэтому просто возвращаем `None` и пишем предупреждение в лог.
    """
    if not test_doc.get('certificate_template_id'):
        return None
    try:
        png = await _render_docs(test_doc, attempt_doc)
    except Exception as err:  # noqa: BLE001 — сбой Pillow/файла не должен терять попытку
        log.warning(
            'Не удалось сформировать сертификат для попытки %s: %s',
            attempt_doc.get('_id'),
            err,
        )
        return None
    return png_data_url(png)
