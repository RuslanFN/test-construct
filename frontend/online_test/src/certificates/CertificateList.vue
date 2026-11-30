<script setup>
import { ref, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { api } from '../api';
import './certificates.css';

const router = useRouter();
const templates = ref([]);
const loading = ref(true);
const error = ref('');
const removing = ref(null);

async function load() {
  loading.value = true;
  error.value = '';
  try {
    templates.value = await api.certificates();
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}

function create() {
  router.push({ name: 'certificate-new' });
}

function edit(id) {
  router.push({ name: 'certificate-editor', params: { id } });
}

async function remove(template) {
  if (!confirm(`Удалить шаблон «${template.name}»? Тесты, к которым он привязан, останутся, но без сертификата.`)) {
    return;
  }
  removing.value = template.id;
  error.value = '';
  try {
    await api.deleteCertificate(template.id);
    await load();
  } catch (e) {
    error.value = e.message;
  } finally {
    removing.value = null;
  }
}

onMounted(load);
</script>

<template>
  <div class="certificates-page">
    <div class="cert-head">
      <div>
        <h1>Сертификаты</h1>
        <p class="cert-sub">
          Шаблоны видны только вам. Привяжите шаблон к тесту в конструкторе — участник
          получит сертификат один раз сразу после прохождения. Публичной ссылки на
          сертификат нет.
        </p>
      </div>
      <button class="cert-primary" @click="create">+ Новый шаблон</button>
    </div>

    <p v-if="error" class="cert-error">{{ error }}</p>
    <p v-if="loading">Загрузка…</p>
    <p v-else-if="templates.length === 0" class="cert-empty">
      Шаблонов пока нет. Создайте первый — загрузите фон или начните с чистого листа.
    </p>

    <div v-else class="cert-grid">
      <article v-for="template in templates" :key="template.id" class="cert-card">
        <div
          class="cert-card-preview"
          :style="template.background_url ? { backgroundImage: `url(${template.background_url})` } : null"
        >
          <span class="cert-card-fields">{{ template.fields_count }} пол.</span>
        </div>
        <div class="cert-card-body">
          <h2 :title="template.name">{{ template.name }}</h2>
          <p class="cert-card-meta">{{ template.width }}×{{ template.height }} px</p>
        </div>
        <div class="cert-card-actions">
          <button @click="edit(template.id)">Редактировать</button>
          <button
            class="danger"
            :disabled="removing === template.id"
            @click="remove(template)"
          >
            {{ removing === template.id ? 'Удаление…' : 'Удалить' }}
          </button>
        </div>
      </article>
    </div>
  </div>
</template>
