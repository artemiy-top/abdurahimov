import { ref, shallowRef, onScopeDispose, watch } from "vue";
import { request } from "./api";

export type Access = "login" | "register";
export type Decision =
  { action: "transfer" } | { action: "discard"; confirmed: true };
interface Session {
  mode: "guest" | "pending" | "account";
  guest_count: number;
  expires_at: string;
}

export function validPassword(password: string, access: Access) {
  if (access === "register" && !password.trim()) return false;
  const length = Array.from(password).length;
  return length >= (access === "register" ? 15 : 1) && length <= 128;
}

async function parseSession(response: Response): Promise<Session> {
  const data = await response.json();
  if (
    !["guest", "account", "pending"].includes(data?.mode) ||
    !Number.isSafeInteger(data.guest_count) ||
    data.guest_count < 0 ||
    !Number.isFinite(Date.parse(data.expires_at))
  )
    throw new TypeError("Invalid session");
  return data;
}

function networkError(error: unknown) {
  if (!(
    error instanceof TypeError ||
    error instanceof SyntaxError ||
    error instanceof DOMException
  ))
    throw error;
}

export function useSession() {
  const session = shallowRef<Session>();
  const busy = ref(false);
  const error = ref("");
  const logoutFailed = ref(false);
  const revision = ref(0);
  let channel: BroadcastChannel | undefined;
  let probe: AbortController | undefined;
  let stale = false;

  function clear(message = "") {
    probe?.abort();
    logoutFailed.value = false;
    session.value = undefined;
    error.value = message;
    revision.value++;
  }
  function expired() {
    clear("Сессия завершена. Откройте дневник заново.");
  }
  async function refresh() {
    if (busy.value) {
      stale = true;
      return;
    }
    clear();
    await run("check");
  }

  async function run(
    action: Access | "guest-decision" | "logout" | "open" | "check",
    body?: object,
  ) {
    if (busy.value) return;
    probe?.abort();
    busy.value = true;
    error.value = "";
    try {
      if (action === "logout") {
        clear();
        logoutFailed.value = true;
        const response = await request("session", "DELETE");
        if (response.status !== 204 && response.status !== 401) {
          error.value =
            "Не удалось подтвердить выход. Проверьте подключение и повторите выход.";
          return;
        }
        logoutFailed.value = false;
      }
      const restore =
        action === "open" || action === "logout" || action === "check";
      const response = await request(
        restore ? "session" : action,
        action === "check" ? "GET" : "POST",
        body,
      );
      if (!response.ok) {
        const code = response.headers
          .get("content-type")
          ?.includes("application/json")
          ? (await response.json())?.code
          : null;
        if (response.status === 401) {
          if (code === "invalid_credentials")
            error.value = "Неверная почта или пароль.";
          else expired();
        } else if (response.status === 409) {
          if (code === "email_taken")
            error.value = "Эта почта уже зарегистрирована. Войдите в аккаунт.";
          else if (!restore) stale = true;
          else error.value = "Сессия изменилась. Откройте дневник заново.";
        } else if (response.status === 429)
          error.value = "Слишком много попыток. Попробуйте позже.";
        else if (response.status === 403)
          error.value = "Запрос отклонён. Перезагрузите страницу.";
        else if (response.status === 422)
          error.value = "Проверьте адрес почты и длину пароля.";
        else error.value = "Сервис временно недоступен. Повторите попытку.";
        return;
      }
      session.value = await parseSession(response);
      revision.value++;
      if (!restore || action === "logout") channel?.postMessage("changed");
    } catch (e) {
      networkError(e);
      error.value = logoutFailed.value
        ? "Не удалось подтвердить выход. Проверьте подключение и повторите выход."
        : "Не удалось получить ответ сервера. Повторите попытку.";
    } finally {
      busy.value = false;
      if (stale) {
        stale = false;
        await refresh();
      }
    }
  }

  // Проверяем cookie при возврате на вкладку, не закрывая актуальный черновик.
  async function checkTab() {
    if (!session.value || busy.value) return;
    probe?.abort();
    probe = new AbortController();
    const { signal } = probe;
    try {
      const response = await request("session", "GET", undefined, signal);
      if (signal.aborted) return;
      if (response.status === 401) return expired();
      if (!response.ok)
        return clear("Не удалось проверить сессию. Откройте дневник заново.");
      const current = await parseSession(response);
      if (signal.aborted) return;
      if (
        current.mode !== session.value?.mode ||
        current.guest_count !== session.value.guest_count ||
        (current.mode !== "guest" &&
          current.expires_at !== session.value.expires_at)
      ) {
        revision.value++;
        error.value = "";
      }
      session.value = current;
    } catch (e) {
      networkError(e);
      if (!signal.aborted)
        clear("Не удалось проверить сессию. Откройте дневник заново.");
    }
  }
  function watchTabs() {
    watch(session, (value, _, onCleanup) => {
      if (!value) return;
      const delay = Date.parse(value.expires_at) - Date.now();
      const timer = setTimeout(() => void checkTab(), Math.max(delay, 60_000));
      onCleanup(() => clearTimeout(timer));
    });
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel("protein-session");
      channel.onmessage = () => void refresh();
    }
    window.addEventListener("focus", checkTab);
    window.addEventListener("pageshow", restorePage);
  }
  function restorePage(event: PageTransitionEvent) {
    if (event.persisted) void refresh();
  }
  onScopeDispose(() => {
    probe?.abort();
    channel?.close();
    if (typeof window !== "undefined") {
      window.removeEventListener("focus", checkTab);
      window.removeEventListener("pageshow", restorePage);
    }
  });

  return {
    session,
    busy,
    error,
    logoutFailed,
    revision,
    watchTabs,
    expired,
    refresh,
    checkTab,
    open: () => run("open"),
    logout: () => run("logout"),
    authenticate: (action: Access, email: string, password: string) =>
      run(action, { email: email.trim(), password }),
    decide: (decision: Decision) => run("guest-decision", decision),
  };
}
