<script setup lang="ts">
import NutritionSummary from "./NutritionSummary.vue";
import ProductSearch from "./ProductSearch.vue";
</script>

<template>
  <h1>Дневник питания</h1>
  <NutritionSummary
    caption="Пример за 31 января"
    energy="300"
    protein="13,5"
    fat="12"
    carbs="34,5"
  />
  <ProductSearch />
  <section>
    <h2>Завтрак</h2>
    <div class="row line"><span>Йогурт · 150 г</span><b>150 ккал</b></div>
    <div class="row line"><span>Каша · 75 г</span><b>150 ккал</b></div>
  </section>
</template>
