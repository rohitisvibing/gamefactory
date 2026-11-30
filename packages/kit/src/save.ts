/** Tiny localStorage persistence (namespaced per game). Fails soft when storage is blocked. */

let namespace = "gameforge";

export function setSaveNamespace(ns: string): void {
  namespace = ns;
}

export function loadData<T>(key: string, fallback: T): T {
  try {
    const raw = globalThis.localStorage?.getItem(`${namespace}:${key}`);
    return raw ? ({ ...fallback, ...JSON.parse(raw) } as T) : fallback;
  } catch {
    return fallback;
  }
}

export function saveData<T>(key: string, value: T): void {
  try {
    globalThis.localStorage?.setItem(`${namespace}:${key}`, JSON.stringify(value));
  } catch {
    /* ignore */
  }
}
