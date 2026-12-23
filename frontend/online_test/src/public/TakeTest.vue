<script setup>
import { ref, onMounted, computed, watch } from 'vue';
import { api } from '../api';
import ImageCarousel from '../components/ImageCarousel.vue';
import CaptchaBox from '../components/CaptchaBox.vue';
import { dateDigits, formatDateDigits, formatIsoDate, isoFromDateDigits } from '../datetime';
import '../components/carousel.css';

const props = defineProps({ token: { type: String, required: true } });

// Политика в отношении обработки персональных данных (на неё ссылается
// вопрос-согласие). Согласие — обычный вопрос теста типа `consent`.
const policyUrl = 'https://disk.yandex.ru/i/o7dzQkHBFOsuMg';

const test = ref(null);
const loading = ref(true);
const error = ref('');
const result = ref(null);
const submitting = ref(false);
// Лимит отправок на сервере (анти-накрутка): пока идёт пауза, кнопку не показываем активной.
const cooldown = ref(0);
let cooldownTimer = null;

function startCooldown(seconds) {
  cooldown.value = Math.max(1, Math.ceil(seconds || 0));
  if (cooldownTimer) clearInterval(cooldownTimer);
  cooldownTimer = setInterval(() => {
    cooldown.value -= 1;
    if (cooldown.value <= 0) {
      clearInterval(cooldownTimer);
      cooldownTimer = null;
    }
  }, 1000);
}

// Капча «я не робот» — обязательна на каждую отправку, появляется в конце
// (по кнопке «Завершить тест» / «Отправить»), поэтому TTL задачи не тикает,
// пока решают тест.
const captcha = ref({ token: null, answer: '', honeypot: null });
const captchaBox = ref(null);
const captchaOpen = ref(false);

function onCaptchaChange(v) {
  captcha.value = v;
}

// Показать капчу перед отправкой
function openCaptcha() {
  error.value = '';
  // Кнопку не блокируем «втихую»: объясняем, какие поля не заполнены, и только
  // на заполненной форме открываем капчу (не тратим задачу зря).
  const problems = validationProblems();
  if (problems.length) {
    error.value = `Не отправлено — заполните: ${problems.join('; ')}.`;
    return;
  }
  captchaOpen.value = true;
  // Блок только что отрисован — просим задачу.
  setTimeout(() => captchaBox.value?.refresh?.(), 0);
}

// Закрыть капчу и вернуться к тесту: не оставляем человека в тупике,
// если задача не загрузилась (сеть/лимит) или он передумал отправлять.
function closeCaptcha() {
  captchaOpen.value = false;
  captcha.value = { token: null, answer: '', honeypot: null };
  error.value = '';
}

// ответы: по questionId
const answers = ref({}); // { [qid]: { selected: [], matches: {} } }

// Согласие на обработку ПДн: одна галочка на всю форму, появляется
// автоматически, если в тесте есть поля данных участника.
const consentGranted = ref(false);

function ensureAnswer(qid) {
  if (!answers.value[qid]) answers.value[qid] = { selected: [], matches: {} };
  return answers.value[qid];
}

function toggleSingle(q, answerId) {
  answers.value[q.id] = { selected: [answerId], matches: {} };
}

function toggleMultiple(q, answerId) {
  const a = ensureAnswer(q.id);
  const idx = a.selected.indexOf(answerId);
  if (idx >= 0) a.selected.splice(idx, 1);
  else a.selected.push(answerId);
}

function setText(q, value) {
  answers.value[q.id] = { selected: [value], matches: {} };
}

// Ограничения ввода на клиенте — только удобство: сервер всё равно проверяет
// формат (attempt_service._field_value). Храним и отправляем только цифры.
function onlyDigits(value) {
  return String(value ?? '').replace(/\D/g, '');
}

// ПФДО всегда начинается с 86 — эта часть зафиксирована в интерфейсе.
const CERTIFICATE_PREFIX = '86';
const CERTIFICATE_TAIL_LEN = 8;

function certificateTailDigits(value) {
  let digits = onlyDigits(value);
  // Вставили полный номер (86 + 8 цифр) — не задваиваем префикс.
  if (digits.length >= 10 && digits.startsWith(CERTIFICATE_PREFIX)) {
    digits = digits.slice(CERTIFICATE_PREFIX.length);
  }
  return digits.slice(0, CERTIFICATE_TAIL_LEN);
}

