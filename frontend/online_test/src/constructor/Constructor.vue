<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, nextTick } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
    type QuestionItem,
    type OneCorrect,
    type SomeCorrect,
    type MatchAnswers,
    type TextAnswers,
    QuestionType,
    isFieldType,
    isDataFieldType,
} from './schemas.ts';
import OneCorrectComponent from './OneCorrect.vue';
import SomeCorrectComponent from './SomeCorrect.vue';
import MatchAnswersComponent from './MatchAnswers.vue';
import TextAnswerComponent from './TextAnswer.vue';
import SelectOptionsComponent from './SelectOptions.vue';
import FieldQuestionComponent from './FieldQuestion.vue';
import ImageUploadComponent from './ImageUpload.vue';
import { api } from '../api';

const route = useRoute();
const router = useRouter();

const questions = ref<QuestionItem[]>([]);
const currentSelected = ref<QuestionType>(QuestionType.One);
const title = ref('');
const description = ref('');
// Ссылка на textarea описания — чтобы оборачивать выделенный фрагмент
// в маркеры форматирования (**жирный**, *курсив*).
const descRef = ref<HTMLTextAreaElement | null>(null);
const status = ref<'draft' | 'published'>('draft');
const editingId = ref<string | null>(null);
const updatedAt = ref<string | null>(null); // версия теста для защиты от затирания
const conflict = ref(false);
const saving = ref(false);
const error = ref('');
const message = ref('');

// Шаблон сертификата, привязанный к тесту (None — без сертификата).
const certificateTemplateId = ref<string | null>(null);
const certificateTemplates = ref<any[]>([]);

// Обложка теста: id файла в коллекции media (None — обложки нет).
const coverMediaId = ref<string | null>(null);
const coverUploading = ref(false);
const coverError = ref('');

// 5 МБ и PNG/JPEG/WEBP — те же лимиты, что и на сервере (media_service).
const COVER_MAX_BYTES = 5 * 1024 * 1024;
const COVER_ALLOWED = ['image/png', 'image/jpeg', 'image/webp'];

// Превью одного изображения (не карусель): готовый URL /api/media/{id}.
const coverUrl = computed(() =>
    coverMediaId.value ? api.mediaUrl(coverMediaId.value) : null,
);

// Опубликованный тест редактировать нельзя. Статус берём с сервера (loadTest),
// поэтому открытая «просроченная» страница тоже не даст сохранить правки.
const isPublished = computed(() => status.value === 'published');

let localSeq = 1;
function nextLocalId() {
    return localSeq++;
}

// Сбрасываем состояние формы и загружаем тест по id из маршрута.
function initFromRoute() {
    const routeId = route.params.id as string;
    editingId.value = routeId && routeId !== 'new' ? routeId : null;
    questions.value = [];
    title.value = '';
    description.value = '';
    status.value = 'draft';
    certificateTemplateId.value = null;
    coverMediaId.value = null;
    coverError.value = '';
    error.value = '';
    message.value = '';
    localSeq = 1;
    loadTest();
}

// Названия полей из группы «Данные участника»: подставляем при добавлении,
// чтобы методисту не вводить их вручную. Текст остаётся редактируемым.
const DEFAULT_FIELD_TITLES: Partial<Record<QuestionType, string>> = {
    [QuestionType.Fio]: 'ФИО',
    [QuestionType.Certificate]: 'Номер сертификата ПФДО',
    [QuestionType.Date]: 'Дата рождения',
    [QuestionType.Email]: 'Электронная почта',
    [QuestionType.Phone]: 'Телефон',
    [QuestionType.Municipality]: 'Муниципалитет',
};

function defaultFieldTitle(type: QuestionType): string {
    return isDataFieldType(type) ? DEFAULT_FIELD_TITLES[type] ?? '' : '';
}

function addQuestionItem() {
    const id = nextLocalId();
    const type = currentSelected.value;
    questions.value.push({
        id,
        question: {
            questionId: id,
            type,
            text: defaultFieldTitle(type),
            // Поля анкеты всегда без оценки, зачётные вопросы начинаются с 1 балла.
            points: isFieldType(type) ? 0 : 1,
            isPersonalData: isDataFieldType(type),
            imageIds: [],
        },
        // Для select сразу даём одну строку варианта, чтобы список не был пустым.
        answers: type === QuestionType.Select
            ? [{ id: 1, questionId: id, text: '' }]
            : [],
    });
}

