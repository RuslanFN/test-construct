import io
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Font

import config
from constants import MUNICIPALITIES, PD_CONSENT_TEXT, PROJECT_TIMEZONE
from db import get_db
from models.attempt import Attempt, AttemptConsent, Participant, QuestionResult
from models.question_type import QuestionType
from schemas.attempt import (
    AttemptDetail,
    AttemptResult,
    AttemptSubmit,
    AttemptSummary,
    GivenAnswer,
    ParticipantOut,
    QuestionDetail,
    QuestionResultOut,
    TestAttemptsOut,
)
from services.question_rules import is_data_field, question_points
from services.certificate_service import render_for_submit

_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
# Ограничения свободного ввода: не даём записать в попытку мегабайты текста.
_FIO_PART_MAX = 30
_FREE_TEXT_MAX = 2000
_CERTIFICATE_RE = re.compile(r'86\d{8}')


def _participant_out(p: dict | None) -> ParticipantOut | None:
    if not p:
        return None
    return ParticipantOut(
        last_name=p.get('last_name', ''),
        first_name=p.get('first_name', ''),
        middle_name=p.get('middle_name'),
        certificate_number=p.get('certificate_number', ''),
    )


def _respondent_label(doc: dict, test_doc: dict) -> str | None:
    """Подпись попытки без `participant`: ответы на вопросы-поля теста.

    Согласие в подпись не попадает. Приоритет: ФИО, затем сертификат, затем
    остальные поля ПДн, затем прочие вопросы без оценки, затем зачётные ответы.
    Берём только верхнюю группу — email/телефон не подмешиваются к ФИО.
    Для старых попыток с `participant` вернём None: фронтенд покажет ФИО из него.
    """
    if doc.get('participant'):
        return None
    questions = {str(q['id']): q for q in test_doc.get('questions', [])}
    results = list(doc.get('results', []))

    def priority(result: dict) -> int:
        q = questions.get(str(result.get('question_id')))
        qtype = q.get('type') if q else None
        if qtype == QuestionType.FIO.value:
            return 0
        if qtype == QuestionType.CERTIFICATE.value:
            return 1
        if q is not None and is_data_field(q):
            return 2
        if int(result.get('points') or 0) == 0:
            return 3
        return 4

    results.sort(key=priority)
    parts: list[str] = []
    top_priority = priority(results[0]) if results else 0
    for r in results:
        if priority(r) != top_priority:
            break
        q = questions.get(str(r.get('question_id')))
        if q is not None and q.get('type') == QuestionType.CONSENT.value:
            continue
        for value in r.get('given_texts') or []:
            text = str(value).strip()
            if text and text not in parts:
                parts.append(text)
        if len(parts) >= 3:
            break
    return ', '.join(parts[:3])[:120] or None


def _test_requires_consent(test_doc: dict) -> bool:
    """Тест собирает ПДн, если в нём есть хоть одно поле данных участника."""
    return any(is_data_field(q) for q in test_doc.get('questions', []))


def _consent_audit(
    test_doc: dict,
    payload: AttemptSubmit,
    *,
    ip: str | None,
    user_agent: str | None,
) -> AttemptConsent:
    """Фиксирует согласие на обработку ПДн.

    Приоритет у явного вопроса `consent` (legacy): если методист добавил его в
    старый тест, берём галочку оттуда. Иначе согласие приходит одной галочкой
    `pd_consent`, которая показывается автоматически при наличии полей ПДн.

    Если согласие не требуется, возвращаем пустой `AttemptConsent`: сервер не
    выдумывает согласие, которого участник не давал. Если согласий несколько,
    приоритет у данного.
    """
    by_id = {a.question_id: a for a in payload.answers}
    first: AttemptConsent | None = None
    for q in test_doc.get('questions', []):
        if q.get('type') != QuestionType.CONSENT.value:
            continue
        given = by_id.get(str(q['id']))
        granted = bool(given and any((v or '').strip() for v in given.selected))
        consent = AttemptConsent(
            granted=granted,
            granted_at=datetime.now(timezone.utc) if granted else None,
            version=config.pd_consent_version,
            text=q.get('text') or None,
            question_id=q['id'],
            ip=(ip or '')[:64] or None,
            user_agent=(user_agent or '')[:512] or None,
        )
        if first is None:
            first = consent
        if granted:
            return consent
    if first is not None:
        return first

    if not _test_requires_consent(test_doc):
        return AttemptConsent()

    granted = bool(payload.pd_consent)
    return AttemptConsent(
        granted=granted,
        granted_at=datetime.now(timezone.utc) if granted else None,
        version=config.pd_consent_version,
        text=PD_CONSENT_TEXT,
        question_id=None,
        ip=(ip or '')[:64] or None,
        user_agent=(user_agent or '')[:512] or None,
    )


