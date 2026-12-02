<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api } from '../api';
import './certificates.css';

const route = useRoute();
const router = useRouter();

const editingId = ref(null);
const name = ref('');
const backgroundMediaId = ref(null);
const backgroundName = ref('');
const width = ref(1600);
const height = ref(1131);
const fields = ref([]);
const selectedIndex = ref(-1);
const loading = ref(true);
const saving = ref(false);
const uploading = ref(false);
const error = ref('');
const message = ref('');

const previewWrap = ref(null);
const containerWidth = ref(900);
let resizeObserver = null;

const scale = computed(() => {
  if (!width.value) return 1;
  return Math.min(1, Math.max(0.1, (containerWidth.value - 4) / width.value));
});

const backgroundUrl = computed(() => (
  backgroundMediaId.value ? api.mediaUrl(backgroundMediaId.value) : null
));

const canvasStyle = computed(() => ({
  width: `${width.value * scale.value}px`,
  height: `${height.value * scale.value}px`,
  backgroundImage: backgroundUrl.value ? `url(${backgroundUrl.value})` : 'none',
}));

const selectedField = computed(() => (
  selectedIndex.value >= 0 ? fields.value[selectedIndex.value] : null
));

const FIELD_LABELS = {
  fio: 'ФИО',
  result: 'Результат',
  date: 'Дата',
  test_title: 'Название теста',
  free: 'Свой текст',
};

function fieldLabel(field) {
  return FIELD_LABELS[field.key] || field.key;
}

function defaultField(key) {
  const centerX = Math.round(width.value / 2);
  const field = {
    key,
    text: '',
    x: centerX,
    y: Math.round(height.value * 0.45),
    font_size: Math.max(16, Math.round(height.value * 0.05)),
    color: '#1f2937',
    align: 'center',
    max_width: Math.round(width.value * 0.8),
    max_lines: 1,
    wrap: false,
    bold: false,
  };
  if (key === 'fio') {
    field.y = Math.round(height.value * 0.42);
    field.max_lines = 2;
    field.wrap = true;
  } else if (key === 'result') {
    field.y = Math.round(height.value * 0.58);
    field.bold = true;
  } else if (key === 'date') {
    field.y = Math.round(height.value * 0.82);
    field.font_size = Math.max(14, Math.round(height.value * 0.03));
  } else if (key === 'test_title') {
    field.y = Math.round(height.value * 0.2);
    field.font_size = Math.max(14, Math.round(height.value * 0.035));
  } else if (key === 'free') {
    field.text = 'Текст';
    field.font_size = Math.max(14, Math.round(height.value * 0.03));
  }
  return field;
}

function addField(key) {
  if (fields.value.length >= 20) return;
  fields.value.push(defaultField(key));
  selectedIndex.value = fields.value.length - 1;
}

function removeField() {
  if (selectedIndex.value < 0) return;
  fields.value.splice(selectedIndex.value, 1);
  selectedIndex.value = -1;
}

// ---------- предпросмотр (приближает серверный автоподбор шрифта) ----------

const measureCanvas = document.createElement('canvas');
const measureCtx = measureCanvas.getContext('2d');
const PREVIEW_FONT = "'DejaVu Sans', Arial, sans-serif";

function todayRu() {
  return new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Asia/Yekaterinburg',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  }).format(new Date());
}

function previewText(field) {
  if (field.key === 'free') return field.text || 'Свой текст';
  if (field.key === 'fio') return 'Иванов Иван Иванович';
  if (field.key === 'result') return '5 из 5 (100%)';
  if (field.key === 'date') return todayRu();
  if (field.key === 'test_title') return 'Название теста';
  return '';
}

function textWidth(text, size) {
  measureCtx.font = `${size}px ${PREVIEW_FONT}`;
  return measureCtx.measureText(text).width;
}

function wrapText(text, size, maxWidth) {
  const lines = [];
  for (const paragraph of String(text).split('\n')) {
    let line = '';
    for (const word of paragraph.split(' ')) {
      const candidate = line ? `${line} ${word}` : word;
      if (textWidth(candidate, size) <= maxWidth) {
        line = candidate;
        continue;
      }
      if (line) lines.push(line);
      if (textWidth(word, size) <= maxWidth) {
        line = word;
        continue;
      }
      let piece = '';
      for (const char of word) {
        if (textWidth(piece + char, size) <= maxWidth) piece += char;
        else {
          if (piece) lines.push(piece);
          piece = char;
        }
      }
      line = piece;
    }
    lines.push(line);
  }
  return lines;
}

