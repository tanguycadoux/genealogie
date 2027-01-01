// Le socle d'un affichage (#124) : la lecture du point de montage, l'état et l'adresse, le
// chargement, le message d'état, l'en-tête et Échap. Chaque point d'entrée garde ce qui lui
// est propre : l'URL de l'API, sa disposition, son dessin, ses réglages.
//
// La sélection, le panneau et le lien de parenté des dessins de personnes sont dans
// selection.js.
//
// Module partagé : il n'importe aucun affichage.

import { ApiError } from "./api.js";
import { placeBubbles } from "./bubble.js";
import { lifeDates } from "./people.js";

/** Entier lu dans un attribut data-* ou l'adresse ; null s'il est vide ou invalide. */
export function integer(value) {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isNaN(number) ? null : number;
}

/** « 1 événement », « 3 événements ». */
export function plural(count, word) {
  return `${count} ${word}${count > 1 ? "s" : ""}`;
}

/** Appelle `start(mount)` pour chaque point de montage [data-`name`] de la page. */
export function forEachMount(name, start) {
  for (const mount of document.querySelectorAll(`[data-${name}]`)) {
    placeBubbles(mount);
    start(mount);
  }
}

/**
 * Les attributs data-* communs du point de montage (voir les gabarits) : un affichage
 * n'emploie que ceux que sa page donne.
 */
export function readConfig(mount) {
  const data = mount.dataset;
  return {
    api: data.api,
    search: data.search,
    personUrl: data.personUrl,
    pageUrl: data.pageUrl,
    wholeUrl: data.wholeUrl,
    emptyUrl: data.emptyUrl,
    networkUrl: data.networkUrl,
    treeUrl: data.treeUrl,
    timelineUrl: data.timelineUrl,
    mapUrl: data.mapUrl,
    kinship: data.kinship,
    // L'URL de l'API d'une personne (data-person-api) ; data-person est celle de départ.
    person: data.personApi,
    allGenerations: integer(data.allGenerations),
  };
}

/**
 * Les éléments [data-role] du point de montage, tous facultatifs : `role(name)`, et le
 * bouton ou le lien qu'il entoure (composants du gabarit).
 */
export function roles(mount) {
  const role = (name) => mount.querySelector(`[data-role="${name}"]`);
  return {
    role,
    button: (name) => role(name)?.querySelector("button"),
    link: (name) => role(name)?.querySelector("a"),
  };
}

/**
 * Écrit le message d'état dans `element` (facultatif), en rouge pour une erreur.
 * `reveal()`, facultatif : montre le message d'une erreur, ou celui qu'on écrit avec
 * `show` (réponse à un geste) : la boîte peut être repliée sur petit écran.
 */
export function statusWriter(element, reveal) {
  return (text, isError = false, { show = isError } = {}) => {
    if (show) reveal?.();
    if (!element) return;
    element.textContent = text;
    element.classList.toggle("text-error", isError);
    element.classList.toggle("text-on-surface-variant", !isError);
  };
}

/**
 * La recherche sans personne choisie, sinon la croix qui retire la personne : `ui.searchForm`
 * et `ui.clear`, facultatifs.
 */
export function showSearchOrClear(ui, person) {
  if (ui.searchForm) ui.searchForm.hidden = person !== null;
  if (ui.clear) ui.clear.hidden = person === null;
}

/**
 * Après un choix par la recherche, qui disparaît : le focus va à la croix, ou, boîte
 * repliée, à son bouton.
 */
export function focusAfterChoice(ui) {
  ui.clear?.querySelector("button")?.focus();
  if (!ui.clear?.contains(document.activeElement)) ui.toggle?.focus();
}

/** Écrit le titre de la page, en gardant son suffixe (« · Généalogie »). */
export function titleWriter() {
  const at = document.title.lastIndexOf(" · ");
  const suffix = at < 0 ? "" : document.title.slice(at);
  return (title) => {
    document.title = `${title}${suffix}`;
  };
}