def _correct_ids(question: dict) -> list[str]:
    return sorted(str(a['id']) for a in question.get('answers', []) if a.get('is_correct'))


def _correct_matches(question: dict) -> list[str]:
    # правильные пары относительно порядка left->right индексов
    pairs = question.get('pairs', [])
    result = []
    for idx, pair in enumerate(pairs):
        result.append(f'{idx}:{pair["right"]}')
    return sorted(result)


def _given_matches(question: dict, given: GivenAnswer) -> list[str]:
    pairs = question.get('pairs', [])
    result = []
    for left_idx, right_idx in given.matches:
        if 0 <= left_idx < len(pairs) and 0 <= right_idx < len(pairs):
            result.append(f'{left_idx}:{pairs[right_idx]["right"]}')
    return sorted(result)


def _given_scalar(given: GivenAnswer) -> str:
    """Первое непустое значение ответа-поля (без пробелов по краям)."""
    for value in given.selected:
        text = str(value).strip()
        if text:
            return text
    return ''


def _fio_parts(given: GivenAnswer) -> list[str]:
    """Фамилия, имя, отчество из ответа на поле `fio` (ровно три элемента)."""
    parts = [str(v).strip() for v in given.selected][:3]
    parts += [''] * (3 - len(parts))
    return parts


def _field_value(question: dict, given: GivenAnswer) -> str:
    """Проверяет и нормализует ответ на поле анкеты.

    Пустое значение допустимо: обязательность проверяется отдельно. Неверный
    формат — 400, чтобы в попытку не попадало произвольное значение.
    """
    qtype = question['type']

    if qtype == QuestionType.FIO.value:
        last, first, middle = _fio_parts(given)
        for part in (last, first, middle):
            if len(part) > _FIO_PART_MAX:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    'Значение слишком длинное (максимум 30 символов)',
                )
        # Пустые части не склеиваем: «Иванов  Иванович» не должно получиться.
        return ' '.join(part for part in (last, first, middle) if part)

    value = _given_scalar(given)
    if not value:
        return ''

    if qtype == QuestionType.CERTIFICATE.value:
        # Разрешаем пробелы и дефисы (человек копирует номер как удобно), но
        # буквы и прочие символы не выкидываем молча — это ошибка формата.
        compact = re.sub(r'[\s-]', '', value)
        if not _CERTIFICATE_RE.fullmatch(compact):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Номер сертификата должен начинаться с 86 и содержать 10 цифр',
            )
        return compact

    if qtype == QuestionType.DATE.value:
        if len(value) > 10:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Укажите корректную дату')
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Укажите корректную дату')
        if not (date(1900, 1, 1) <= parsed <= date(2100, 12, 31)):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Укажите корректную дату')
        return parsed.isoformat()

    if qtype == QuestionType.EMAIL.value:
        if len(value) > 254 or not _EMAIL_RE.fullmatch(value):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Укажите корректный адрес электронной почты',
            )
        return value

    if qtype == QuestionType.PHONE.value:
        if len(value) > 32:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Укажите корректный номер телефона',
            )
        digits = re.sub(r'\D', '', value)
        if len(digits) == 11 and digits[0] in ('7', '8'):
            digits = digits[1:]
        if len(digits) != 10:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Укажите корректный номер телефона',
            )
        return '+7' + digits

    if qtype == QuestionType.SELECT.value:
        if len(value) > 500:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Выберите значение из списка',
            )
        options = [str(a.get('text', '')).strip() for a in question.get('answers', [])]
        if value not in options:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Выберите значение из списка',
            )
        return value

    if qtype == QuestionType.MUNICIPALITY.value:
        if len(value) > 500 or value not in MUNICIPALITIES:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Выберите муниципалитет из списка',
            )
        return value

    if qtype == QuestionType.CHECKBOX.value:
        return 'да'

    return value