function phoneDigits(value) {
  let digits = onlyDigits(value);
  // Номер могли вставить целиком с кодом страны (7/8 + 10 цифр) — отбрасываем его.
  if (digits.length > 10 && (digits[0] === '7' || digits[0] === '8')) {
    digits = digits.slice(1);
  }
  return digits.slice(0, 10);
}

// Национальная часть без +7: «(999) 123-45-67». Сам +7 показываем отдельно,
// чтобы его нельзя было стереть или испортить.
function formatPhone(digits) {
  if (!digits) return '';
  if (digits.length < 3) return `(${digits}`;
  let out = `(${digits.slice(0, 3)})`;
  if (digits.length > 3) out += ` ${digits.slice(3, 6)}`;
  if (digits.length > 6) out += `-${digits.slice(6, 8)}`;
  if (digits.length > 8) out += `-${digits.slice(8, 10)}`;
  return out;
}

function textValue(q) {
  const value = answers.value[q.id]?.selected?.[0];
  return typeof value === 'string' ? value : '';
}

// Дата: участнику показываем привычный порядок ДД.ММ.ГГГГ, а в ответе
// сохраняем ISO (YYYY-MM-DD), который ожидает сервер. Черновик нужен, чтобы
// поле не «прыгало» на неполном вводе (например, «30.11»).
const dateDrafts = ref({}); // { [qid]: 'ДД.ММ.ГГГГ' }

function dateDisplay(q) {
  if (Object.prototype.hasOwnProperty.call(dateDrafts.value, q.id)) {
    return dateDrafts.value[q.id];
  }
  return formatIsoDate(textValue(q));
}

function onDateInput(q, event) {
  const raw = String(event.target.value ?? '');
  // Вставка ISO-даты не должна превращаться в «20.26.1130».
  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw);
  const digits = isoMatch
    ? `${isoMatch[3]}${isoMatch[2]}${isoMatch[1]}`
    : dateDigits(raw);
  const formatted = formatDateDigits(digits);
  dateDrafts.value[q.id] = formatted;
  event.target.value = formatted;
  setCaretToEnd(event.target);
  setText(q, isoFromDateDigits(digits));
}

function phoneDisplay(q) {
  return formatPhone(phoneDigits(textValue(q)));
}

// В состоянии храним полный номер (86 + 8 цифр), а в поле показываем только хвост.
function certificateTailValue(q) {
  const value = textValue(q);
  return value.startsWith(CERTIFICATE_PREFIX) ? value.slice(CERTIFICATE_PREFIX.length) : '';
}

function setCaretToEnd(el) {
  if (typeof el.setSelectionRange !== 'function') return;
  const end = el.value.length;
  el.setSelectionRange(end, end);
}

function onCertificateInput(q, event) {
  const tail = certificateTailDigits(event.target.value);
  event.target.value = tail;
  // Пустой хвост — это пустой ответ: иначе необязательное поле отправит «86».
  setText(q, tail ? `${CERTIFICATE_PREFIX}${tail}` : '');
}

function onPhoneInput(q, event) {
  const digits = phoneDigits(event.target.value);
  const formatted = formatPhone(digits);
  event.target.value = formatted;
  setCaretToEnd(event.target);
  setText(q, digits);
}

function onPhoneKeydown(q, event) {
  if (event.key !== 'Backspace') return;
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const el = event.target;
  if (el.selectionStart !== el.selectionEnd || el.selectionStart === 0) return;
  // Курсор после «)», пробела или дефиса: обычный Backspace вернёт разделитель
  // обратно. Удаляем последнюю цифру — тогда маска сдвигается.
  if (/\d/.test(el.value[el.selectionStart - 1])) return;
  event.preventDefault();
  const digits = phoneDigits(el.value).slice(0, -1);
  el.value = formatPhone(digits);
  setCaretToEnd(el);
  setText(q, digits);
}

// Одиночный чекбокс (и согласие): непустой selected означает галочку.
function setCheckbox(q, checked) {
  answers.value[q.id] = { selected: checked ? ['1'] : [], matches: {} };
}

function isChecked(q) {
  return !!answers.value[q.id]?.selected?.length;
}

// ФИО — три отдельных поля: фамилия, имя, отчество. На сервер уходят тремя
// значениями, а сохраняются одной строкой «Иванов Иван Иванович».
function ensureFio(q) {
  const a = ensureAnswer(q.id);
  if (!Array.isArray(a.selected) || a.selected.length !== 3) {
    a.selected = ['', '', ''];
  }
  return a;
}

