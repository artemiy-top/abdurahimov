<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, useTemplateRef } from "vue";
import { validPassword, type Access } from "./useSession";

const props = defineProps<{ access: Access; busy: boolean; error: string }>();
const emit = defineEmits<{
  close: [];
  switch: [access: Access];
  submit: [access: Access, email: string, password: string];
}>();
const dialog = useTemplateRef("dialog");
const email = ref("");
const password = ref("");
const register = computed(() => props.access === "register");
const valid = computed(() => validPassword(password.value, props.access));
onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => dialog.value?.close());

function submit() {
  if (!valid.value || props.busy) return;
  emit("submit", props.access, email.value, password.value);
  password.value = "";
}
function switchMode() {
  password.value = "";
  emit("switch", register.value ? "login" : "register");
}
</script>
<template>
  <dialog
    ref="dialog"
    aria-labelledby="access-title"
    @cancel.prevent="!busy && $emit('close')"
  >
    <div class="row">
      <h2 id="access-title">
        {{ register ? "Регистрация" : "Вход в аккаунт" }}
      </h2>
      <button :disabled="busy" aria-label="Закрыть" @click="$emit('close')">
        ×
      </button>
    </div>
    <div class="hint">
      {{
        register
          ? "Все гостевые записи сохранятся в новом аккаунте."
          : "После входа вы сможете выбрать, что делать с гостевыми записями."
      }}
    </div>
    <form @submit.prevent="submit">
      <label
        >Электронная почта
        <input
          v-model="email"
          name="email"
          type="email"
          autocomplete="username"
          required
          :disabled="busy"
        />
      </label>
      <label
        >Пароль
        <input
          v-model="password"
          name="password"
          type="password"
          :autocomplete="register ? 'new-password' : 'current-password'"
          aria-describedby="password-help"
          required
          :disabled="busy"
        />
      </label>
      <div
        id="password-help"
        class="hint"
        :class="{ warning: password && !valid }"
      >
        {{
          register
            ? "От 15 до 128 символов. Нужен хотя бы один символ кроме пробела."
            : "До 128 символов"
        }}
      </div>
      <div v-if="error" role="alert">{{ error }}</div>
      <button class="primary" :disabled="busy || !valid || !email.trim()">
        {{ busy ? "Отправляем…" : register ? "Создать аккаунт" : "Войти" }}
      </button>
    </form>
    <button class="switch" :disabled="busy" @click="switchMode">
      {{ register ? "Уже есть аккаунт? Войти" : "Создать аккаунт" }}
    </button>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(94vw, 435px);
  color: inherit;
  border: none;
  border-radius: 22px;
  padding: clamp(16px, 4vw, 28px);
}
dialog::backdrop {
  background: #0b21199c;
}
h2 {
  margin: 0;
}
form,
label {
  display: grid;
  gap: 8px;
}
label,
form,
.primary {
  margin-top: 10px;
}
.hint {
  font-size: 14px;
  color: #52665e;
  margin-top: 8px;
}
.warning,
[role="alert"] {
  color: #a12719;
}
.switch {
  width: 100%;
  margin-top: 8px;
  border-color: transparent;
  text-decoration: underline;
}
</style>