def _evaluate_question(question: dict, given: GivenAnswer | None) -> QuestionResult:
    qtype = question['type']
    qid = question['id']
    qtext = question.get('text', '')

    if given is None:
        given = GivenAnswer(question_id=str(qid))
    if qtype in (QuestionType.ONE.value, QuestionType.SOME.value):
        given_ids = sorted(given.selected)
        correct = _correct_ids(question)
        is_correct = given_ids == correct
        return QuestionResult(
            question_id=qid, is_correct=is_correct,
            text=qtext,
            given_texts=[_answer_text_by_id(question, g) for g in given_ids],
            correct_texts=[_answer_text_by_id(question, c) for c in correct],
            given_answer=given_ids, correct_answer=correct,
        )

    if qtype == QuestionType.CONSENT.value:
        # Согласие не оценивается: важен только факт галочки.
        granted = any(str(v).strip() for v in given.selected)
        return QuestionResult(
            question_id=qid, is_correct=False,
            text=qtext,
            given_texts=['согласие дано' if granted else 'согласие не дано'],
            correct_texts=[],
            given_answer=['1'] if granted else [], correct_answer=[],
        )

    if qtype in (
        QuestionType.FIO.value,
        QuestionType.CERTIFICATE.value,
        QuestionType.DATE.value,
        QuestionType.EMAIL.value,
        QuestionType.SELECT.value,
        QuestionType.MUNICIPALITY.value,
        QuestionType.CHECKBOX.value,
        QuestionType.PHONE.value,
    ):
        # Поля анкеты не оцениваются: сохраняем проверенное значение для методиста.
        value = _field_value(question, given)
        return QuestionResult(
            question_id=qid, is_correct=False,
            text=qtext,
            given_texts=[value] if value else [],
            correct_texts=[],
            given_answer=[value] if value else [], correct_answer=[],
        )

    if qtype in (QuestionType.TEXT.value, QuestionType.TEXTAREA.value):
        # сравниваем с текстом правильного варианта (answers[0].text)
        correct_text = ''
        for a in question.get('answers', []):
            if a.get('is_correct'):
                correct_text = a['text']
                break
        # Сохраняем введённый текст как есть (важно для ФИО), а сравниваем
        # без учёта регистра и пробелов по краям.
        given_text = (given.selected[0] if given.selected else '').strip()
        if len(given_text) > _FREE_TEXT_MAX:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Ответ слишком длинный (максимум 2000 символов)',
            )
        is_correct = given_text.lower() == correct_text.strip().lower() and correct_text != ''
        return QuestionResult(
            question_id=qid, is_correct=is_correct,
            text=qtext,
            given_texts=[given_text] if given_text else [],
            correct_texts=[correct_text] if correct_text else [],
            given_answer=[given_text], correct_answer=[correct_text],
        )

    # MATCH
    correct = _correct_matches(question)
    given_m = _given_matches(question, given)
    return QuestionResult(
        question_id=qid, is_correct=given_m == correct,
        text=qtext,
        given_texts=_readable_given_match(question, given_m),
        correct_texts=_readable_correct(question, correct),
        given_answer=given_m, correct_answer=correct,
    )