function setFio(q, index, value) {
  ensureFio(q).selected[index] = value;
}

function fioValue(q, index) {
  return answers.value[q.id]?.selected?.[index] || '';
}

// Подпись поля данных, если методист не задал свой текст.
function dataLabel(q) {
  return {
    fio: 'ФИО',
    certificate: 'Номер сертификата',
    date: 'Дата',
    email: 'Электронная почта',
    phone: 'Телефон',
    municipality: 'Муниципалитет',
    select: 'Значение из списка',
    checkbox: 'Подтверждение',
    textarea: 'Ответ',
    text: 'Ответ',
  }[q.type] || 'Данные участника';
}

// Согласие — тот же одиночный чекбокс, отдельные имена оставлены для шаблона.
function setConsent(q, checked) {
  setCheckbox(q, checked);
}

function isConsentChecked(q) {
  return isChecked(q);
}

// Порядок правых вариантов для вопроса-сопоставления: массив rightIdx,
// где позиция = leftIdx. Правильно, когда на позиции i стоит правый вариант i.
const matchOrder = ref({}); // { [qid]: number[] }

function ensureOrder(q) {
  if (!matchOrder.value[q.id]) {
    // исходный порядок: позиция i = правый вариант i (то есть «правильный»)
    matchOrder.value[q.id] = q.pairs_right.map((_, i) => i);
  }
  return matchOrder.value[q.id];
}

function moveMatch(q, pos, dir) {
  const order = ensureOrder(q);
  const target = pos + dir;
  if (target < 0 || target >= order.length) return;
  const tmp = order[pos];
  order[pos] = order[target];
  order[target] = tmp;
  // sync answers: на позиции i теперь правый order[i]
  syncMatches(q);
}

// Перетаскивание правого варианта (определение 2): переносим значение с позиции
// `from` на позицию `to`, остальные сдвигаются.
function moveMatchTo(q, from, to) {
  const order = ensureOrder(q);
  if (from === to || from < 0 || to < 0 || from >= order.length || to >= order.length) return;
  const moved = order.splice(from, 1)[0];
  order.splice(to, 0, moved);
  syncMatches(q);
}

// Состояние перетаскивания привязано к конкретному вопросу (qid), иначе при
// нескольких вопросах-сопоставлениях подсветка срабатывала бы на всех сразу.
const dragFrom = ref(null);   // { qid, pos }
const dragOver = ref(null);   // { qid, pos }

function onMatchDragStart(event, q, from) {
  dragFrom.value = { qid: q.id, pos: from };
  event.dataTransfer?.setData('text/plain', String(from));
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
}

function onMatchDragOver(event, q, to) {
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
  // Подсвечиваем только тот же вопрос и не ту же позицию, что тащим.
  if (!dragFrom.value || dragFrom.value.qid !== q.id) return;
  if (dragFrom.value.pos === to) {
    dragOver.value = null;
    return;
  }
  dragOver.value = { qid: q.id, pos: to };
}

function onMatchDragLeave(q, to) {
  if (dragOver.value && dragOver.value.qid === q.id && dragOver.value.pos === to) {
    dragOver.value = null;
  }
}

function onMatchDrop(event, q, to) {
  event.preventDefault();
  const from = dragFrom.value && dragFrom.value.qid === q.id ? dragFrom.value.pos : null;
  resetMatchDrag();
  if (from === null) return;
  moveMatchTo(q, from, to);
}

function onMatchDragEnd() {
  resetMatchDrag();
}

function resetMatchDrag() {
  dragFrom.value = null;
  dragOver.value = null;
}

// Помощники для шаблона: состояние применяется строго к нужному вопросу/позиции.
function isDragging(q, pos) {
  return !!dragFrom.value && dragFrom.value.qid === q.id && dragFrom.value.pos === pos;
}

function isDropTarget(q, pos) {
  return !!dragOver.value && dragOver.value.qid === q.id && dragOver.value.pos === pos;
}

function shuffleMatch(q) {
  const order = ensureOrder(q);
  // перемешиваем (Фишер–Йетс)
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [order[i], order[j]] = [order[j], order[i]];
  }
  // не оставляем случайно уже правильный порядок
  const n = order.length;
  let correct = true;
  for (let i = 0; i < n; i++) {
    if (order[i] !== i) { correct = false; break; }
  }
  if (correct && n > 1) {
    [order[0], order[1]] = [order[1], order[0]];
  }
  syncMatches(q);
}

