<script setup lang="ts">
import {
  computed,
  inject,
  nextTick,
  onMounted,
  shallowRef,
  useTemplateRef,
} from "vue";
import NutritionSummary from "./NutritionSummary.vue";
import ProductSearch from "./ProductSearch.vue";
import ServingForm from "./ServingForm.vue";
import {
  useDiary,
  diaryKey,
  meals,
  localDate,
  type Entry,
  type Serving,
} from "./useDiary";
import { summary, display } from "./nutrition";
import type { Product } from "./useProductSearch";
import { useRoute, useRouter } from "vue-router";
import { validDate } from "./reports";

const { date, diary, loading, saving, message, load, change } = useDiary(
  inject(diaryKey)!,
);
const selected = shallowRef<Product | Entry>();
const catalog = useTemplateRef("catalog");
const dayField = useTemplateRef("dayField");
const totals = useTemplateRef("totals");
const groups = computed(() =>
  Object.entries(meals)
    .map(([key, title]) => ({
      title,
      items: diary.value?.entries.filter((entry) => entry.meal === key) ?? [],
    }))
    .filter((group) => group.items.length),
);

const route = useRoute();
const router = useRouter();
onMounted(() =>
  load(validDate(route.query.date) ? route.query.date : date.value),
);

function syncDate() {
  if (route.path === "/diary" && route.query.date !== date.value)
    void router.replace({ path: "/diary", query: { date: date.value } });
}
function openDay(day: string) {
  void load(day);
  syncDate();
}

function pickDate() {
  const field = dayField.value;
  if (!field) return;
  if (field.value && field.validity.valid) openDay(field.value);
  else field.value = date.value;
}
async function submit(serving?: Serving) {
  const item = selected.value;
  if (!item || saving.value || loading.value) return;
  const result = await change(item, serving);
  if (result === "success") syncDate();
  selected.value = undefined;
  if (!("version" in item)) {
    if (result === "success") catalog.value?.clear();
    if (result === "conflict") catalog.value?.search();
  }
  await nextTick();
  totals.value?.focus();
}
</script>

<template>
  <div class="row heading">
    <h1>Дневник питания</h1>
    <div class="row">
      <input
        ref="dayField"
        type="date"
        aria-label="Дата дневника"
        :value="date"
        min="0001-01-01"
        max="9999-12-31"
        :disabled="saving || loading"
        @change="pickDate"
      />
      <button :disabled="saving || loading" @click="openDay(localDate())">
        Сегодня
      </button>
    </div>
  </div>
  <div ref="totals" tabindex="-1" role="status">
    <div v-if="message" class="notice row">
      {{ message }}
      <button v-if="!diary && !loading" @click="load()">Открыть дневник</button>
    </div>
    <div v-if="loading" class="notice">Загружаем дневник…</div>
    <NutritionSummary
      v-if="diary"
      caption="Итого за день"
      v-bind="summary(diary.total)"
    />
  </div>
  <ProductSearch
    ref="catalog"
    :disabled="!diary || saving"
    @select="selected = $event"
  />
  <template v-if="diary">
    <section v-if="!diary.entries.length">
      <h2>Пока нет записей</h2>
      Выберите продукт в каталоге и укажите вес порции.
    </section>
    <section v-for="group in groups" :key="group.title" class="meal">
      <h2>{{ group.title }}</h2>
      <div v-for="entry in group.items" :key="entry.id" class="row line">
        <div class="food">
          <strong>{{ entry.display_name }}</strong> ·
          {{ entry.grams.replace(".", ",") }} г
          <div class="details">
            <b>{{ display(entry.portion.kcal) }} ккал</b>
            <span>Б {{ display(entry.portion.protein) }} г</span>
            <span>Ж {{ display(entry.portion.fat) }} г</span>
            <span>У {{ display(entry.portion.carbs) }} г</span>
          </div>
        </div>
        <button :disabled="saving" @click="selected = entry">Изменить</button>
      </div>
    </section>
  </template>
  <ServingForm
    v-if="selected"
    :item="selected"
    :date="date"
    :busy="saving || loading"
    @submit="submit"
    @close="selected = undefined"
  />
</template>

<style scoped>
.heading {
  margin: 16px 0 8px;
}
h1 {
  margin: 0;
}
.details {
  font-size: 14px;
  color: #52665e;
}
.notice {
  padding: 16px;
  border-radius: 12px;
  background: #fff3d4;
  margin-bottom: 16px;
}
.food {
  overflow-wrap: anywhere;
  flex: 1 1 230px;
}
.details {
  display: flex;
  gap: 4px 14px;
  flex-wrap: wrap;
  margin-top: 6px;
}
.details b {
  color: #206e4e;
}
.line:last-child {
  padding-bottom: 0;
}
</style>