function fittedLines(field) {
  const text = previewText(field);
  const maxWidth = Math.max(10, Number(field.max_width) || 100);
  const maxLines = field.wrap ? Math.max(1, Number(field.max_lines) || 1) : 1;
  const base = Math.max(8, Number(field.font_size) || 48);
  let best = null;
  let lo = 8;
  let hi = base;
  while (lo <= hi) {
    const mid = Math.floor((lo + hi) / 2);
    const lines = field.wrap ? wrapText(text, mid, maxWidth) : [text];
    if (lines.length <= maxLines && lines.every((line) => textWidth(line, mid) <= maxWidth)) {
      best = { size: mid, lines };
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  if (best) return best;
  let lines = field.wrap ? wrapText(text, 8, maxWidth) : [text];
  if (lines.length > maxLines) lines = lines.slice(0, maxLines);
  return { size: 8, lines };
}

function fieldStyle(field) {
  const fitted = fittedLines(field);
  // anchor: left — левый край, center — центр, right — правый край (как на сервере)
  let left = field.x;
  if (field.align === 'center') left = field.x - field.max_width / 2;
  else if (field.align === 'right') left = field.x - field.max_width;
  return {
    left: `${left * scale.value}px`,
    top: `${field.y * scale.value}px`,
    width: `${field.max_width * scale.value}px`,
    fontSize: `${fitted.size * scale.value}px`,
    color: field.color || '#1f2937',
    textAlign: field.align || 'left',
    fontWeight: field.bold ? 700 : 400,
  };
}

function fieldText(field) {
  return fittedLines(field).lines.join('\n');
}

function isPlaceholder(field) {
  return field.key === 'free' && !field.text;
}

// ---------- перетаскивание полей ----------

let drag = null;

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function startDrag(event, index) {
  if (event.button !== undefined && event.button !== 0) return;
  selectedIndex.value = index;
  const field = fields.value[index];
  drag = {
    index,
    startX: event.clientX,
    startY: event.clientY,
    origX: field.x,
    origY: field.y,
  };
  window.addEventListener('pointermove', onDragMove);
  window.addEventListener('pointerup', stopDrag);
  event.preventDefault();
}

function onDragMove(event) {
  if (!drag) return;
  const field = fields.value[drag.index];
  const currentScale = scale.value || 1;
  field.x = clamp(
    Math.round(drag.origX + (event.clientX - drag.startX) / currentScale),
    0,
    width.value,
  );
  field.y = clamp(
    Math.round(drag.origY + (event.clientY - drag.startY) / currentScale),
    0,
    height.value,
  );
}

function stopDrag() {
  drag = null;
  window.removeEventListener('pointermove', onDragMove);
  window.removeEventListener('pointerup', stopDrag);
}

// ---------- фон ----------

async function onBackgroundChange(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  uploading.value = true;
  error.value = '';
  try {
    const media = await api.uploadMedia(file);
    applyBackground(media);
  } catch (e) {
    error.value = e.message;
  } finally {
    uploading.value = false;
  }
}

function applyBackground(media) {
  let nextWidth = Number(media.width) || width.value;
  let nextHeight = Number(media.height) || height.value;
  // Сервер принимает холст 200..4000 px по каждой стороне.
  let factor = 1;
  if (nextWidth > 4000 || nextHeight > 4000) {
    factor = Math.min(4000 / nextWidth, 4000 / nextHeight);
  } else if (nextWidth < 200 || nextHeight < 200) {
    factor = Math.max(200 / nextWidth, 200 / nextHeight);
  }
  if (factor !== 1) {
    nextWidth = Math.round(nextWidth * factor);
    nextHeight = Math.round(nextHeight * factor);
  }
  // Экстремальные пропорции (например, 5000×100) после масштабирования всё
  // равно могут выйти за 200..4000 по одной стороне — сервер такой шаблон
  // отклонит. Подрезаем каждую сторону отдельно: фон всё равно вписывается
  // с обрезкой, поэтому точная пропорция холста не требуется.
  nextWidth = clamp(nextWidth, 200, 4000);
  nextHeight = clamp(nextHeight, 200, 4000);

  if (nextWidth !== width.value || nextHeight !== height.value) {
    const kx = nextWidth / width.value;
    const ky = nextHeight / height.value;
    for (const field of fields.value) {
      field.x = Math.round(field.x * kx);
      field.y = Math.round(field.y * ky);
      field.font_size = Math.max(8, Math.round(field.font_size * Math.min(kx, ky)));
      field.max_width = Math.max(40, Math.round(field.max_width * kx));
    }
    width.value = nextWidth;
    height.value = nextHeight;
  }
  backgroundMediaId.value = media.id;
  backgroundName.value = media.filename || 'фон';
}

function clearBackground() {
  backgroundMediaId.value = null;
  backgroundName.value = '';
}

// ---------- загрузка и сохранение ----------

async function load() {
  const routeId = route.params.id;
  editingId.value = routeId && routeId !== 'new' ? routeId : null;
  name.value = '';
  backgroundMediaId.value = null;
  backgroundName.value = '';
  width.value = 1600;
  height.value = 1131;
  fields.value = [];
  selectedIndex.value = -1;
  error.value = '';
  message.value = '';

  if (!editingId.value) {
    loading.value = false;
    return;
  }

  loading.value = true;
  try {
    const template = await api.getCertificate(editingId.value);
    name.value = template.name;
    backgroundMediaId.value = template.background_media_id;
    width.value = template.width;
    height.value = template.height;
    fields.value = (template.fields || []).map((field) => ({
      ...field,
      max_lines: field.max_lines || 1,
    }));
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

async function save() {
  error.value = '';
  message.value = '';
  if (!name.value.trim()) {
    error.value = 'Укажите название шаблона';
    return;
  }
  saving.value = true;
  try {
    const payload = {
      name: name.value.trim(),
      background_media_id: backgroundMediaId.value || null,
      width: width.value,
      height: height.value,
      fields: fields.value.map((field) => ({
        key: field.key,
        text: field.text || '',
        x: Math.round(field.x),
        y: Math.round(field.y),
        font_size: Math.round(field.font_size) || 48,
        color: field.color || '#1f2937',
        align: field.align || 'left',
        max_width: Math.round(field.max_width) || 600,
        max_lines: Math.max(1, Math.round(field.max_lines) || 1),
        wrap: !!field.wrap,
        bold: !!field.bold,
      })),
    };
    let saved;
    if (editingId.value) {
      saved = await api.updateCertificate(editingId.value, payload);
    } else {
      saved = await api.saveCertificate(payload);
      editingId.value = saved.id;
      router.replace({ name: 'certificate-editor', params: { id: saved.id } });
    }
    message.value = 'Сохранено';
  } catch (e) {
    error.value = e.message;
  } finally {
    saving.value = false;
  }
}

function back() {
  router.push({ name: 'certificates' });
}

onMounted(async () => {
  if (previewWrap.value) {
    resizeObserver = new ResizeObserver((entries) => {
      const next = entries[0]?.contentRect?.width;
      if (next) containerWidth.value = next;
    });
    resizeObserver.observe(previewWrap.value);
  }
  await load();
});

onBeforeUnmount(() => {
  if (resizeObserver) resizeObserver.disconnect();
  stopDrag();
});

watch(
  () => route.params.id,
  (next) => {
    // router.replace после создания шаблона не должен сбрасывать «Сохранено»
    if (next && next === editingId.value) return;
    load();
  },
);
</script>

<template>
  <div class="cert-editor-page">
    <div class="cert-editor-head">
      <div>
        <h1>{{ editingId ? 'Редактирование шаблона' : 'Новый шаблон сертификата' }}</h1>
        <p class="cert-sub">
          Загрузите фон и расставьте поля мышкой. Подставные значения (ФИО, баллы,
          дата, название теста) заменяются на сервере при выдаче сертификата.
        </p>
      </div>
      <button class="cert-secondary" type="button" @click="back">← К списку</button>
    </div>

    <p v-if="error" class="cert-error">{{ error }}</p>
    <p v-if="message" class="cert-message">{{ message }}</p>
    <p v-if="loading">Загрузка…</p>

    <div class="cert-editor-layout">
      <section class="cert-preview-panel">
        <label class="cert-name-field">
          Название шаблона
          <input
            type="text" maxlength="120" v-model="name"
            placeholder="Например, Сертификат участника"
          />
        </label>

        <div class="cert-bg-bar">
          <label class="cert-bg-label" :class="{ 'cert-bg-label--busy': uploading }">
            {{ uploading ? 'Загрузка…' : (backgroundUrl ? 'Заменить фон' : 'Загрузить фон') }}
            <input
              type="file" accept="image/png,image/jpeg,image/webp"
              :disabled="uploading" @change="onBackgroundChange"
            />
          </label>
          <button
            v-if="backgroundUrl" class="cert-secondary" type="button"
            @click="clearBackground"
          >Убрать фон</button>
          <span class="cert-bg-name">{{ backgroundName || `${width}×${height} px` }}</span>
        </div>

        <div class="cert-toolbar">
          <span>Добавить поле:</span>
          <button type="button" @click="addField('fio')">ФИО</button>
          <button type="button" @click="addField('result')">Результат</button>
          <button type="button" @click="addField('date')">Дата</button>
          <button type="button" @click="addField('test_title')">Название теста</button>
          <button type="button" @click="addField('free')">Свой текст</button>
        </div>

        <div ref="previewWrap" class="cert-preview-wrap">
          <div class="cert-canvas" :style="canvasStyle" @click.self="selectedIndex = -1">
            <div
              v-for="(field, index) in fields"
              :key="index"
              class="cert-field"
              :class="{
                'cert-field--selected': index === selectedIndex,
                'cert-field--placeholder': isPlaceholder(field),
              }"
              :style="fieldStyle(field)"
              @pointerdown="startDrag($event, index)"
            >{{ fieldText(field) }}</div>
          </div>
        </div>
      </section>

      <aside class="cert-props">
        <template v-if="selectedField">
          <h2>{{ fieldLabel(selectedField) }}</h2>

          <label v-if="selectedField.key === 'free'">
            Текст
            <input type="text" maxlength="500" v-model="selectedField.text" />
          </label>

          <label>
            Размер шрифта
            <input type="number" min="8" max="300" step="1" v-model.number="selectedField.font_size" />
          </label>

          <label>
            Цвет
            <input type="color" v-model="selectedField.color" />
          </label>

          <label>
            Выравнивание
            <select v-model="selectedField.align">
              <option value="left">по левому краю</option>
              <option value="center">по центру</option>
              <option value="right">по правому краю</option>
            </select>
          </label>

          <label>
            Ширина поля, px
            <input type="number" min="40" :max="width" step="1" v-model.number="selectedField.max_width" />
          </label>

          <div class="cert-props-row">
            <label>
              X, px
              <input type="number" min="0" :max="width" step="1" v-model.number="selectedField.x" />
            </label>
            <label>
              Y, px
              <input type="number" min="0" :max="height" step="1" v-model.number="selectedField.y" />
            </label>
          </div>

          <label class="inline">
            <input type="checkbox" v-model="selectedField.wrap" />
            Переносить по словам
          </label>

          <label v-if="selectedField.wrap">
            Строк не более
            <input type="number" min="1" max="6" step="1" v-model.number="selectedField.max_lines" />
          </label>

          <label class="inline">
            <input type="checkbox" v-model="selectedField.bold" />
            Жирный
          </label>

          <button class="cert-remove-field" type="button" @click="removeField">
            Удалить поле
          </button>
        </template>
        <p v-else class="cert-props-empty">
          Выберите поле на макете, чтобы изменить размер, цвет и выравнивание.
          Поля перетаскиваются мышкой (или пальцем на планшете).
        </p>
      </aside>
    </div>

    <!-- Дублируем результат сохранения у кнопки: при длинном макете верхнее
         сообщение остаётся за пределами экрана. -->
    <p v-if="error" class="cert-error" role="alert">{{ error }}</p>
    <p v-else-if="message" class="cert-message" role="status">{{ message }}</p>

    <div class="cert-editor-actions">
      <button class="cert-primary" type="button" :disabled="saving || loading" @click="save">
        {{ saving ? 'Сохранение…' : 'Сохранить шаблон' }}
      </button>
      <button class="cert-secondary" type="button" @click="back">К списку</button>
    </div>
  </div>
</template>
