<style lang="css" src="./profile.css" />
<script setup>
import { computed } from 'vue';
import { authState } from '../auth';

// Данные пользователя вынесены на отдельную страницу «Профиль».
// В шапке на неё ведёт ссылка с подписью пользователя.
const user = computed(() => authState.user);
</script>

<template>
  <div class="profile-page">
    <div class="profile-actions-top">
      <h2>Профиль</h2>
    </div>
    <div class="profile-info" v-if="user">
      <div class="profile-item">
        <span class="profile-label">имя пользователя</span>
        <span class="profile-value">{{ user.username }}</span>
      </div>
      <div class="profile-item">
        <span class="profile-label">Фамилия</span>
        <span class="profile-value">{{ user.last_name }}</span>
      </div>
      <div class="profile-item">
        <span class="profile-label">Имя</span>
        <span class="profile-value">{{ user.first_name }}</span>
      </div>
      <div class="profile-item">
        <span class="profile-label">Почта</span>
        <span class="profile-value">{{ user.email }}</span>
      </div>
    </div>
  </div>
</template>
