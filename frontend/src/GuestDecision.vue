<script setup lang="ts">
import { ref } from "vue";
import type { Decision } from "./useSession";

defineProps<{ count: number; busy: boolean; error: string }>();
defineEmits<{ decide: [decision: Decision] }>();
const confirming = ref(false);
</script>

<template>
  <section role="dialog" aria-labelledby="decision-title">
    <div class="count">Гостевых записей — {{ count }}</div>
    <h2 id="decision-title">
      {{
        confirming ? "Удалить гостевые записи?" : "Перенести записи в аккаунт?"
      }}
    </h2>
    <template v-if="confirming">
      Все гостевые записи будут удалены без возможности восстановления. Записи в
      аккаунте сохранятся.
    </template>
    <template v-else>
      Гостевые записи за все дни добавятся к записям в аккаунте. Если продолжить
      без переноса, мы попросим подтвердить удаление.
    </template>
    <div v-if="error" role="alert">{{ error }}</div>
    <div class="actions">
      <template v-if="confirming">
        <button :disabled="busy" @click="confirming = false">Отмена</button>
        <button
          class="danger"
          :disabled="busy"
          @click="$emit('decide', { action: 'discard', confirmed: true })"
        >
          Да, удалить гостевые записи
        </button>
      </template>
      <template v-else>
        <button
          class="primary"
          :disabled="busy"
          @click="$emit('decide', { action: 'transfer' })"
        >
          Перенести в аккаунт
        </button>
        <button :disabled="busy" @click="confirming = true">
          Продолжить без переноса
        </button>
      </template>
    </div>
  </section>
</template>

<style scoped>
section {
  max-width: 570px;
  margin: 6vh auto;
}
.count {
  font-size: 14px;
  color: #206e4e;
  margin-bottom: 12px;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 24px;
}
.danger {
  background: #a12719;
  color: white;
}
[role="alert"] {
  color: #a12719;
  margin-top: 16px;
}
</style>