def _question_points(question: dict) -> int:
    """Вес вопроса в баллах (0..5). Старые документы без поля считаем за 1 балл."""
    return question_points(question)


def _check_question(question: dict, given: GivenAnswer | None) -> QuestionResult:
    """Проверяет ответ и фиксирует вес вопроса.

    Вопрос с весом 0 не оценивается: он нужен только для сбора данных, поэтому
    правильного ответа у него нет, а введённое значение сохраняем для методиста.
    Проверка веса выполняется здесь, на сервере: подделка `points`/`is_correct`
    на клиенте не даст баллов за такой вопрос.
    """
    points = _question_points(question)
    result = _evaluate_question(question, given)
    result.points = points
    if points == 0:
        result.is_correct = False
        result.correct_texts = []
        result.correct_answer = []
    return result


async def submit_attempt(
    test_doc: dict,
    payload: AttemptSubmit,
    user_id: uuid.UUID | None,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> AttemptResult:
    by_id = {a.question_id: a for a in payload.answers}
    questions = test_doc.get('questions', [])

    # валидация обязательных вопросов
    for q in questions:
        if not q.get('required'):
            continue
        given = by_id.get(str(q['id']))
        answered = False
        if given is not None:
            if q['type'] == QuestionType.MATCH.value:
                # должны быть заполнены все пары
                answered = len(given.matches) >= len(q.get('pairs', [])) and len(q.get('pairs', [])) > 0
            elif q['type'] == QuestionType.FIO.value:
                # ФИО обязательно целиком: фамилия и имя, отчество — по желанию.
                last, first, _middle = _fio_parts(given)
                answered = bool(last and first)
            else:
                answered = any((v or '').strip() if isinstance(v, str) else True
                               for v in given.selected)
        if not answered:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                'Не отвечены обязательные вопросы',
            )

    # Согласие на обработку ПДн: если в тесте есть поля данных участника,
    # без явного согласия попытку не сохраняем (иначе ПДн собраны незаконно).
    consent = _consent_audit(test_doc, payload, ip=ip, user_agent=user_agent)
    if _test_requires_consent(test_doc) and not consent.granted:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            'Необходимо дать согласие на обработку персональных данных',
        )

    results = [_check_question(q, by_id.get(str(q['id']))) for q in questions]
    # сопоставим ввод по исходному id (uuid) вопроса
    for q, r in zip(questions, results):
        r.question_id = q['id']

    # Вопросы с весом 0 не идут в зачёт: они не попадают ни в числитель, ни в
    # знаменатель, иначе процент «размывался» бы вопросами-полями анкеты.
    total = sum(r.points for r in results if r.points > 0)
    score = sum(r.points for r in results if r.points > 0 and r.is_correct)
    percent = round(score / total * 100, 2) if total else 0.0

    # participant — legacy: новый интерфейс его не присылает.
    participant = None
    if payload.participant is not None:
        participant = Participant(
            last_name=payload.participant.last_name,
            first_name=payload.participant.first_name,
            middle_name=payload.participant.middle_name,
            certificate_number=payload.participant.certificate_number,
        )

    attempt = Attempt(
        test_id=test_doc['_id'],
        test_title=test_doc['title'],
        user_id=user_id,
        participant=participant,
        # Фиксируем согласие: даже если текст политики позже изменится,
        # останется дата, версия и снимок текста.
        pd_consent=consent,
        score=score,
        total=total,
        percent=percent,
        results=results,
    )
    doc: dict[str, Any] = attempt.model_dump()
    doc['_id'] = doc.pop('id')
    await get_db()['attempts'].insert_one(doc)

    # Сертификат рендерится один раз здесь и отдаётся в ответе. На сервере файл
    # не сохраняется, публичной ссылки на него нет.
    certificate = await render_for_submit(test_doc, doc)

    return AttemptResult(
        id=str(attempt.id),
        test_id=str(attempt.test_id),
        test_title=attempt.test_title,
        score=attempt.score,
        total=attempt.total,
        percent=attempt.percent,
        results=[
            QuestionResultOut(
                question_id=str(r.question_id),
                is_correct=r.is_correct,
                points=r.points,
                given_answer=r.given_answer,
                correct_answer=r.correct_answer,
            )
            for r in attempt.results
        ],
        created_at=attempt.created_at,
        certificate=certificate,
    )


