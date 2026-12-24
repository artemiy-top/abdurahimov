<script setup lang="ts">
import { onMounted, provide, ref, watch } from "vue";
import { checkHealth, type Health } from "./health";
import { useSession, type Access } from "./useSession";
import { diaryKey, localDate } from "./useDiary";
import AccountForm from "./AccountForm.vue";
import GuestDecision from "./GuestDecision.vue";
import ProductSearch from "./ProductSearch.vue";

const {
  session,
  busy,
  error,
  logoutFailed,
  revision,
  watchTabs,
  expired,
  refresh: refreshSession,
  open,
  logout,
  authenticate,
  decide,
} = useSession();
const access = ref<Access>();
const date = ref(localDate());
provide(diaryKey, { date, expired, refreshSession });
function show(form?: Access) {
  access.value = form;
  error.value = "";
}
watch(revision, () => {
  access.value = undefined;
  if (!session.value) date.value = localDate();
});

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
onMounted(() => {
  watchTabs();
  void open();
  void refresh();
});
</script>

<template>
  <header>
    <div class="wrap row">
      <RouterLink class="brand" to="/diary">Protein</RouterLink>
      <nav v-if="session && session.mode !== 'pending'" aria-label="Разделы">
        <RouterLink to="/diary">Дневник</RouterLink>
        <RouterLink to="/reports">Отчёты</RouterLink>
      </nav>
      <div v-if="session?.mode === 'guest'" class="row">
        <button :disabled="busy" @click="show('login')">Войти</button>
        <button class="primary" :disabled="busy" @click="show('register')">
          Регистрация
        </button>
      </div>
      <div v-else-if="session?.mode === 'account'" class="row">
        <span>Личный аккаунт</span>
        <button :disabled="busy" @click="logout">Выйти</button>
      </div>
    </div>
  </header>
  <main class="wrap">
    <GuestDecision
      v-if="session?.mode === 'pending'"
      :key="revision"
      :count="session.guest_count"
      :busy="busy"
      :error="error"
      @decide="decide"
    />
    <template v-else-if="session">
      <div v-if="session.mode === 'guest'" class="guest">
        Гостевой режим · Дневник доступен до закрытия браузера или 24 часов
        бездействия.
      </div>
      <RouterView :key="revision" />
      <AccountForm
        v-if="access"
        :access="access"
        :error="error"
        :busy="busy"
        @close="show()"
        @switch="show"
        @submit="authenticate"
      />
    </template>
    <template v-else>
      <section v-if="busy" role="status">Проверяем сессию…</section>
      <template v-else>
        <section class="row" role="alert">
          {{ error }}
          <button v-if="logoutFailed" @click="logout">Повторить выход</button>
          <button v-else @click="open">Открыть дневник</button>
        </section>
        <ProductSearch disabled />
      </template>
    </template>
    <footer class="row">
      <span role="status" :class="state">{{ messages[state] }}</span>
      <button :disabled="state === 'checking'" @click="refresh">
        Проверить связь
      </button>
    </footer>
  </main>
</template>

<style scoped>
.guest {
  color: #52665e;
  font-size: 14px;
}
</style>
