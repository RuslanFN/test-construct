<script setup>
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { authState, logout } from '../auth';
import logoUrl from '../assets/icon-192.png';

const route = useRoute();
const router = useRouter();

const userLabel = computed(() => {
  const u = authState.user;
  if (!u) return '';
  return [u.last_name, u.first_name].filter(Boolean).join(' ') || u.username;
});

const isAdmin = computed(() => authState.user?.role === 'admin');

async function doLogout() {
  await logout();
  router.push({ name: 'login' });
}
</script>

<template>
  <header class="app-header">
    <div class="app-header-inner">
      <div class="brand" @click="router.push({ name: 'profile' })">
        <img class="brand-logo" :src="logoUrl" alt="Логотип" />
        <span>Онлайн-тесты</span>
      </div>
      <div class="header-right">
        <RouterLink
          v-if="route.name === 'profile'"
          :to="{ name: 'editor', params: { id: 'new' } }"
          class="new-test-btn"
        >
          + Новый тест
        </RouterLink>
        <RouterLink :to="{ name: 'certificates' }" class="certificates-link">
          Сертификаты
        </RouterLink>
        <RouterLink v-if="isAdmin" :to="{ name: 'admin' }" class="admin-link">Админ-панель</RouterLink>
        <span class="header-user" v-if="userLabel">{{ userLabel }}</span>
        <button class="logout-btn" @click="doLogout">Выйти</button>
      </div>
    </div>
  </header>
</template>

<style>
.app-header {
  position: sticky;
  top: 0;
  z-index: 100;
  background: #ffffff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}
.app-header::after {
  content: '';
  display: block;
  height: 3px;
  background: linear-gradient(90deg, #fa7c30 0%, #01d356 30%, #199ad9 60%, #454af8 100%);
}
.app-header-inner {
  max-width: 900px;
  margin: 0 auto;
  padding: 12px 15px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 18px;
  font-weight: 700;
  color: #fa7c30;
  cursor: pointer;
  user-select: none;
}
.brand-logo {
  height: 28px;
  width: auto;
  display: block;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.header-user {
  font-size: 14px;
  color: #475569;
  font-weight: 500;
}
.new-test-btn {
  padding: 8px 16px;
  font-size: 14px;
  font-weight: 600;
  color: #fff;
  background: #fa7c30;
  border: none;
  border-radius: 8px;
  cursor: pointer;
  text-decoration: none;
  transition: background-color 0.15s ease;
}
.new-test-btn:hover { background: #e66a1f; }
.logout-btn {
  padding: 8px 16px;
  font-size: 14px;
  font-weight: 600;
  color: #dc2626;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
  cursor: pointer;
}
.logout-btn:hover { background: #fee2e2; }
.delete-account-btn {
  padding: 8px 14px;
  font-size: 13px;
  font-weight: 500;
  color: #64748b;
  background: transparent;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  cursor: pointer;
}
.delete-account-btn:hover { background: #f8fafc; color: #dc2626; border-color: #fecaca; }
.admin-link {
  padding: 8px 14px;
  font-size: 14px;
  font-weight: 600;
  color: #3661f4;
  background: rgba(54, 97, 244, 0.08);
  border: 1px solid rgba(54, 97, 244, 0.3);
  border-radius: 8px;
  text-decoration: none;
  transition: background-color 0.15s ease;
}
.admin-link:hover { background: rgba(54, 97, 244, 0.15); }
.certificates-link {
  padding: 8px 14px;
  font-size: 14px;
  font-weight: 600;
  color: #c2570a;
  background: rgba(250, 124, 48, 0.08);
  border: 1px solid rgba(250, 124, 48, 0.3);
  border-radius: 8px;
  text-decoration: none;
  transition: background-color 0.15s ease;
}
.certificates-link:hover { background: rgba(250, 124, 48, 0.16); }
</style>
