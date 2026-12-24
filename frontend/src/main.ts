import { createApp } from "vue";
import { createRouter, createWebHistory } from "vue-router";
import App from "./App.vue";
import DiaryPage from "./DiaryPage.vue";
import ReportsPage from "./ReportsPage.vue";
import "./style.css";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", redirect: "/diary" },
    { path: "/diary", component: DiaryPage },
    { path: "/reports", component: ReportsPage },
  ],
});

createApp(App).use(router).mount("#app");