// Перекладываем порядок в формат ответа: пары (leftIdx -> rightIdx).
function syncMatches(q) {
  const order = ensureOrder(q);
  const a = ensureAnswer(q.id);
  a.matches = {};
  order.forEach((rightIdx, leftIdx) => {
    a.matches[leftIdx] = rightIdx;
  });
}

async function load() {
  loading.value = true;
  error.value = '';
  dateDrafts.value = {};
  try {
    test.value = await api.getPublicTest(props.token);
    // для вопросов-сопоставлений сразу перемешиваем правые варианты,
    // чтобы порядок по умолчанию не был правильным, и синхронизируем ответ
    matchOrder.value = {};
    for (const q of test.value.questions) {
      if (q.type === 'match') {
        ensureOrder(q);
        shuffleMatch(q);
      }
    }
  } catch (e) {
    if (e.status === 404) {
      error.value = 'Тест снят с публикации или был удалён.';
    } else {
      error.value = e.message;
    }
  } finally {
    loading.value = false;
  }
}

// Поля данных участника показываются отдельной карточкой без нумерации,
// согласие — автоматически; нумеруются только обычные вопросы теста.
const dataFields = computed(() =>
  (test.value?.questions || []).filter((q) => q.is_data_field),
);
const legacyConsent = computed(() =>
  (test.value?.questions || []).find((q) => q.type === 'consent'),
);
const autoConsent = computed(() =>
  !!test.value?.pd_consent_required && !legacyConsent.value,
);
const regularQuestions = computed(() =>
  (test.value?.questions || []).filter((q) => !q.is_data_field && q.type !== 'consent'),
);
// В результате показываем только зачётные вопросы, нумеруя их подряд.
const scoredResults = computed(() =>
  (result.value?.results || []).filter((r) => r.points > 0),
);

// Опрос/заявка — в тесте нет ни одного зачётного вопроса. От этого зависит
// подпись кнопки отправки: «Завершить тест» или «Отправить».
const isSurvey = computed(() =>
  !(test.value?.questions || []).some((q) => (q.points ?? 1) > 0),
);

// Описание — обычный текст с простой разметкой **жирный** / *курсив*.
// Сначала экранируем HTML (защита от XSS), затем превращаем маркеры в теги.
// Переносы строк и отступы сохраняет CSS (white-space: pre-wrap).
const renderedDescription = computed(() => {
  const raw = test.value?.description || '';
  if (!raw) return '';
  const escaped = raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
  return escaped
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>');
});

// Отвечен ли вопрос. Логика общая для проверки отправки и для подсказки
// «какое поле не заполнено», чтобы не расходились.
function isAnswered(q, a) {
  if (!a) return false;
  if (q.type === 'match') {
    // все правые варианты расставляются по позициям — считаем отвеченным,
    // если варианты вообще есть
    return q.pairs_left.length > 0;
  }
  if (q.type === 'fio') {
    // ФИО: обязательны фамилия и имя, отчество — по желанию.
    const parts = Array.isArray(a.selected) ? a.selected : [];
    return !!parts[0]?.trim() && !!parts[1]?.trim();
  }
  if (q.type === 'phone') {
    // Маска не даёт ввести больше 10 цифр; для обязательного поля ждём все.
    return phoneDigits(a.selected?.[0] || '').length === 10;
  }
  if (q.type === 'certificate') {
    // В поле зафиксировано 86, участник вводит 8 цифр; в ответе — полные 10.
    return /^86\d{8}$/.test(String(a.selected?.[0] || ''));
  }
  if (q.type === 'date') {
    // В ответе хранится ISO только после полной существующей даты.
    return /^\d{4}-\d{2}-\d{2}$/.test(String(a.selected?.[0] || ''));
  }
  return a.selected.some((v) => (typeof v === 'string' ? v.trim() !== '' : true));
}

// Подпись поля для сообщения об ошибке: свой текст вопроса или стандартный.
function questionLabel(q) {
  return (q.text || dataLabel(q) || '').trim() || 'поле';
}