/**
 * En-tête d'un dessin de personnes : le titre, les dates de la personne centrale `root`
 * (ou rien) et son nom sur le bouton de la boîte repliée, sur petit écran.
 */
export function showSubject(ui, title, root) {
  if (ui.title) ui.title.textContent = title;
  if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
  if (ui.toggleName) ui.toggleName.textContent = root?.display_name ?? "";
}

/** `url`, suivie des paramètres `params` (URLSearchParams) s'il y en a. */
export function withQuery(url, params) {
  return params.size ? `${url}?${params}` : url;
}

/**
 * L'état affiché, gardé aussi dans l'adresse et l'historique du navigateur.
 * `pageUrl(state)` : l'adresse d'un état ; `onWrite()` : l'adresse vient d'être écrite.
 * `state` est remplacé à chaque changement, jamais modifié.
 */
export function createStore(initial, pageUrl, { onWrite } = {}) {
  let state = initial;
  function write(method) {
    history[method](state, "", pageUrl(state));
    onWrite?.();
  }
  const store = {
    get state() {
      return state;
    },
    /** Change l'état sans toucher à l'adresse. */
    set(changes) {
      state = { ...state, ...changes };
    },
    /** Change l'état dans l'entrée courante de l'historique. */
    replace(changes = {}) {
      store.set(changes);
      write("replaceState");
    },
    /** Change l'état par une nouvelle entrée de l'historique. */
    push(changes = {}) {
      store.set(changes);
      write("pushState");
    },
    /** Au chargement de la page : l'entrée courante reçoit l'état, l'adresse est gardée. */
    start() {
      history.replaceState(state, "", location.href);
    },
    /**
     * Précédent et suivant du navigateur : l'état devient celui de l'entrée (`defaults`
     * pour ce qu'elle ne dit pas), puis `apply(state)`.
     */
    onBack(defaults, apply) {
      window.addEventListener("popstate", (event) => {
        if (!event.state || !("person" in event.state)) return;
        state = { ...defaults, ...event.state };
        apply(state);
      });
    },
  };
  return store;
}

/** Écrit l'erreur d'un chargement ; `failure` : le message si elle ne vient pas de l'API. */
export function reportError(setStatus, error, failure) {
  setStatus(error instanceof ApiError ? error.message : failure, true);
  if (!(error instanceof ApiError)) console.error(error);
}

/**
 * Les chargements d'un affichage, un à la fois. `run()` annule le précédent, marque le
 * point de montage « occupé », écrit `loading`, puis appelle `work(signal)`. En cas
 * d'erreur : `onError()`, puis le message (`failure`, voir reportError).
 */
export function createLoader(mount, setStatus) {
  let request = null;
  return {
    // Un chargement annulé sans successeur ne retire pas lui-même aria-busy.
    abort: () => {
      request?.abort();
      mount.removeAttribute("aria-busy");
    },
    async run({ loading, failure, work, onError }) {
      request?.abort();
      request = new AbortController();
      const { signal } = request;
      mount.setAttribute("aria-busy", "true");
      setStatus(loading);
      try {
        await work(signal);
      } catch (error) {
        if (error.name === "AbortError") return;
        onError?.();
        reportError(setStatus, error, failure);
      } finally {
        if (!signal.aborted) mount.removeAttribute("aria-busy");
      }
    },
  };
}

/**
 * Échap, dans le point de montage : appelle `close()` s'il y a quelque chose à fermer
 * (`isOpen()`). La liste d'une recherche (`searchForm`) et l'outil « lien de parenté »
 * (`kinship`, son élément) gèrent leur propre Échap.
 */
export function onEscape(mount, { searchForm, kinship, isOpen, close }) {
  mount.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !isOpen()) return;
    if (searchForm?.contains(event.target)) return;
    // composedPath : la liste d'une recherche a pu retirer l'élément visé entre-temps.
    if (kinship && event.composedPath().includes(kinship)) return;
    close();
  });
}
