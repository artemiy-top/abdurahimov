<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, useTemplateRef } from "vue";
import { meals, type Entry, type Serving } from "./useDiary";
import type { Product } from "./useProductSearch";
import { normalizeGrams, summary } from "./nutrition";
import NutritionSummary from "./NutritionSummary.vue";

const props = defineProps<{
  item: Product | Entry;
  date: string;
  busy: boolean;
}>();
const emit = defineEmits<{ close: []; submit: [serving?: Serving] }>();
const entry = "version" in props.item ? props.item : undefined;
const dialog = useTemplateRef("dialog");
const weight = useTemplateRef("weight");
const day = ref(props.date);
const meal = ref<Serving["meal"]>(entry?.meal ?? "breakfast");
const input = ref(entry?.grams.replace(".", ",") ?? "100");
const grams = computed(() => normalizeGrams(input.value));
const confirmDelete = ref(false);

onMounted(() => {
  dialog.value?.showModal();
  weight.value?.select();
});
onBeforeUnmount(() => dialog.value?.close());
function submit() {
  if (!props.busy && day.value && grams.value)
    emit("submit", { grams: grams.value, date: day.value, meal: meal.value });
}
</script>

<template>
  <dialog
    ref="dialog"
    aria-labelledby="product-name"
    @cancel.prevent="!busy && $emit('close')"
  >
    <div class="row">
      <span>{{ entry ? "Изменить порцию" : "Новая порция" }}</span>
      <button aria-label="Закрыть" :disabled="busy" @click="$emit('close')">
        ×
      </button>
    </div>
    <h2 id="product-name">
      {{
        "version" in item
          ? item.display_name
          : item.name_ru || item.original_name
      }}
    </h2>
    <template v-if="confirmDelete">
      <div>Удалить эту порцию из дневника?</div>
      <div class="row actions">
        <button :disabled="busy" @click="confirmDelete = false">Отмена</button>
        <button class="danger" :disabled="busy" @click="$emit('submit')">
          Да, удалить
        </button>
      </div>
    </template>
    <form v-else @submit.prevent="submit">
      <div class="fields">
        <label
          >Вес, г<input
            ref="weight"
            v-model="input"
            type="text"
            inputmode="decimal"
            autocomplete="off"
            :aria-invalid="!grams"
            aria-describedby="hint"
            required
            :disabled="busy"
        /></label>
        <label
          >Приём пищи<select v-model="meal" :disabled="busy">
            <option v-for="(label, key) in meals" :key="key" :value="key">
              {{ label }}
            </option>
          </select></label
        >
        <label
          >Дата порции<input
            v-model="day"
            type="date"
            min="0001-01-01"
            max="9999-12-31"
            required
            :disabled="busy"
        /></label>
      </div>
      <div id="hint" aria-live="polite">
        <NutritionSummary
          v-if="grams"
          caption="КБЖУ порции"
          v-bind="summary(item.per_100g, grams)"
        />
        <div v-else class="danger">
          Укажите вес от 0,001 до 999 999,999 г, до трёх знаков после запятой.
        </div>
      </div>
      <div class="row actions">
        <button
          v-if="entry"
          type="button"
          class="danger"
          :disabled="busy"
          @click="confirmDelete = true"
        >
          Удалить
        </button>
        <button v-else type="button" :disabled="busy" @click="$emit('close')">
          Отмена
        </button>
        <button class="primary" :disabled="busy || !grams || !day">
          {{ busy ? "Обновляем…" : entry ? "Сохранить" : "Добавить" }}
        </button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
dialog {
  width: min(94vw, 610px);
  color: inherit;
  border: none;
  border-radius: 22px;
  padding: clamp(16px, 4vw, 28px);
}
dialog::backdrop {
  background: #0b21199c;
}
h2 {
  overflow-wrap: anywhere;
  margin: 12px 0 20px;
}
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
}
label {
  display: grid;
  gap: 4px;
}
#hint,
.actions {
  margin-top: 20px;
}
.danger {
  color: #a12719;
}
.summary {
  padding: 18px;
}
.summary :deep(dd) {
  font-size: 22px;
}
.primary {
  color: white;
  background: #19392e;
}
</style>
