<script setup lang="ts">
import NutritionSummary from "./NutritionSummary.vue";
</script>

<template>
  <h1>Отчёты</h1>
  <NutritionSummary
    caption="31 января — 1 февраля · тестовые данные"
    energy="350"
    protein="15,5"
    fat="14"
    carbs="40,5"
  />
  <section>
    <h2>По дням</h2>
    <div class="row line">
      <RouterLink to="/diary">31 января</RouterLink><b>300 ккал</b>
    </div>
    <div class="row line"><span>1 февраля</span><b>50 ккал</b></div>
  </section>
</template>