// Список того, что мешает отправке — чтобы не оставлять кнопку «молча серой».
function validationProblems() {
  const problems = [];
  if (!test.value) return ['тест ещё не загружен'];
  if (autoConsent.value && !consentGranted.value) {
    problems.push('согласие на обработку персональных данных');
  }
  for (const q of test.value.questions) {
    // Legacy-согласие обязательно, если в тесте есть поля ПДн, даже когда
    // методист снял у вопроса флаг «обязательный».
    const mustAnswer = q.required || (q.type === 'consent' && test.value.pd_consent_required);
    if (!mustAnswer) continue;
    if (!isAnswered(q, answers.value[q.id])) problems.push(questionLabel(q));
  }
  return problems;
}

async function submit() {
  error.value = '';
  // Страховка: пока была открыта капча, обязательное поле могли очистить.
  const problems = validationProblems();
  if (problems.length) {
    error.value = `Не отправлено — заполните: ${problems.join('; ')}.`;
    return;
  }
  submitting.value = true;
  try {
    const payload = {
      answers: Object.entries(answers.value).map(([qid, a]) => ({
        question_id: qid,
        selected: a.selected,
        matches: Object.entries(a.matches).map(([l, r]) => [Number(l), Number(r)]),
      })),
      pd_consent: consentGranted.value,
      captcha_token: captcha.value.token,
      captcha_answer: captcha.value.answer,
      captcha_honeypot: captcha.value.honeypot,
    };
    result.value = await api.submitAttempt(props.token, payload);
  } catch (e) {
    if (e.status === 404) {
      // Тест сняли с публикации или удалили, пока человек его проходил:
      // результат не сохраняется — проходимый тест уже неактуален.
      error.value = 'Тест снят с публикации или был удалён — результат не сохранён.';
      test.value = null;
    } else {
      error.value = e.message;
      // 429 — сработал лимит отправок с этого IP: показываем паузу.
      if (e.status === 429) {
        startCooldown(e.retryAfter || 30);
      }
      // Капча неверна/просрочена — обновляем задачу для повторной отправки.
      if (e.captchaRequired) {
        captcha.value = { token: null, answer: '', honeypot: null };
        captchaOpen.value = true;
        setTimeout(() => captchaBox.value?.refresh?.(), 0);
      }
    }
  } finally {
    submitting.value = false;
  }
}

onMounted(load);

// Если меняется token (переход /take/OLD -> /take/NEW в той же вкладке),
// компонент переиспользуется — нужно сбросить состояние и загрузить заново.
watch(
  () => props.token,
  () => {
    test.value = null;
    result.value = null;
    answers.value = {};
    dateDrafts.value = {};
    consentGranted.value = false;

    captcha.value = { token: null, answer: '', honeypot: null };
    captchaOpen.value = false;
    captchaBox.value?.reset?.();
    error.value = '';
    load();
  },
);
</script>

<style lang="css" src="./take.css" />