async def list_test_attempts(
    test_doc: dict,
    *,
    page: int = 1,
    page_size: int = 20,
) -> TestAttemptsOut:
    """Страница попыток прохождения теста (для владельца) + сводка по всем.

    Пагинация на сервере: при тысячах попыток нельзя тянуть и сериализовать их
    все на каждый заход. Список берём срезом (skip/limit), а счётчик попыток и
    средний процент считаем отдельными запросами, не читая все документы.
    """
    db = get_db()
    test_id = test_doc['_id']

    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    skip = (page - 1) * page_size

    cursor = (
        db['attempts'].find({'test_id': test_id})
        .sort('created_at', -1)
        .skip(skip)
        .limit(page_size)
    )
    attempts: list[AttemptSummary] = []
    async for doc in cursor:
        attempts.append(AttemptSummary(
            id=str(doc['_id']),
            test_id=str(doc['test_id']),
            user_id=str(doc['user_id']) if doc.get('user_id') else None,
            guest_name=doc.get('guest_name'),
            participant=_participant_out(doc.get('participant')),
            respondent=_respondent_label(doc, test_doc),
            score=doc['score'],
            total=doc['total'],
            percent=doc['percent'],
            created_at=doc['created_at'],
        ))

    count = await db['attempts'].count_documents({'test_id': test_id})

    # Средний процент — только по зачётным попыткам (total > 0): анкеты без
    # оценки не должны тянуть его вниз. Сумму процентов считаем агрегацией,
    # без чтения документов. В pymongo.asynchronous aggregate() — корутина.
    scored_query = {'test_id': test_id, 'total': {'$gt': 0}}
    scored_count = await db['attempts'].count_documents(scored_query)
    average = 0.0
    if scored_count:
        percent_sum = 0.0
        agg = await db['attempts'].aggregate([
            {'$match': scored_query},
            {'$group': {'_id': None, 'percent_sum': {'$sum': '$percent'}}},
        ])
        async for row in agg:
            percent_sum = float(row.get('percent_sum') or 0.0)
        average = round(percent_sum / scored_count, 2)

    return TestAttemptsOut(
        test_id=str(test_doc['_id']),
        test_title=test_doc['title'],
        attempts=attempts,
        attempts_count=count,
        average_percent=average,
        certificate_enabled=bool(test_doc.get('certificate_template_id')),
        page=page,
        page_size=page_size,
    )


def _answer_text_by_id(question: dict, answer_id: str) -> str:
    for a in question.get('answers', []):
        if str(a['id']) == str(answer_id):
            return a['text']
    # вариант удалён из теста после прохождения — не показываем сырой UUID
    return '— вариант удалён —'


def _readable_given(question: dict, given: list[str]) -> list[str]:
    """given хранится как id вариантов (one/some) или текст (text)."""
    qtype = question['type']
    if qtype in (QuestionType.ONE.value, QuestionType.SOME.value):
        return [_answer_text_by_id(question, g) for g in given]
    # text: given = [текст]
    return [g for g in given if g]