// Поля без собственного редактора: показываем только текст вопроса и подсказку.
const PLAIN_FIELD_TYPES = new Set<QuestionType>([
    QuestionType.Fio,
    QuestionType.Certificate,
    QuestionType.Date,
    QuestionType.Email,
    QuestionType.Municipality,
    QuestionType.Checkbox,
    QuestionType.Phone,
    QuestionType.Textarea,
    QuestionType.Consent,
]);

function isPlainField(type: QuestionType): boolean {
    return PLAIN_FIELD_TYPES.has(type);
}

const FIELD_HINTS: Partial<Record<QuestionType, string>> = {
    [QuestionType.Fio]:
        'ФИО: три поля — фамилия, имя, отчество. Фамилия и имя обязательны, отчество — по желанию. ' +
        'Вопрос без оценки, данные участника.',
    [QuestionType.Certificate]:
        'Номер сертификата ПФДО: 86 уже зафиксировано, участник вводит 8 цифр. ' +
        'Вопрос без оценки, данные участника.',
    [QuestionType.Date]:
        'Поле «дата»: участник выбирает дату в календаре. Вопрос без оценки, данные участника.',
    [QuestionType.Email]:
        'Поле «email»: сервер проверяет формат адреса. Вопрос без оценки, данные участника.',
    [QuestionType.Municipality]:
        'Поле «муниципалитет»: участник выбирает из 22 муниципалитетов ХМАО — Югры. ' +
        'Вопрос без оценки, данные участника.',
    [QuestionType.Checkbox]:
        'Одиночный чекбокс: участник отмечает его или оставляет пустым. Вопрос без оценки.',
    [QuestionType.Phone]:
        'Поле «телефон»: 10 цифр или 11 с 7/8; сохраняется в формате +7XXXXXXXXXX. ' +
        'Вопрос без оценки, данные участника.',
    [QuestionType.Textarea]:
        'Многострочный ответ участника (до 2000 символов). Вопрос без оценки.',
    [QuestionType.Consent]:
        'Старый вопрос-согласие. Согласие теперь появляется автоматически, если в тесте есть поля ПДн.',
};

function fieldHint(type: QuestionType): string {
    return FIELD_HINTS[type] ?? '';
}

// Флаг «персональные данные» доступен только свободным/списочным вопросам без
// оценки. one/some/match остаются вопросами с вариантами и ПДн не собирают.
const PD_FLAG_TYPES = new Set<QuestionType>([
    QuestionType.Text,
    QuestionType.Textarea,
    QuestionType.Select,
    QuestionType.Checkbox,
]);

function canMarkPersonalData(item: QuestionItem): boolean {
    return normalizePoints(item) === 0 && PD_FLAG_TYPES.has(item.question.type);
}

// Если в тесте есть поля ПДн, участнику автоматически покажется согласие.
const hasDataFields = computed(() => questions.value.some((item) =>
    isDataFieldType(item.question.type)
    || (normalizePoints(item) === 0 && !!item.question.isPersonalData)
));

function removeQuestion(id: number) {
    const idx = questions.value.findIndex(q => q.id === id);
    if (idx >= 0) questions.value.splice(idx, 1);
}

// ---- фронтенд -> бэкенд ----
// ВАЖНО: id вопросов/ответов/пар переиспользуем, если они пришли с сервера.
// Иначе при каждом сохранении генерировался бы новый UUID, и старые попытки
// прохождения теряли бы связь «ответ -> вариант» (в них хранятся эти id).
function uid(uuid?: string): string {
    return uuid || crypto.randomUUID();
}

// Вес вопроса 0..5, всегда целое. Пустое/некорректное значение — 1 балл.
function normalizePoints(item: QuestionItem): number {
    // Поля анкеты (включая согласие) не оцениваются и в зачёт не входят.
    if (isFieldType(item.question.type)) return 0;
    const raw = item.question.points as number | string | null | undefined;
    if (raw === null || raw === undefined || raw === '') return 1;
    const v = Number(raw);
    if (!Number.isFinite(v)) return 1;
    return Math.max(0, Math.min(5, Math.round(v)));
}

