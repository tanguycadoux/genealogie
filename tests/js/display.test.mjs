// Le socle des affichages (static/js/shared/display.js) : l'état et son adresse, les
// chargements.

import assert from "node:assert/strict";
import { test } from "node:test";

import { createLoader, createStore } from "../../static/js/shared/display.js";

/** Un historique et une fenêtre réduits à ce que createStore emploie. */
function fakeBrowser() {
  const written = [];
  let popstate = null;
  globalThis.history = {
    pushState: (state, title, url) => written.push(["push", url]),
    replaceState: (state, title, url) => written.push(["replace", url]),
  };
  globalThis.window = { addEventListener: (type, listener) => (popstate = listener) };
  return { written, back: (state) => popstate({ state }) };
}

test("l'état s'écrit dans l'adresse, et revient avec précédent", () => {
  const { written, back } = fakeBrowser();
  let writes = 0;
  const store = createStore({ person: 1, selection: null }, (s) => `/${s.person}?s=${s.selection}`, {
    onWrite: () => writes++,
  });

  store.set({ selection: 2 });
  assert.deepEqual(written, []);
  store.replace();
  store.push({ person: 3 });
  assert.deepEqual(written, [["replace", "/1?s=2"], ["push", "/3?s=2"]]);
  assert.equal(writes, 2);

  const applied = [];
  store.onBack({ selection: null }, (state) => applied.push(state));
  back(null);
  back({ person: 4 });
  assert.deepEqual(applied, [{ person: 4, selection: null }]);
  assert.deepEqual(store.state, { person: 4, selection: null });
});

test("un chargement annule le précédent, et seul le dernier libère la page", async () => {
  const attributes = new Set();
  const mount = {
    setAttribute: (name) => attributes.add(name),
    removeAttribute: (name) => attributes.delete(name),
  };
  const messages = [];
  const loader = createLoader(mount, (text, isError = false) => messages.push([text, isError]));
  const aborted = (signal) =>
    new Promise((resolve, reject) =>
      signal.addEventListener("abort", () => reject(Object.assign(new Error(), { name: "AbortError" }))),
    );

  const first = loader.run({ loading: "un", failure: "raté", work: aborted });
  let release;
  const second = loader.run({ loading: "deux", failure: "raté", work: () => new Promise((r) => (release = r)) });
  await first;
  assert.equal(attributes.has("aria-busy"), true);
  release();
  await second;

  assert.equal(attributes.has("aria-busy"), false);
  assert.deepEqual(messages, [["un", false], ["deux", false]]);
});