def _readable_correct(question: dict, correct: list[str]) -> list[str]:
    qtype = question['type']
    if qtype in (QuestionType.ONE.value, QuestionType.SOME.value):
        return [_answer_text_by_id(question, c) for c in correct]
    if qtype == QuestionType.TEXT.value:
        return [c for c in correct if c]
    # MATCH: "leftIdx:rightText" -> "leftText → rightText"
    pairs = question.get('pairs', [])
    out = []
    for item in correct:
        try:
            left_idx, right_text = item.split(':', 1)
            li = int(left_idx)
            left_text = pairs[li]['left'] if 0 <= li < len(pairs) else left_idx
            out.append(f'{left_text} → {right_text}')
        except (ValueError, IndexError):
            out.append(item)
    return out


def _readable_given_match(question: dict, given: list[str]) -> list[str]:
    pairs = question.get('pairs', [])
    out = []
    for item in given:
        try:
            left_idx, right_text = item.split(':', 1)
            li = int(left_idx)
            left_text = pairs[li]['left'] if 0 <= li < len(pairs) else left_idx
            out.append(f'{left_text} → {right_text}')
        except (ValueError, IndexError):
            out.append(item)
    return out


async def get_attempt_detail(test_doc: dict, attempt_id: uuid.UUID) -> AttemptDetail:
    doc = await get_db()['attempts'].find_one({'_id': attempt_id, 'test_id': test_doc['_id']})
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Попытка не найдена')

    questions_by_id = {str(q['id']): q for q in test_doc.get('questions', [])}
    details: list[QuestionDetail] = []
    for r in doc.get('results', []):
        q = questions_by_id.get(str(r['question_id']))
        qtype = q['type'] if q else 'one'
        given = r.get('given_answer', [])
        correct = r.get('correct_answer', [])

        # Если в попытке есть снимок текстов — используем его. Тогда результат
        # не зависит от того, что правки/удаления были сделаны в тесте позже.
        has_snapshot = 'given_texts' in r and 'correct_texts' in r
        if has_snapshot:
            text = r.get('text', '')
            given_txt = r.get('given_texts', [])
            correct_txt = r.get('correct_texts', [])
            if q:
                qt = q.get('type')
                if qt:
                    qtype = qt
        elif q:
            text = q.get('text', '')
            if qtype == QuestionType.MATCH.value:
                given_txt = _readable_given_match(q, given)
            else:
                given_txt = _readable_given(q, given)
            correct_txt = _readable_correct(q, correct)
        else:
            text = ''
            given_txt, correct_txt = given, correct

        # Вес берём из снимка попытки (он не зависит от поздних правок теста).
        # Для старых попыток без поля — из текущего теста, иначе считаем 1 балл.
        if r.get('points') is not None:
            points = int(r['points'])
        elif q is not None:
            points = _question_points(q)
        else:
            points = 1
        details.append(QuestionDetail(
            question_id=str(r['question_id']),
            type=qtype,
            text=text,
            is_correct=r['is_correct'],
            points=points,
            given=[g for g in given_txt if g],
            correct=correct_txt,
        ))

    return AttemptDetail(
        id=str(doc['_id']),
        test_id=str(doc['test_id']),
        test_title=doc['test_title'],
        guest_name=doc.get('guest_name'),
        participant=_participant_out(doc.get('participant')),
        respondent=_respondent_label(doc, test_doc),
        user_id=str(doc['user_id']) if doc.get('user_id') else None,
        score=doc['score'],
        total=doc['total'],
        percent=doc['percent'],
        created_at=doc['created_at'],
        questions=details,
    )


# Символы, с которых Excel/LO начинают формулу. Если ячейка-строка начинается
# с них, перед ней ставим апостроф: значение остаётся текстом и не исполняется.
_XLSX_UNSAFE_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def _xlsx_safe(value: object) -> str:
    """Экранирует строку для Excel от формул (CSV/Excel injection)."""
    text = str(value)
    if text.startswith(_XLSX_UNSAFE_PREFIXES):
        return "'" + text
    return text