function toBackendQuestion(item: QuestionItem) {
    const type = item.question.type;
    const required = !!item.question.required;
    const points = normalizePoints(item);
    const questionId = uid(typeof item.question.questionId === 'string' ? item.question.questionId : undefined);
    const image_ids = [...(item.question.imageIds || [])];

    if (type === QuestionType.Select) {
        // Варианты select — справочник для выбора; правильного ответа нет,
        // пустые строки не сохраняем (иначе в списке появятся пустые пункты).
        const answers = (item.answers as TextAnswers[])
            .map((a) => ({ id: uid(a.uuid), text: (a.text || '').trim(), is_correct: false }))
            .filter((a) => a.text);
        return {
            id: questionId, type: 'select', text: item.question.text, required, points: 0,
            is_personal_data: !!item.question.isPersonalData,
            answers, pairs: [], image_ids,
        };
    }
    if (isFieldType(type)) {
        // fio/certificate/date/email/municipality/checkbox/phone/textarea/consent:
        // без вариантов и баллов.
        return {
            id: questionId, type, text: item.question.text, required, points: 0,
            // Явные типы ПДн — всегда; checkbox/textarea могут быть помечены вручную.
            is_personal_data: isDataFieldType(type) || !!item.question.isPersonalData,
            answers: [], pairs: [], image_ids,
        };
    }
    if (type === QuestionType.Match) {
        const pairs = (item.answers as MatchAnswers[]).map((a) => ({
            id: uid(a.uuid),
            left: a.text1,
            right: a.text2,
        }));
        return {
            id: questionId, type: 'match', text: item.question.text, required, points,
            is_personal_data: false,
            answers: [], pairs, image_ids,
        };
    }
    // Вопрос без баллов не оценивается: эталон для text не отправляем,
    // а у one/some оставляем только тексты вариантов (без флага правильного).
    const scored = points > 0;
    const answers = (type === QuestionType.Text && !scored)
        ? []
        : (item.answers as any[]).map((a) => ({
            id: uid(a.uuid),
            text: a.text,
            is_correct: scored ? (type === QuestionType.Text ? true : !!a.isCorrect) : false,
        }));
    const mapType = type === QuestionType.One ? 'one' : type === QuestionType.Some ? 'some' : 'text';
    return {
        id: questionId, type: mapType, text: item.question.text, required, points,
        // ПДн может собирать только вопрос без оценки (например, свободный ответ).
        is_personal_data: !scored && !!item.question.isPersonalData,
        answers, pairs: [], image_ids,
    };
}

// ---- бэкенд -> фронтенд ----
function fromBackendQuestion(q: any): QuestionItem {
    const id = nextLocalId();
    const item: QuestionItem = {
        id,
                question: {
            // сохраняем настоящий UUID вопроса, чтобы вернуть его при сохранении
            questionId: q.id,
            type: q.type as QuestionType,
            text: q.text ?? '',
            required: !!q.required,
            points: q.points ?? 1,
            isPersonalData: !!q.is_personal_data,
            imageIds: [...(q.image_ids || [])],
        },
        answers: [],
    };
    if (q.type === 'match') {
        item.answers = (q.pairs || []).map((p: any, i: number) => ({
            id: i + 1,
            questionId: id,
            uuid: p.id,          // настоящий UUID пары
            text1: p.left,
            text2: p.right,
        }));
    } else {
        item.answers = (q.answers || []).map((a: any, i: number) => ({
            id: i + 1,
            questionId: id,
            uuid: a.id,          // настоящий UUID варианта
            text: a.text,
            isCorrect: a.is_correct,
        }));
    }
    return item;
}

async function loadTest() {
    if (!editingId.value) return;
    try {
        const t = await api.getTest(editingId.value);
        title.value = t.title;
        description.value = t.description ?? '';
        status.value = t.status;
        updatedAt.value = t.updated_at ?? null;
        certificateTemplateId.value = t.certificate_template_id ?? null;
        coverMediaId.value = t.cover_media_id ?? null;
        questions.value = (t.questions || []).map(fromBackendQuestion);
    } catch (e: any) {
        error.value = e.message;
    }
}

