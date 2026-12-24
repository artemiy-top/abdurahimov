<script setup lang="ts">
import { computed, inject, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import TrendChart from "./TrendChart.vue";
import { diaryKey, localDate } from "./useDiary";
import { average, display, type Nutrients } from "./nutrition";
import {
  metrics,
  periods,
  dateRange,
  peakDay,
  stepDate,
  rangeError,
  validDate,
  useReports,
  type Period,
} from "./reports";

const ctx = inject(diaryKey)!;
const { report, loading, error, load } = useReports(ctx);
const route = useRoute(),
  router = useRouter();
const period = ref<Period>("week");
const anchor = ref(ctx.date.value);
const from = ref(""),
  to = ref("");
const range = computed(() =>
  dateRange(period.value, anchor.value, { from: from.value, to: to.value }),
);
const metric = ref<keyof Nutrients>("kcal");
const stats = computed(
  () =>
    report.value &&
    metrics.map((m) => {
      const data = report.value!;
      const peak = peakDay(data.days, m.id);
      return {
        ...m,
        total: display(data.total[m.id]),
        average: average(data.total[m.id], data.days.length),
        peak: display(peak.total[m.id]),
        day: peak.date,
      };
    }),
);
const format = new Intl.DateTimeFormat("ru-RU", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const compact = new Intl.DateTimeFormat("ru-RU", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const title = computed(
  () =>
    rangeError(range.value) ||
    format.formatRange(new Date(range.value.from), new Date(range.value.to)),
);
const empty = computed(
  () =>
    report.value &&
    Object.values(report.value.total).every((value) => Number(value) === 0),
);

// Параметры ссылки восстанавливают выбранный период после возврата из дневника.
watch(
  () => route.fullPath,
  () => {
    if (route.path !== "/reports") return;
    const q = route.query;
    const p = q.period;
    const custom = q.from !== undefined || q.to !== undefined;
    period.value = custom
      ? "custom"
      : p === "day" || p === "month"
        ? p
        : "week";
    anchor.value =
      q.date === undefined ? ctx.date.value : validDate(q.date) ? q.date : "";
    from.value = validDate(q.from) ? q.from : "";
    to.value = validDate(q.to) ? q.to : "";
  },
  { immediate: true },
);

watch(
  () => [range.value.from, range.value.to].join("/"),
  () => void load(range.value),
  { immediate: true },
);

function sync() {
  const query =
    period.value === "custom"
      ? { from: from.value, to: to.value }
      : { period: period.value, date: anchor.value };
  void router.replace({ path: "/reports", query });
}
function select(p: Period) {
  if (p === period.value) return;
  const old = range.value;
  if (p === "custom") {
    from.value = old.from;
    to.value = old.to;
  } else if (period.value === "custom" || !validDate(anchor.value)) {
    anchor.value = validDate(old.from) ? old.from : ctx.date.value;
  }
  period.value = p;
  sync();
}
function move(direction: number) {
  anchor.value =
    direction === 0
      ? localDate()
      : stepDate(anchor.value, period.value, direction);
  sync();
}
</script>

<template>
  <div class="row heading">
    <h1>Отчёты</h1>
    <div class="periods" role="group" aria-label="Период отчёта">
      <button
        v-for="(label, key) in periods"
        :key="key"
        :aria-pressed="period === key"
        @click="select(key)"
      >
        {{ label }}
      </button>
    </div>
  </div>
  <div class="row calendar">
    <div v-if="period === 'custom'" class="row custom">
      <label
        >С
        <input
          v-model="from"
          type="date"
          min="0001-01-01"
          max="9999-12-31"
          aria-label="Дата начала"
          @change="sync"
      /></label>
      <label
        >По
        <input
          v-model="to"
          type="date"
          min="0001-01-01"
          max="9999-12-31"
          aria-label="Дата окончания"
          @change="sync"
      /></label>
    </div>
    <div v-else class="row presets">
      <button
        aria-label="Предыдущий период"
        :disabled="!stepDate(anchor, period, -1)"
        @click="move(-1)"
      >
        ‹
      </button>
      <input
        v-model="anchor"
        aria-label="Дата в периоде"
        type="date"
        min="0001-01-01"
        max="9999-12-31"
        @change="sync"
      />
      <button
        aria-label="Следующий период"
        :disabled="!stepDate(anchor, period, 1)"
        @click="move(1)"
      >
        ›
      </button>
      <button @click="move(0)">Сегодня</button>
    </div>
    <strong v-if="!rangeError(range)">{{ title }}</strong>
  </div>
  <section v-if="error" role="alert" class="row">
    {{ error }}
    <button v-if="!rangeError(range)" @click="load(range)">Повторить</button>
  </section>
  <section v-else-if="loading" role="status">Загружаем отчёт…</section>
  <template v-else-if="report">
    <section class="summary">
      <div class="row">
        <h2>Итого за период</h2>
        <span>Дней в расчёте — {{ report.days.length }}</span>
      </div>
      <dl>
        <div v-for="m in stats" :key="m.id">
          <dt>{{ m.name }}</dt>
          <dd>
            {{ m.total }} <small>{{ m.unit }}</small>
          </dd>
          <div class="mean">{{ m.average }} {{ m.unit }} в день</div>
        </div>
      </dl>
      <div v-if="empty" class="empty">
        За этот период все показатели равны нулю.
        <RouterLink :to="{ path: '/diary', query: { date: report.from } }"
          >Открыть дневник</RouterLink
        >
      </div>
    </section>
    <section>
      <div class="row">
        <h2>Динамика</h2>
        <div role="group" aria-label="Показатель графика" class="switch">
          <button
            v-for="m in metrics"
            :key="m.id"
            :style="{ '--accent': m.color }"
            :aria-pressed="metric === m.id"
            @click="metric = m.id"
          >
            {{ m.name }}
          </button>
        </div>
      </div>
      <TrendChart :days="report.days" :metric="metric" />
    </section>
    <section v-if="!empty && report.days.length > 1">
      <h2>Максимум за день</h2>
      <dl class="peaks">
        <div v-for="m in stats" :key="m.id">
          <dt>{{ m.name }}</dt>
          <dd>
            {{ m.peak }} <small>{{ m.unit }}</small>
          </dd>
          <RouterLink :to="{ path: '/diary', query: { date: m.day } }">{{
            compact.format(new Date(m.day))
          }}</RouterLink>
        </div>
      </dl>
    </section>
    <section>
      <h2>По дням</h2>
      <div class="note">
        Средние учитывают и дни без записей. Выберите дату, чтобы открыть
        порции.
      </div>
      <div
        class="scroll"
        tabindex="0"
        role="region"
        aria-label="Дневные значения КБЖУ"
      >
        <table>
          <thead>
            <tr>
              <th scope="col">Дата</th>
              <th v-for="m in metrics" :key="m.id" scope="col">
                {{ m.name }}, {{ m.unit }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="day in report.days" :key="day.date">
              <th scope="row">
                <RouterLink
                  :to="{ path: '/diary', query: { date: day.date } }"
                  >{{ compact.format(new Date(day.date)) }}</RouterLink
                >
              </th>
              <td v-for="m in metrics" :key="m.id">
                {{ display(day.total[m.id]) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </template>
</template>

<style scoped>
.heading {
  margin: 12px 0 20px;
}
h1,
h2 {
  margin: 0;
}
.periods,
.switch {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.periods {
  padding: 4px;
  border-radius: 16px;
  background: #e6ede1;
}
.periods button,
.switch button {
  padding: 8px 13px;
  border: 1px solid transparent;
  background: transparent;
  font-size: 15px;
}
.periods button[aria-pressed="true"] {
  background: white;
  box-shadow: 0 1px 5px #16362817;
  font-weight: 600;
}
.switch button {
  border-color: #dce4da;
}
.switch button[aria-pressed="true"] {
  background: var(--accent);
  color: white;
}
.periods button:hover,
.switch button:hover {
  border-color: #206e4e;
}
.calendar {
  margin-bottom: 20px;
}
.calendar .row {
  gap: 6px;
}
.calendar button {
  padding: 8px 13px;
}
.calendar button[aria-label] {
  font-size: 24px;
  line-height: 1;
}
label {
  display: flex;
  align-items: center;
  gap: 8px;
}
.custom label + label {
  margin-left: 8px;
}
.summary .row,
.peaks {
  margin-bottom: 18px;
}
.summary span,
.mean {
  font-size: 14px;
  color: #d4fc88;
}
.mean {
  color: #d8e6db;
}
.empty {
  margin-top: 16px;
}
.peaks {
  margin: 16px 0 0;
}
.peaks dt,
.note {
  color: #52665e;
}
.peaks dd {
  font-size: 23px;
}
.peaks a {
  font-size: 14px;
}
.note {
  font-size: 14px;
  margin: 6px 0 10px;
}
.scroll {
  overflow: auto;
  max-height: 420px;
}
table {
  width: 100%;
  border-spacing: 0;
  text-align: right;
  white-space: nowrap;
}
th,
td {
  padding: 12px 10px;
  border-bottom: 1px solid #e6ebe2;
}
th:first-child {
  text-align: left;
  padding-left: 0;
}
thead th {
  position: sticky;
  top: 0;
  background: white;
  color: #52665e;
  font-size: 14px;
  font-weight: 500;
}
tbody th {
  font-weight: 500;
}
tbody tr:hover {
  background: #f5f7f1;
}
a {
  color: #206e4e;
  text-underline-offset: 3px;
}
.empty a {
  color: inherit;
}
@media (max-width: 600px) {
  .periods,
  .switch {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(4, auto);
  }
  .periods button,
  .switch button {
    font-size: 13px;
    padding: 8px 3px;
  }
  .calendar .presets {
    width: 100%;
    display: grid;
    grid-template-columns: auto 1fr auto auto;
  }
  .presets button,
  .presets input {
    padding: 9px 7px;
    font-size: 14px;
  }
  .custom {
    width: 100%;
  }
  .custom label {
    width: 100%;
    justify-content: space-between;
  }
  .custom label + label {
    margin-left: 0;
  }
  td,
  th {
    font-size: 14px;
  }
}
</style>