<template>
  <div class="take-page">
    <p v-if="loading">Загрузка…</p>
    <p v-if="error" class="take-error">{{ error }}</p>

    <div v-if="result" class="take-result">
      <!-- Зачётные вопросы: показываем результат и разбор только по ним. -->
      <template v-if="result.total > 0">
        <h1>Результат</h1>
        <div class="score-circle" :class="result.percent >= 60 ? 'score-pass' : 'score-fail'">
          {{ result.percent }}%
        </div>
        <p class="score-text">Баллы: {{ result.score }} из {{ result.total }}</p>
        <ul class="result-list">
          <li v-for="(r, i) in scoredResults" :key="r.question_id"
              :class="r.is_correct ? 'ok' : 'bad'">
            Вопрос {{ i + 1 }}: {{ r.is_correct ? 'верно' : 'неверно' }}
          </li>
        </ul>
      </template>
      <!-- Тест без зачётных вопросов: только сбор данных. -->
      <template v-else>
        <h1 class="thanks-title">Спасибо!</h1>
        <p class="score-text">Ответы отправлены.</p>
      </template>

      <!-- Сертификат приходит только в этом ответе: публичной ссылки нет. -->
      <div v-if="result.certificate" class="take-certificate">
        <img
          class="take-certificate-img"
          :src="result.certificate"
          alt="Сертификат участника"
        />
        <a
          class="take-certificate-download"
          :href="result.certificate"
          download="sertifikat.png"
        >Скачать сертификат</a>
        <p class="take-certificate-note">
          Сертификат показывается один раз — сохраните его сейчас. После закрытия
          страницы получить его снова по ссылке нельзя.
        </p>
      </div>
    </div>

    <template v-else-if="test">
      <!-- Обои: статичный баннер в начале теста, перед названием. -->
      <img class="take-wallpaper" src="/cover-vk-1590x530.png" alt="" />

      <div class="take-header">
        <h1>{{ test.title }}</h1>
        <p v-if="test.description" class="take-desc" v-html="renderedDescription"></p>
      </div>

      <!-- Обложка теста: между описанием и данными участника. -->
      <img
        v-if="test.cover_media_url"
        class="take-cover"
        :src="test.cover_media_url"
        alt="Обложка теста"
      />

      <!-- Данные участника: компактная карточка без нумерации. -->
      <section v-if="dataFields.length" class="take-data-card">
        <h2 class="take-data-title">Данные участника</h2>
        <div class="take-data-grid">
          <div
            v-for="q in dataFields"
            :key="q.id"
            class="take-data-field"
            :class="{ 'take-data-field--wide': q.type === 'fio' || q.type === 'textarea' }"
          >
            <label class="take-data-label">
              {{ q.text || dataLabel(q) }}
              <span v-if="q.required" class="take-required" title="Обязательное поле">*</span>
            </label>

            <!-- ФИО: фамилия, имя, отчество -->
            <div v-if="q.type === 'fio'" class="take-fio-grid">
              <input
                class="take-text-input" type="text" placeholder="Фамилия"
                autocomplete="family-name" maxlength="30"
                :value="fioValue(q, 0)" @input="setFio(q, 0, $event.target.value)"
              />
              <input
                class="take-text-input" type="text" placeholder="Имя"
                autocomplete="given-name" maxlength="30"
                :value="fioValue(q, 1)" @input="setFio(q, 1, $event.target.value)"
              />
              <input
                class="take-text-input" type="text" placeholder="Отчество (если есть)"
                autocomplete="additional-name" maxlength="30"
                :value="fioValue(q, 2)" @input="setFio(q, 2, $event.target.value)"
              />
            </div>

            <!-- Номер сертификата ПФДО: 86 зафиксировано, вводятся 8 цифр -->
            <div v-else-if="q.type === 'certificate'" class="take-fixed-input">
              <span class="take-fixed-prefix">86</span>
              <input
                class="take-fixed-field" type="text" inputmode="numeric" autocomplete="off"
                maxlength="20" placeholder="12345678"
                :value="certificateTailValue(q)" @input="onCertificateInput(q, $event)"
              />
            </div>

            <!-- Дата: показываем ДД.ММ.ГГГГ, в ответ сохраняем ISO -->
            <input
              v-else-if="q.type === 'date'" class="take-text-input" type="text"
              inputmode="numeric" autocomplete="off" maxlength="10"
              placeholder="ДД.ММ.ГГГГ"
              :value="dateDisplay(q)" @input="onDateInput(q, $event)"
            />

            <!-- Email -->
            <input
              v-else-if="q.type === 'email'" class="take-text-input" type="email"
              autocomplete="email" maxlength="254" placeholder="name@example.com"
              @input="setText(q, $event.target.value)"
            />

            <!-- Телефон: +7 уже введён, дальше только цифры с маской -->
            <div v-else-if="q.type === 'phone'" class="take-fixed-input">
              <span class="take-fixed-prefix">+7</span>
              <input
                class="take-fixed-field" type="tel" inputmode="numeric"
                autocomplete="tel" maxlength="32" placeholder="(___) ___-__-__"
                :value="phoneDisplay(q)"
                @input="onPhoneInput(q, $event)"
                @keydown="onPhoneKeydown(q, $event)"
              />
            </div>

            <!-- Список / муниципалитет -->
            <select
              v-else-if="q.type === 'select' || q.type === 'municipality'"
              class="take-text-input" @change="setText(q, $event.target.value)"
            >
              <option value="">
                {{ q.type === 'municipality' ? 'Выберите муниципалитет' : 'Выберите значение' }}
              </option>
              <option v-for="option in (q.options || [])" :key="option" :value="option">
                {{ option }}
              </option>
            </select>

            <!-- Чекбокс -->
            <label v-else-if="q.type === 'checkbox'" class="take-consent-label">
              <input
                type="checkbox" :checked="isChecked(q)"
                @change="setCheckbox(q, $event.target.checked)"
              />
              <span>Да</span>
            </label>

            <!-- Многострочный ответ -->
            <textarea
              v-else-if="q.type === 'textarea'" class="take-text-input take-textarea"
              rows="3" maxlength="2000"
              @input="setText(q, $event.target.value)"
            ></textarea>

            <!-- Свободный ответ -->
            <input
              v-else class="take-text-input" type="text" maxlength="2000"
              @input="setText(q, $event.target.value)"
            />
          </div>
        </div>
      </section>

      <!-- Согласие появляется автоматически, если в тесте есть поля ПДн. -->
      <div v-if="autoConsent" class="take-question take-consent-question">
        <div class="take-qtext">
          Согласие на обработку персональных данных
          <span class="take-required" title="Обязательно">*</span>
        </div>
        <label class="take-consent-label">
          <input type="checkbox" v-model="consentGranted" />
          <span>
            Я даю согласие на обработку персональных данных в соответствии с
            <a :href="policyUrl" target="_blank" rel="noopener noreferrer">Политикой
            в отношении обработки персональных данных</a>
          </span>
        </label>
      </div>

      <!-- Старый вопрос-согласие: читаем тесты, созданные до автосогласия. -->
      <div v-if="legacyConsent" class="take-question take-consent-question">
        <div class="take-qtext">
          Согласие на обработку персональных данных
          <span v-if="legacyConsent.required" class="take-required" title="Обязательный вопрос">*</span>
        </div>
        <label class="take-consent-label">
          <input
            type="checkbox" :checked="isConsentChecked(legacyConsent)"
            @change="setConsent(legacyConsent, $event.target.checked)"
          />
          <span>
            {{ legacyConsent.text || 'Я даю согласие на обработку персональных данных в соответствии с' }}
            <a :href="policyUrl" target="_blank" rel="noopener noreferrer">Политикой
            в отношении обработки персональных данных</a>
          </span>
        </label>
      </div>

      <div class="take-question" v-for="(q, qi) in regularQuestions" :key="q.id">
        <div class="take-qtext">
          <span class="take-qnum">{{ qi + 1 }}.</span>
          <template v-if="q.type === 'match'">Сопоставьте значения:</template>
          <template v-else>{{ q.text || 'Вопрос ' + (qi + 1) }}</template>
          <span v-if="q.required" class="take-required" title="Обязательный вопрос">*</span>
        </div>

        <div v-if="q.image_urls && q.image_urls.length" class="take-qimages">
          <ImageCarousel :urls="q.image_urls" />
        </div>

        <!-- один правильный -->
        <div v-if="q.type === 'one'" class="take-options">
          <label v-for="a in q.answers" :key="a.id" class="take-option">
            <input type="radio" :name="'q-' + q.id" @change="toggleSingle(q, a.id)" />
            <span>{{ a.text }}</span>
          </label>
        </div>

        <!-- несколько правильных -->
        <div v-else-if="q.type === 'some'" class="take-options">
          <label v-for="a in q.answers" :key="a.id" class="take-option">
            <input type="checkbox" @change="toggleMultiple(q, a.id)" />
            <span>{{ a.text }}</span>
          </label>
        </div>

        <!-- текст -->
        <div v-else-if="q.type === 'text'" class="take-options">
          <input class="take-text-input" type="text" maxlength="2000" placeholder="Ваш ответ"
                 @input="setText(q, $event.target.value)" />
        </div>

        <!-- многострочный ответ -->
        <div v-else-if="q.type === 'textarea'" class="take-options">
          <textarea class="take-text-input take-textarea" rows="3" maxlength="2000"
                    placeholder="Ваш ответ"
                    @input="setText(q, $event.target.value)"></textarea>
        </div>

        <!-- дата: показываем ДД.ММ.ГГГГ, в ответ сохраняем ISO -->
        <div v-else-if="q.type === 'date'" class="take-options">
          <input class="take-text-input" type="text" inputmode="numeric"
                 autocomplete="off" maxlength="10" placeholder="ДД.ММ.ГГГГ"
                 :value="dateDisplay(q)" @input="onDateInput(q, $event)" />
        </div>

        <!-- электронная почта -->
        <div v-else-if="q.type === 'email'" class="take-options">
          <input class="take-text-input" type="email" autocomplete="email" maxlength="254"
                 placeholder="name@example.com"
                 @input="setText(q, $event.target.value)" />
        </div>

        <!-- телефон -->
        <div v-else-if="q.type === 'phone'" class="take-options">
          <div class="take-fixed-input">
            <span class="take-fixed-prefix">+7</span>
            <input class="take-fixed-field" type="tel" inputmode="numeric"
                   autocomplete="tel" maxlength="32" placeholder="(___) ___-__-__"
                   :value="phoneDisplay(q)"
                   @input="onPhoneInput(q, $event)"
                   @keydown="onPhoneKeydown(q, $event)" />
          </div>
        </div>

        <!-- выбор одного значения из списка -->
        <div v-else-if="q.type === 'select'" class="take-options">
          <select class="take-text-input" @change="setText(q, $event.target.value)">
            <option value="">Выберите значение</option>
            <option v-for="option in (q.options || [])" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </div>

        <!-- муниципалитет ХМАО — фиксированный список с сервера -->
        <div v-else-if="q.type === 'municipality'" class="take-options">
          <select class="take-text-input" @change="setText(q, $event.target.value)">
            <option value="">Выберите муниципалитет</option>
            <option v-for="option in (q.options || [])" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </div>

        <!-- одиночный чекбокс -->
        <div v-else-if="q.type === 'checkbox'" class="take-checkbox-question">
          <label class="take-consent-label">
            <input
              type="checkbox"
              :checked="isChecked(q)"
              @change="setCheckbox(q, $event.target.checked)"
            />
            <span>Да</span>
          </label>
        </div>

        <!-- сопоставление (перестановка перетаскиванием или стрелками) -->
        <div v-else-if="q.type === 'match'" class="take-match">
          <p class="take-match-hint">
            Перетащите правые значения мышкой в нужном порядке (или используйте кнопки ▲ ▼)
          </p>
          <div
            class="take-match-row"
            v-for="(left, pos) in q.pairs_left"
            :key="pos"
            :class="{ 'take-match-row--over': isDropTarget(q, pos) }"
            @dragover="onMatchDragOver($event, q, pos)"
            @dragleave="onMatchDragLeave(q, pos)"
            @drop="onMatchDrop($event, q, pos)"
          >
            <div class="take-match-left">
              <span class="take-match-pos">{{ pos + 1 }}.</span>
              {{ left }}
            </div>
            <div class="take-match-right">
              <span
                class="take-match-handle"
                :class="{ 'take-match-handle--dragging': isDragging(q, pos) }"
                draggable="true"
                title="Перетащить"
                aria-label="Перетащить значение"
                @dragstart="onMatchDragStart($event, q, pos)"
                @dragend="onMatchDragEnd"
              >⠿</span>
              <span
                class="take-match-value"
                :class="{ 'take-match-value--dragging': isDragging(q, pos) }"
                draggable="true"
                @dragstart="onMatchDragStart($event, q, pos)"
                @dragend="onMatchDragEnd"
              >{{ q.pairs_right[matchOrder[q.id][pos]] }}</span>
              <div class="take-match-buttons">
                <button type="button" class="take-arrow" :disabled="pos === 0"
                        title="Выше" @click="moveMatch(q, pos, -1)">▲</button>
                <button type="button" class="take-arrow" :disabled="pos === q.pairs_left.length - 1"
                        title="Ниже" @click="moveMatch(q, pos, 1)">▼</button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="captchaOpen" class="take-captcha">
        <CaptchaBox ref="captchaBox" @change="onCaptchaChange" />
      </div>

      <!-- Дублируем ошибку у кнопки: после неудачной отправки пользователь
           остаётся внизу, а верхнее сообщение может быть за пределами экрана. -->
      <p v-if="error" class="take-error take-error--anchor" role="alert">{{ error }}</p>

      <div class="take-submit">
        <button v-if="!captchaOpen" :disabled="cooldown > 0" @click="openCaptcha">
          <template v-if="cooldown > 0">Подождите {{ cooldown }} с</template>
          <template v-else>{{ isSurvey ? 'Отправить' : 'Завершить тест' }}</template>
        </button>
        <template v-else>
          <button
            :disabled="submitting || cooldown > 0 || !captcha.token || !captcha.answer"
            @click="submit">
            <template v-if="submitting">Проверка…</template>
            <template v-else-if="cooldown > 0">Подождите {{ cooldown }} с</template>
            <template v-else>{{ isSurvey ? 'Отправить' : 'Отправить результат' }}</template>
          </button>
          <button type="button" class="take-cancel" :disabled="submitting" @click="closeCaptcha">
            Отмена
          </button>
        </template>
      </div>
      <p class="take-hint"><span class="take-required">*</span> — обязательный вопрос</p>
    </template>
  </div>
</template>