// Список личных шаблонов для выбора. Ошибку не показываем: без сертификата
// тест сохранить всё равно можно.
async function loadCertificateTemplates() {
    try {
        certificateTemplates.value = await api.certificates();
    } catch {
        certificateTemplates.value = [];
    }
}

// Загрузка обложки: одно изображение, без карусели. Проверки на клиенте —
// удобство; содержимое всё равно перепроверит сервер (media_service).
async function onCoverPick(event: Event) {
    coverError.value = '';
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    if (file.size > COVER_MAX_BYTES) {
        coverError.value = `Файл больше ${COVER_MAX_BYTES / (1024 * 1024)} МБ`;
        input.value = '';
        return;
    }
    if (!COVER_ALLOWED.includes(file.type)) {
        coverError.value = 'Разрешены только PNG, JPEG и WEBP';
        input.value = '';
        return;
    }
    coverUploading.value = true;
    try {
        const media = await api.uploadMedia(file);
        coverMediaId.value = media.id;
    } catch (e: any) {
        coverError.value = e.message;
    } finally {
        coverUploading.value = false;
        input.value = '';
    }
}

// Отвязываем обложку. Файл удалится на сервере при сохранении теста
// (очистка «осиротевших» медиа), как у картинок вопросов.
function removeCover() {
    coverMediaId.value = null;
    coverError.value = '';
}

async function save(publish = false) {
    error.value = '';
    message.value = '';
    conflict.value = false;
    // Защита на клиенте: опубликованный тест не редактируется.
    if (isPublished.value) {
        error.value = 'Тест опубликован — редактирование недоступно. Снимите его с публикации в профиле.';
        return;
    }
    saving.value = true;
    try {
        const payload: any = {
            title: title.value,
            description: description.value || null,
            status: publish ? 'published' : status.value,
            questions: questions.value.map(toBackendQuestion),
            certificate_template_id: certificateTemplateId.value || null,
            cover_media_id: coverMediaId.value || null,
        };
        if (editingId.value && updatedAt.value) {
            payload.expected_updated_at = updatedAt.value;
        }
        let saved;
        if (editingId.value) {
            saved = await api.updateTest(editingId.value, payload);
        } else {
            saved = await api.saveTest(payload);
            editingId.value = saved.id;
            // фиксируем id в URL, чтобы сохранение дальше шло в тот же тест
            router.replace({ name: 'editor', params: { id: saved.id } });
        }
        status.value = saved.status;
        updatedAt.value = saved.updated_at ?? updatedAt.value;
        message.value = 'Сохранено';
        } catch (e: any) {
        if (e.status === 409 && /опубликован/i.test(e.message || '')) {
            error.value = e.message;
            conflict.value = false;
        } else if (e.status === 409) {
            conflict.value = true;
        } else {
            error.value = e.message;
        }
    } finally {
        saving.value = false;
    }
}

async function reloadTest() {
    conflict.value = false;
    await loadTest();
}

function goProfile() {
    router.push({ name: 'profile' });
}

// Шаблоны сертификатов настраиваются в отдельной вкладке. Когда пользователь
// возвращается, перечитываем список — иначе новый шаблон не появится в выборе.
function refreshTemplatesOnReturn() {
    if (document.visibilityState === 'visible') {
        loadCertificateTemplates();
    }
}

onMounted(() => {
    loadCertificateTemplates();
    initFromRoute();
    document.addEventListener('visibilitychange', refreshTemplatesOnReturn);
});

onBeforeUnmount(() => {
    document.removeEventListener('visibilitychange', refreshTemplatesOnReturn);
});

// Переход /editor/A -> /editor/B в той же вкладке переиспользует компонент.
watch(
    () => route.params.id,
    () => initFromRoute(),
);

// Оборачивает выделенный в описании текст маркерами: ** — жирный, * — курсив.
// Если ничего не выделено, вставляет пару маркеров и ставит курсор между ними.
function wrapDescription(marker: string): void {
    const el = descRef.value;
    if (!el) return;
    const start = el.selectionStart;
    const end = el.selectionEnd;
    const selected = description.value.slice(start, end);
    description.value =
        description.value.slice(0, start) + marker + selected + marker + description.value.slice(end);
    const pos = start + marker.length;
    nextTick(() => {
        el.focus();
        el.setSelectionRange(pos, pos + selected.length);
    });
}
</script>

