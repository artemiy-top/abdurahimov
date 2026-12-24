<script setup lang="ts">
defineProps<{
  caption: string;
  energy: string;
  protein: string;
  fat: string;
  carbs: string;
}>();
</script>

<template>
  <section class="summary" aria-label="Пример КБЖУ">
    <p>{{ caption }} · тестовые данные</p>
    <dl>
      <div>
        <dt>Энергия</dt>
        <dd>{{ energy }} <small>ккал</small></dd>
      </div>
      <div>
        <dt>Белки</dt>
        <dd>{{ protein }} <small>г</small></dd>
      </div>
      <div>
        <dt>Жиры</dt>
        <dd>{{ fat }} <small>г</small></dd>
      </div>
      <div>
        <dt>Углеводы</dt>
        <dd>{{ carbs }} <small>г</small></dd>
      </div>
    </dl>
  </section>
</template>