def _format_datetime(value: object) -> str:
    """Дата и время отчёта: местное время ХМАО, формат ДД.ММ.ГГГГ ЧЧ:ММ.

    BSON-даты приходят из Mongo в UTC (с tz_aware=True). Для старых записей
    без смещения считаем время UTC, иначе оно «поедет» на часовой пояс.
    """
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if not isinstance(value, datetime):
        return str(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(PROJECT_TIMEZONE).strftime('%d.%m.%Y %H:%M')


def _format_date_value(value: str) -> str:
    """Дата из поля участника (`YYYY-MM-DD`) в привычном виде `ДД.ММ.ГГГГ`."""
    try:
        return date.fromisoformat(value).strftime('%d.%m.%Y')
    except ValueError:
        return value


def _xlsx_header(index: int, question: dict) -> str:
    """Заголовок колонки ответа: номер + текст вопроса (сокращённый)."""
    text = (question.get('text') or '').strip()
    if not text:
        defaults = {
            QuestionType.CONSENT.value: 'Согласие на обработку ПДн',
            QuestionType.FIO.value: 'ФИО',
            QuestionType.CERTIFICATE.value: 'Номер сертификата',
        }
        text = defaults.get(question.get('type'), f'Вопрос {index + 1}')
    if len(text) > 60:
        text = text[:57] + '…'
    return f'{index + 1}. {text}'


def _legacy_participant_label(doc: dict) -> str:
    """ФИО/сертификат старых попыток (block участника убран из интерфейса)."""
    p = doc.get('participant') or {}
    fio = ' '.join(
        str(p.get(key) or '').strip()
        for key in ('last_name', 'first_name', 'middle_name')
    ).strip()
    cert = str(p.get('certificate_number') or '').strip()
    if cert:
        return f'{fio} (№ {cert})'.strip()
    return fio


def _xlsx_answer(question: dict | None, result: dict | None) -> str:
    """Ответ на вопрос в виде строки. Для старых попыток — из id-ссылок."""
    if not result:
        return ''
    texts = result.get('given_texts')
    if texts is None:
        given = result.get('given_answer', [])
        if question is None:
            texts = given
        elif question.get('type') == QuestionType.MATCH.value:
            texts = _readable_given_match(question, given)
        else:
            texts = _readable_given(question, given)
    values = [str(t) for t in texts if t]
    if question is not None and question.get('type') == QuestionType.DATE.value:
        values = [_format_date_value(value) for value in values]
    return '; '.join(values)


async def attempts_to_xlsx(test_doc: dict) -> bytes:
    """Выгрузка всех попыток теста в Excel (.xlsx) для владельца.

    Отдельного блока участника больше нет: данные (ФИО, сертификат и т.п.)
    собираются вопросами теста, поэтому в выгрузке — баллы и ответ на каждый
    вопрос. Старые попытки с `participant` тоже читаются: ответы берутся из
    снимка, а не пересчитываются по текущему тесту.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = 'Результаты'

    questions = list(test_doc.get('questions', []))
    headers = [
        'Баллы', 'Максимум', 'Процент', 'Время прохождения',
        'Участник (старые данные)',
    ]
    headers += [_xlsx_header(i, q) for i, q in enumerate(questions)]
    ws.append([_xlsx_safe(h) for h in headers])
    for cell in ws[1]:
        cell.font = Font(bold=True)

    cursor = get_db()['attempts'].find({'test_id': test_doc['_id']}).sort('created_at', 1)
    async for doc in cursor:
        created = doc['created_at']
        by_question = {str(r.get('question_id')): r for r in doc.get('results', [])}
        row = [
            doc['score'],
            doc['total'],
            doc['percent'],
            _xlsx_safe(_format_datetime(created)),
            _xlsx_safe(_legacy_participant_label(doc)),
        ]
        for q in questions:
            row.append(_xlsx_safe(_xlsx_answer(q, by_question.get(str(q.get('id'))))))
        ws.append(row)

    # авто-ширина колонок
    for col in ws.columns:
        max_len = max((len(str(c.value)) for c in col if c.value is not None), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 50)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


