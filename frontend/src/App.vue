<script setup lang="ts">
import { onMounted, ref } from "vue";
import { checkHealth, type Health } from "./health";

const messages = {
  checking: "Проверяем подключение…",
  connected: "Сервер и база данных доступны",
  unavailable: "Сервер доступен, база данных не отвечает",
  offline: "Нет ответа от API",
};
const state = ref<Health | "checking">("checking");

async function refresh() {
  state.value = "checking";
  state.value = await checkHealth();
}
onMounted(refresh);
</script>

<template>
  <header>
    <div class="wrap row">
      <RouterLink class="brand" to="/diary">Protein</RouterLink>
      <nav aria-label="Разделы">
        <RouterLink to="/diary">Дневник</RouterLink>
        <RouterLink to="/reports">Отчёты</RouterLink>
      </nav>
    </div>
  </header>
  <main class="wrap">
    <RouterView />
    <footer class="row">
      <span role="status" :class="state">{{ messages[state] }}</span>
      <button :disabled="state === 'checking'" @click="refresh">
        Проверить связь
      </button>
    </footer>
  </main>
</template>
