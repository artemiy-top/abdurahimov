<script setup lang="ts">
import { useTemplateRef } from "vue";
import { useProductSearch, type Product } from "./useProductSearch";
import { display } from "./nutrition";

defineProps<{ disabled: boolean }>();
defineEmits<{ select: [product: Product] }>();

const { query, state, search } = useProductSearch();
const field = useTemplateRef("field");
defineExpose({
  clear: () => {
    query.value = "";
  },
  search,
});

function choose(example: string) {
  query.value = example;
  field.value?.focus();
  search();
}
</script>

<template>
  <section class="catalog" aria-labelledby="catalog-title">
    <div class="row heading">
      <h2 id="catalog-title">Каталог продуктов</h2>
      <span>КБЖУ на 100 г</span>
    </div>
    <form role="search" aria-label="Поиск продуктов" @submit.prevent="search()">
      <div class="field">
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          aria-hidden="true"
        >
          <circle cx="10" cy="10" r="7" />
          <path d="M15 15l6 6" />
        </svg>
        <input
          ref="field"
          v-model="query"
          type="search"
          maxlength="120"
          aria-label="Название продукта или бренд"
          aria-describedby="search-message"
          :aria-invalid="state.status === 'invalid'"
          placeholder="Название или бренд"
          autocomplete="off"
          @keydown.esc.prevent="choose('')"
        />
      </div>
      <button class="submit" :disabled="!query.trim()">Найти</button>
    </form>

    <div v-if="state.status === 'idle'" class="examples">
      <span>Например</span>
      <button
        v-for="example in ['Йогурт', 'Борщ', 'Nutella']"
        :key="example"
        @click="choose(example)"
      >
        {{ example }}
      </button>
    </div>
    <div id="search-message" aria-live="polite">
      <template v-if="state.status === 'loading'">Ищем в каталоге…</template>
      <template v-else-if="state.status === 'error'"
        >Не удалось загрузить каталог. Повторите поиск.</template
      >
      <template v-else-if="state.status === 'invalid'"
        >Укажите название или бренд, до 120 символов.</template
      >
      <template v-else-if="state.status === 'ready'">
        <template v-if="state.items.length"
          >Показано продуктов — {{ state.items.length }}</template
        >
        <template v-else
          >Ничего не найдено. Попробуйте другое название или запрос на
          английском.</template
        >
      </template>
    </div>

    <ul
      v-if="state.status === 'ready' && state.items.length"
      aria-label="Продукты"
    >
      <li v-for="item in state.items" :key="item.id">
        <div class="name">
          <span v-if="item.brand" class="maker">{{ item.brand }}</span>
          <strong>{{ item.name_ru || item.original_name }}</strong>
          <span v-if="item.name_ru">{{ item.original_name }}</span>
          <span v-else class="lang">EN</span>
        </div>
        <div class="amounts">
          <b>{{ display(item.per_100g.kcal) }} ккал</b>
          <span
            ><abbr title="Белки">Б</abbr>
            {{ display(item.per_100g.protein) }} г</span
          >
          <span
            ><abbr title="Жиры">Ж</abbr>
            {{ display(item.per_100g.fat) }} г</span
          >
          <span
            ><abbr title="Углеводы">У</abbr>
            {{ display(item.per_100g.carbs) }} г</span
          >
        </div>
        <button
          class="add"
          :disabled="disabled"
          :aria-label="'Добавить ' + (item.name_ru || item.original_name)"
          @click="$emit('select', item)"
        >
          + Порция
        </button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.heading {
  gap: 4px 12px;
  margin-bottom: 16px;
}
h2 {
  margin: 0;
}
.heading span,
.examples,
#search-message,
.name span {
  font-size: 14px;
  color: #52665e;
}
form,
.field,
.examples {
  display: flex;
  align-items: center;
  gap: 8px;
}
.field {
  flex: 1;
  min-width: 0;
  padding-left: 12px;
  border: 1px solid #aebfb4;
  border-radius: 12px;
}
.field:focus-within {
  outline: 2px solid #206e4e;
}
.field svg {
  flex: none;
}
input {
  width: 100%;
  min-width: 0;
  padding: 11px 8px 11px 0;
  background: transparent;
  color: inherit;
  font: inherit;
  border: 0;
  outline: none;
}
.submit {
  background: #19392e;
  color: white;
  padding: 11px 20px;
}
.submit:disabled {
  background: #52665e;
  cursor: default;
}
.examples {
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 12px;
}
.examples button {
  padding: 6px 12px;
  border-radius: 24px;
  background: #f5f7f1;
}
#search-message:not(:empty) {
  margin-top: 16px;
}
ul {
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 10px 24px;
  align-items: center;
  border-top: 1px solid #e6ebe2;
  padding: 16px 0;
}
li:last-child {
  padding-bottom: 0;
}
.name {
  overflow-wrap: anywhere;
}
.name span {
  display: block;
}
.name .maker {
  color: #206e4e;
  font-weight: 600;
}
.name .lang {
  display: inline-block;
  margin-left: 8px;
  font-size: 12px;
  background: #edf2e8;
  padding: 1px 5px;
  border-radius: 4px;
}
.amounts {
  display: grid;
  grid-template-columns: 90px repeat(3, 80px);
  gap: 8px;
  text-align: right;
  font-size: 14px;
}
.amounts b {
  color: #206e4e;
}
abbr {
  text-decoration: none;
  color: #52665e;
}
.add {
  background: #edf2e8;
  justify-self: start;
}
@media (max-width: 830px) {
  li {
    grid-template-columns: minmax(0, 1fr);
  }
  .amounts {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 12px;
    text-align: left;
  }
  .examples span {
    display: none;
  }
  .submit {
    padding-inline: 12px;
  }
  .examples button {
    padding: 8px 10px;
    min-height: 44px;
  }
}
@media (max-width: 380px) {
  .field svg {
    display: none;
  }
  form {
    display: grid;
  }
}
</style>
