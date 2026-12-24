<script setup lang="ts">
import {
  computed,
  ref,
  onMounted,
  onBeforeUnmount,
  useId,
  useTemplateRef,
  watch,
} from "vue";
import { chartSeries, chartStep, tickIndices } from "./chart";
import { metrics, type ReportDay } from "./reports";
import type { Nutrients } from "./nutrition";

const props = defineProps<{ days: ReportDay[]; metric: keyof Nutrients }>();
const info = computed(() => metrics.find((m) => m.id === props.metric)!);
const series = computed(() => chartSeries(props.days, props.metric));
const points = computed(() => series.value.points);
const index = ref(0);
watch(
  () => props.days,
  () => {
    index.value = Math.max(0, points.value.length - 1);
  },
  { immediate: true },
);
const active = computed(() => points.value[index.value]);

const plot = useTemplateRef("plot");
const width = ref(600);
const height = 184;
const id = useId();
let observer: globalThis.ResizeObserver | undefined;
onMounted(() => {
  observer = new globalThis.ResizeObserver(([entry]) => {
    if (entry) width.value = entry.contentRect.width;
  });
  if (plot.value) observer.observe(plot.value);
});
onBeforeUnmount(() => observer?.disconnect());
const step = computed(() =>
  chartStep(Math.max(0, ...points.value.map((p) => p.value))),
);
const ticks = computed(() => tickIndices(points.value.length, width.value));
const format = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const compact = new Intl.NumberFormat("ru-RU", {
  notation: "compact",
  maximumFractionDigits: 1,
});
function tickText(value: number) {
  return (value >= 100000 ? compact : format).format(value);
}
function x(i: number) {
  return points.value.length < 2
    ? width.value / 2
    : (width.value * i) / (points.value.length - 1);
}
function y(value: number) {
  return height * (1 - value / (4 * step.value));
}
const line = computed(() =>
  points.value.map((p, i) => x(i) + "," + y(p.value)).join(" "),
);
function pick(event: globalThis.PointerEvent) {
  const bounds = plot.value?.getBoundingClientRect();
  if (!bounds?.width) return;
  const fraction = Math.min(
    1,
    Math.max(0, (event.clientX - bounds.left) / bounds.width),
  );
  index.value = Math.round(fraction * (points.value.length - 1));
}
function move(offset: number) {
  index.value = Math.min(
    points.value.length - 1,
    Math.max(0, index.value + offset),
  );
}
</script>

<template>
  <figure :style="{ '--metric': info.color }">
    <figcaption :id="id + '-caption'">
      {{ info.name }}, {{ info.unit }} ·
      {{
        series.monthly
          ? "Среднее за день по месяцам. Учитываются только дни выбранного периода."
          : "По дням"
      }}
    </figcaption>
    <div v-if="active" class="selection">
      <button
        v-if="points.length > 1"
        aria-label="Предыдущая точка"
        :disabled="index === 0"
        @click="move(-1)"
      >
        ‹
      </button>
      <div class="reading" aria-live="polite" aria-atomic="true">
        <span>{{ active.period }}</span>
        <strong>{{ active.amount }} {{ info.unit }}</strong>
      </div>
      <button
        v-if="points.length > 1"
        aria-label="Следующая точка"
        :disabled="index === points.length - 1"
        @click="move(1)"
      >
        ›
      </button>
    </div>
    <div class="graph">
      <div class="scale" aria-hidden="true">
        <span v-for="i in [4, 3, 2, 1, 0]" :key="i">{{
          tickText(step * i)
        }}</span>
      </div>
      <div
        ref="plot"
        class="plot"
        role="slider"
        :aria-disabled="points.length < 2"
        :tabindex="points.length > 1 ? 0 : undefined"
        :aria-labelledby="id + '-caption'"
        :aria-valuemin="1"
        :aria-valuemax="Math.max(points.length, 1)"
        :aria-valuenow="index + 1"
        :aria-valuetext="
          active && active.period + ', ' + active.amount + ' ' + info.unit
        "
        @pointermove="pick"
        @pointerdown="pick"
        @keydown.left.prevent="move(-1)"
        @keydown.down.prevent="move(-1)"
        @keydown.right.prevent="move(1)"
        @keydown.up.prevent="move(1)"
        @keydown.home.prevent="index = 0"
        @keydown.end.prevent="index = points.length - 1"
      >
        <svg v-if="active" aria-hidden="true" width="100%" :height="height">
          <defs>
            <linearGradient :id="id" x1="0" x2="0" y1="0" y2="1">
              <stop stop-color="var(--metric)" stop-opacity=".2" />
              <stop offset="1" stop-color="var(--metric)" stop-opacity=".025" />
            </linearGradient>
          </defs>
          <line
            v-for="i in [0, 1, 2, 3, 4]"
            :key="i"
            x1="0"
            x2="100%"
            :y1="y(step * i)"
            :y2="y(step * i)"
            stroke="#dce4da"
            :stroke-dasharray="i ? '4 4' : undefined"
          />
          <polygon
            v-if="points.length > 1"
            :points="'0,' + height + ' ' + line + ' ' + width + ',' + height"
            :fill="'url(#' + id + ')'"
          />
          <polyline
            :points="line"
            stroke="var(--metric)"
            stroke-width="2.5"
            stroke-linejoin="round"
            fill="none"
          />
          <g v-if="points.length * 18 < width" fill="var(--metric)">
            <circle
              v-for="(p, i) in points"
              :key="i"
              :cx="x(i)"
              :cy="y(p.value)"
              r="3"
            />
          </g>
          <line
            :x1="x(index)"
            :x2="x(index)"
            y1="0"
            :y2="height"
            stroke="var(--metric)"
            stroke-opacity=".65"
            stroke-dasharray="4 3"
          />
          <circle
            :cx="x(index)"
            :cy="y(active.value)"
            r="5"
            fill="white"
            stroke="var(--metric)"
            stroke-width="3"
          />
          <text
            v-for="i in ticks"
            :key="i"
            :x="x(i)"
            :y="height + 25"
            :text-anchor="
              points.length === 1
                ? 'middle'
                : i === 0
                  ? 'start'
                  : i === points.length - 1
                    ? 'end'
                    : 'middle'
            "
            fill="#52665e"
          >
            {{ points[i]?.label }}
          </text>
        </svg>
      </div>
    </div>
  </figure>
</template>

<style scoped>
figure {
  margin: 16px 0 0;
}
figcaption {
  font-size: 14px;
  color: #52665e;
}
.selection,
.reading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
}
.selection {
  margin: 12px 0 24px;
}
.reading {
  flex-wrap: wrap;
  gap: 0 12px;
  text-align: center;
  min-width: min(65%, 315px);
  font-size: 14px;
}
strong {
  font-size: 18px;
  overflow-wrap: anywhere;
}
strong::before {
  content: "";
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--metric);
  margin-right: 7px;
}
button {
  padding: 0;
  flex: none;
  width: 44px;
  height: 44px;
  font-size: 24px;
}
.graph {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 12px;
  margin: 0 8px 0 0;
  padding-bottom: 30px;
  font-size: 12px;
  color: #52665e;
}
.scale {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  text-align: right;
  line-height: 0;
  white-space: nowrap;
}
.plot {
  cursor: crosshair;
  touch-action: pan-y;
}
.plot:focus-visible {
  outline: 2px solid var(--metric);
  outline-offset: 8px;
}
svg {
  display: block;
  overflow: visible;
}
</style>
