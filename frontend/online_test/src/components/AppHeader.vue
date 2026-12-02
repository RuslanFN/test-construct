<script setup>
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { authState, logout } from '../auth';
import logoUrl from '../assets/icon-192.png';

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
        <RouterLink :to="{ name: 'profile' }" class="header-link">Тесты</RouterLink>
        <RouterLink :to="{ name: 'certificates' }" class="header-link">Сертификаты</RouterLink>
        <RouterLink v-if="isAdmin" :to="{ name: 'admin' }" class="header-link">Админ-панель</RouterLink>
        <RouterLink v-if="userLabel" :to="{ name: 'account' }" class="header-user">
          {{ userLabel }}
        </RouterLink>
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
  /* Явно во всю ширину, чтобы шапка никогда не сжималась по содержимому. */
  width: 100%;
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
  /* Тот же контейнер, что и у страниц — края шапки и контента совпадают. */
  max-width: var(--app-max-width, 1100px);
  margin: 0 auto;
  /* border-box как у контейнеров страниц: max-width и отступы считаются одинаково. */
  box-sizing: border-box;
  padding: 12px 15px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  /* Перенос вместо обрезки на узких экранах. */
  flex-wrap: wrap;
  gap: 8px 16px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 18px;
  font-weight: 700;
  color: #3661f4;
  cursor: pointer;
  user-select: none;
}
.brand span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.brand-logo {
  height: 28px;
  width: auto;
  display: block;
}
.header-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.header-user {
  font-size: 14px;
  color: #475569;
  font-weight: 500;
  /* Подпись пользователя — ссылка на страницу «Профиль». */
  text-decoration: none;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: color 0.15s ease;
}
.header-user:hover { color: #3661f4; text-decoration: underline; }
.header-link {
  padding: 8px 14px;
  font-size: 14px;
  font-weight: 600;
  color: #3661f4;
  background: rgba(54, 97, 244, 0.08);
  border: 1px solid rgba(54, 97, 244, 0.3);
  border-radius: 8px;
  text-decoration: none;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}
.header-link:hover {
  /* Цвет задаём явно: глобальный a:hover в style.css иначе перекрасит текст
     и он сольётся с фоном кнопки. */
  color: #2b52d6;
  background: rgba(54, 97, 244, 0.15);
}
/* Активная страница выделяется сплошной заливкой. */
.header-link.router-link-active {
  color: #fff;
  background: #3661f4;
  border-color: #3661f4;
}
.header-link.router-link-active:hover {
  color: #fff;
  background: #2b52d6;
  border-color: #2b52d6;
}
/* Фокус: рамка + читаемый текст на своём фоне (белый на заливке, синий на прозрачном). */
.header-link:focus-visible {
  outline: 2px solid #2b52d6;
  outline-offset: 2px;
  color: #2b52d6;
}
.header-link.router-link-active:focus-visible {
  outline-color: #1e3fae;
  color: #fff;
}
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
/* Подпись пользователя на странице «Профиль» — та же синяя подсветка. */
.header-user.router-link-active {
  color: #3661f4;
  font-weight: 600;
}
@media (max-width: 640px) {
  /* Горизонтальный отступ = 15px, как у контейнеров страниц (не менять). */
  .app-header-inner { padding: 10px 15px; }
  .header-right { gap: 8px; }
  .brand { font-size: 16px; }
}
</style>