<style lang="css" src="./style.css" />

<template>
    <div class="constructor-page">
        <div v-if="isPublished" class="constructor-locked">
            Тест опубликован — редактирование недоступно.
            Чтобы внести изменения, снимите тест с публикации в профиле.
        </div>

        <fieldset class="constructor-fields" :disabled="isPublished">
            <div class="constructor-header">
                <input class="test-title" type="text" v-model="title" placeholder="Название теста" />
                <div class="test-desc-wrap">
                    <textarea
                        ref="descRef"
                        class="test-desc"
                        rows="4"
                        maxlength="2000"
                        v-model="description"
                        placeholder="Описание (необязательно)"
                    ></textarea>
                    <div class="test-desc-toolbar">
                        <button
                            type="button"
                            class="test-desc-btn"
                            title="Жирный: **текст**"
                            @click="wrapDescription('**')"
                        ><b>Ж</b></button>
                        <button
                            type="button"
                            class="test-desc-btn"
                            title="Курсив: *текст*"
                            @click="wrapDescription('*')"
                        ><i>К</i></button>
                        <span class="test-desc-hint">
                            Выдели текст и нажми кнопку: **жирный**, *курсив*
                        </span>
                    </div>
                </div>
                <div class="cover-upload">
                    <span class="cover-label">Обложка теста</span>
                    <div v-if="coverMediaId" class="cover-preview">
                        <img :src="coverUrl" alt="Обложка теста" />
                        <button class="cover-remove" type="button" @click="removeCover">
                            Удалить обложку
                        </button>
                    </div>
                    <label class="cover-add" :class="{ 'cover-add--busy': coverUploading }">
                        <input
                            type="file"
                            accept="image/png,image/jpeg,image/webp"
                            :disabled="coverUploading"
                            @change="onCoverPick"
                        />
                        {{ coverUploading ? 'Загрузка…' : (coverMediaId ? 'Заменить обложку' : '+ Добавить обложку') }}
                    </label>
                    <p v-if="coverError" class="cover-error">{{ coverError }}</p>
                    <p class="cover-hint">
                        PNG, JPEG или WEBP, до 5 МБ. Показывается на странице прохождения
                        между описанием теста и данными участника.
                    </p>
                </div>
                <label class="certificate-picker">
                    <span>Сертификат</span>
                    <select v-model="certificateTemplateId">
                        <option :value="null">Без сертификата</option>
                        <option
                            v-for="template in certificateTemplates"
                            :key="template.id"
                            :value="template.id"
                        >{{ template.name }}</option>
                    </select>
                    <RouterLink
                        :to="{ name: 'certificates' }"
                        class="certificate-manage-link"
                        target="_blank"
                        rel="noopener"
                        title="Откроется в новой вкладке — тест останется на месте"
                    >
                        Настроить шаблоны
                    </RouterLink>
                </label>
                <p v-if="certificateTemplateId" class="certificate-hint">
                    После прохождения участник один раз увидит сертификат с ФИО и
                    результатом и сможет его скачать. Публичной ссылки на сертификат нет;
                    методист может перевыпустить его в «Результатах».
                </p>
            </div>

            <p v-if="hasDataFields" class="data-consent-hint">
                В тесте есть поля персональных данных — участнику автоматически покажется
                обязательное согласие на их обработку. Отдельный вопрос-согласие добавлять не нужно.
            </p>

            <div class="questions-list" v-for="questionItem in questions" :key="questionItem.id">
                <div class="question-required-row">
                    <div class="question-row-controls">
                        <label class="required-toggle">
                            <input type="checkbox" v-model="questionItem.question.required" />
                            <span>Обязательный вопрос <span class="req-star">*</span></span>
                        </label>
                        <label v-if="!isFieldType(questionItem.question.type)" class="points-input">
                            <span>Баллы</span>
                            <input
                                type="number" min="0" max="5" step="1"
                                v-model.number="questionItem.question.points"
                                @change="questionItem.question.points = normalizePoints(questionItem)"
                            />
                        </label>
                        <label v-if="canMarkPersonalData(questionItem)" class="required-toggle">
                            <input type="checkbox" v-model="questionItem.question.isPersonalData" />
                            <span>Персональные данные</span>
                        </label>
                        <span v-if="normalizePoints(questionItem) === 0" class="unscored-hint">без оценки</span>
                    </div>
                    <button class="remove-question" type="button" @click="removeQuestion(questionItem.id)">
                        Удалить вопрос
                    </button>
                </div>
                <div v-if="questionItem.question.type === QuestionType.One">
                    <OneCorrectComponent :question="questionItem.question" :answers="(questionItem.answers as OneCorrect[])" />
                </div>
                <div v-else-if="questionItem.question.type === QuestionType.Some">
                    <SomeCorrectComponent :question="questionItem.question" :answers="(questionItem.answers as SomeCorrect[])" />
                </div>
                <div v-else-if="questionItem.question.type === QuestionType.Match">
                    <MatchAnswersComponent :question="questionItem.question" :answers="(questionItem.answers as MatchAnswers[])" />
                </div>
                                <div v-else-if="questionItem.question.type === QuestionType.Text">
                    <TextAnswerComponent :question="questionItem.question" :answers="(questionItem.answers as TextAnswers[])" />
                </div>
                <div v-else-if="questionItem.question.type === QuestionType.Select">
                    <SelectOptionsComponent :question="questionItem.question" :answers="(questionItem.answers as TextAnswers[])" />
                </div>
                <div v-else-if="isPlainField(questionItem.question.type)">
                    <FieldQuestionComponent
                        :question="questionItem.question"
                        :hint="fieldHint(questionItem.question.type)"
                    />
                </div>

                <ImageUploadComponent
                    v-if="questionItem.question.imageIds"
                    :image-ids="questionItem.question.imageIds"
                />
            </div>

            <div class="add-button-select">
                <label for="question">Форма ответа:</label>
                <select id="question-type" v-model="currentSelected">
                    <optgroup label="Вопросы с оценкой">
                        <option :value="QuestionType.One">один правильный</option>
                        <option :value="QuestionType.Some">несколько правильных</option>
                        <option :value="QuestionType.Match">сопоставление</option>
                        <option :value="QuestionType.Text">текст</option>
                    </optgroup>
                    <optgroup label="Данные участника (без оценки)">
                        <option :value="QuestionType.Fio">ФИО</option>
                        <option :value="QuestionType.Certificate">номер сертификата</option>
                        <option :value="QuestionType.Date">дата</option>
                        <option :value="QuestionType.Email">email</option>
                        <option :value="QuestionType.Phone">телефон</option>
                        <option :value="QuestionType.Municipality">муниципалитет ХМАО</option>
                    </optgroup>
                    <optgroup label="Вопросы без оценки">
                        <option :value="QuestionType.Select">выбор из списка</option>
                        <option :value="QuestionType.Checkbox">чекбокс</option>
                        <option :value="QuestionType.Textarea">многострочный текст</option>
                    </optgroup>
                </select>
                <button id="add" @click="addQuestionItem()">Добавить</button>
            </div>
        </fieldset>

        <p v-if="error" class="constructor-error">{{ error }}</p>
        <div v-if="conflict" class="constructor-conflict">
            <span>Этот тест был изменён в другом окне. Ваши правки не сохранены, чтобы не затереть чужие.</span>
            <button type="button" @click="reloadTest">Загрузить актуальную версию</button>
        </div>
        <p v-if="message" class="constructor-message">{{ message }}</p>

        <div class="constructor-actions">
            <button
                :disabled="saving || !title || isPublished"
                :title="isPublished ? 'Тест опубликован — редактирование недоступно' : ''"
                @click="save(false)"
            >Сохранить</button>
            <button
                :disabled="saving || !title || isPublished"
                :title="isPublished ? 'Тест уже опубликован' : ''"
                @click="save(true)"
            >Опубликовать</button>
            <button class="secondary" @click="goProfile">К профилю</button>
        </div>
    </div>
</template>
