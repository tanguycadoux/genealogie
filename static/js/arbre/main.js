// Arbre classique (#16) et éventail des ancêtres (#69), deux vues de la même page : point
// d'entrée du module. La vue est dans l'adresse (?vue=eventail) ; en changer garde la
// personne centrale, la sélection et le lien de parenté.
//
// Le module ne parle qu'à l'API (GET /api/v1/arbre/{id}, et /api/v1/personnes pour la
// recherche). La page lui fournit un point de montage, l'élément [data-arbre], dont les
// attributs data-* donnent les URL, la personne centrale et les réglages (voir
// apps/core/templates/core/tree.html et docs/architecture.md). Les éléments [data-role]
// qu'il contient (titre, commandes, zone de l'arbre, panneau…) sont facultatifs.
//
// Ergonomie : un clic (ou Entrée) sur une personne la sélectionne : le panneau montre
// son résumé, avec « Centrer l'arbre ici » (ou double-clic sur la carte), « Ouvrir la
// fiche » et « Réseau ». Échap, le bouton « Fermer » ou un clic sur le fond ferment le
// panneau. L'adresse de la page suit (history) : la personne centrale et les réglages
// (une entrée d'historique par changement), la sélection (?selection=, sans nouvelle
// entrée).
//
// Chemin de parenté (#66) : l'outil (shared/kinship.js), dans le panneau, choisit deux
// personnes comme sur le réseau : un clic pour la première, Ctrl+clic pour la seconde,
// un clic sur le fond ferme tout. Le chemin est mis en évidence sur l'arbre affiché ; les
// personnes qu'il ne contient pas n'y sont pas ajoutées : le panneau les nomme, déplie le
// chemin complet et propose de l'ouvrir sur le réseau. Les deux personnes sont dans
// l'adresse (?de=, ?a=).
//
// Les positions sont calculées (layout.js) à chaque chargement : rien n'est enregistré.

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { setUpBox } from "../shared/box.js";
import { depthSetting, labelDepth, showDepthSlider, shownDepth } from "../shared/depth.js";
import { createKinshipTool, readKinship, writeKinship } from "../shared/kinship.js";
import { lifeDates } from "../shared/people.js";
import { setUpSearch } from "../shared/search.js";
import { layoutFan } from "./fan-layout.js";
import { createFanView } from "./fan-view.js";
import { layoutTree } from "./layout.js";
import { createPanel } from "./panel.js";
import { treePath } from "./path.js";
import { createView } from "./view.js";

const FAN = "eventail";
// Rayon de l'éventail selon l'année de naissance (sinon selon la génération).
const BY_BIRTH = "naissance";

for (const mount of document.querySelectorAll("[data-arbre]")) {
  start(mount);
}

/** Entier lu dans un attribut data-* ; null s'il est vide ou invalide. */
function integer(value) {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isNaN(number) ? null : number;
}

function start(mount) {
  const config = {
    api: mount.dataset.api,
    search: mount.dataset.search,
    personUrl: mount.dataset.personUrl,
    mapUrl: mount.dataset.mapUrl,
    pageUrl: mount.dataset.pageUrl,
    emptyUrl: mount.dataset.emptyUrl,
    networkUrl: mount.dataset.networkUrl,
    timelineUrl: mount.dataset.timelineUrl,
    kinship: mount.dataset.kinship,
    person: mount.dataset.personApi,
    allGenerations: integer(mount.dataset.allGenerations),
  };
  const role = (name) => mount.querySelector(`[data-role="${name}"]`);
  const ui = {
    title: role("title"),
    dates: role("dates"),
    controls: role("controls"),
    toggle: role("toggle"),
    toggleName: role("toggle-name"),
    box: role("box"),
    status: role("status"),
    graph: role("graph"),
    tooltip: role("tooltip"),
    help: role("help"),
    panel: role("panel"),
    ancestors: role("ancestors"),
    ancestorsValue: role("ancestors-value"),
    descendants: role("descendants"),
    descendantsValue: role("descendants-value"),
    siblings: role("siblings"),
    root: role("root")?.querySelector("button"),
    fit: role("fit")?.querySelector("button"),
    radius: role("radius"),
    generations: role("generations"),
    generationsValue: role("generations-value"),
    kinshipOpen: role("kinship-open")?.querySelector("button"),
    missing: role("kinship-missing"),
    missingText: role("kinship-missing-text"),
    missingLink: role("kinship-network")?.querySelector("a"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.graph || !ui.tooltip) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  ui.controls?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());

  // État affiché : la personne centrale (null : aucune, il faut en choisir une), les
  // générations d'ascendants et de descendants (null : toutes), la fratrie, et
  // la personne sélectionnée. Il est aussi dans l'historique du navigateur.
  let state = {
    person: integer(mount.dataset.person),
    ancestors: integer(mount.dataset.ancestors),
    descendants: integer(mount.dataset.descendants),
    siblings: mount.dataset.siblings !== "non",
    view: mount.dataset.view === FAN ? FAN : "arbre",
    generations: integer(mount.dataset.generations),
    radius: mount.dataset.radius === BY_BIRTH ? BY_BIRTH : "generation",
    selection: integer(new URLSearchParams(location.search).get("selection")),
    ...readKinship(location.search),
  };
  let request = null;
  // Données de l'arbre affiché : la réponse de l'API et sa disposition.
  let tree = null;
  let layout = null;
  const titleSuffix = document.title.includes(" · ")
    ? document.title.slice(document.title.lastIndexOf(" · "))
    : "";

  const center = (person) => {
    if (person.id === state.person) return;
    navigate({ ...state, person: person.id, selection: null });
  };

  const callbacks = {
    tooltip: ui.tooltip,
    panelId: ui.panel?.id,
    panel: ui.panel,
    controls: ui.box,
    onSelect: (person, { add }) => choose(person, add),
    onCenter: center,
    // Un clic dans le vide efface tout : la sélection et le lien de parenté. Sauf quand
    // l'outil attend une personne de l'arbre : le clic l'a seulement manquée.
    onBackground: () => {
      if (!kinship?.isAiming()) clear();
    },
  };
  // La vue dessinée (arbre ou éventail) : créée au premier chargement, remplacée quand on
  // change de vue.
  let view = null;
  let viewKind = null;

  function useView(kind) {
    if (kind === viewKind) return;
    view?.destroy();
    view = (kind === FAN ? createFanView : createView)(ui.graph, callbacks);
    viewKind = kind;
  }

  /** Montre les réglages, la légende et l'aide de la vue courante. */
  function showViewParts() {
    for (const part of mount.querySelectorAll("[data-view-only]")) {
      part.hidden = part.dataset.viewOnly !== state.view;
    }
    for (const input of ui.radius?.querySelectorAll("input") ?? []) {
      input.checked = input.value === state.radius;
    }
  }

  const panel = createPanel(role, config, {
    onCenter: center,
    onClose: () => clear({ focus: true }),
    onKinship: (person) => {
      kinship?.pick(person);
      revealKinship();
    },
  });

  const kinship = createKinshipTool(role, config, {
    onChange: () => showKinship(),
    onState: (people) => {
      state = { ...state, ...people };
      writeAddress();
      followFirst();
    },
    // Un nom du chemin : l'arbre le désigne, s'il y est.
    onSelect: (person) => {
      if (card(person.id)) view?.focusPerson(person.id);
      else setStatus(`${person.display_name} n'est pas dans ${drawing()}.`);
    },
  });
  if (!kinship) {
    role("kinship-open")?.setAttribute("hidden", "");
    role("panel-kinship")?.setAttribute("hidden", "");
  }

  /** « cet arbre » ou « cet éventail », pour les messages. */
  function drawing() {
    return state.view === FAN ? "cet éventail" : "cet arbre";
  }

  /** La (première) carte d'une personne de l'arbre affiché ; undefined si elle n'y est pas. */
  function card(personId) {
    return layout?.cards.find((item) => item.person.id === personId);
  }

  /** Ferme le panneau : la sélection, et le lien de parenté avec elle. */
  function clear(options) {
    kinship?.close();
    select(null, options);
  }

  /** Fait défiler le panneau jusqu'au lien de parenté, au bas de la carte. */
  function revealKinship() {
    // Après le remplissage du panneau, qui en change la hauteur.
    requestAnimationFrame(() => {
      const target = ui.missing && !ui.missing.hidden ? ui.missing : role("kinship");
      target?.scrollIntoView({ block: "nearest" });
    });
  }

  /** La carte est celle de la première personne du lien, tant que l'outil est ouvert. */
  function selectFirst() {
    if (!kinship?.isOpen()) return;
    const { de } = kinship.state();
    state = { ...state, selection: card(de) ? de : null };
  }

  function followFirst() {
    selectFirst();
    writeAddress();
    showSelection(false);
  }

  /**
   * Un clic sur une personne de l'arbre : pour la place de l'outil qui l'attend, s'il y en a
   * une. Sinon elle est sélectionnée et, l'outil ouvert, devient la première personne d'un
   * nouveau lien. Avec Ctrl, elle est la seconde (outil fermé : après la personne déjà
   * sélectionnée).
   */
  function choose(person, add) {
    if (kinship?.take(person)) return;
    if (!add || !kinship) {
      if (kinship?.isOpen()) kinship.set({ de: person.id, a: null }, { notify: true });
      select(person.id, { focus: true });
      return;
    }
    const first = kinship.isOpen() ? kinship.state().de : state.selection;
    if (first === null) kinship.pick(person);
    else if (first !== person.id) kinship.set({ de: first, a: person.id }, { notify: true });
  }

  function pageUrl(next) {
    const { person, ancestors, descendants, siblings, selection, de, a } = next;
    if (person === null) {
      return next.view === FAN ? `${config.emptyUrl}?vue=${FAN}` : config.emptyUrl;
    }
    const params = new URLSearchParams();
    if (ancestors !== null) params.set("ascendants", ancestors);
    if (descendants !== null) params.set("descendants", descendants);
    if (!siblings) params.set("fratrie", "non");
    if (next.view === FAN) params.set("vue", FAN);
    if (next.generations !== null) params.set("generations", next.generations);
    if (next.radius === BY_BIRTH) params.set("rayon", BY_BIRTH);
    if (selection !== null) params.set("selection", selection);
    writeKinship(params, { de, a });
    const url = urlFor(config.pageUrl, person);
    return params.size ? `${url}?${params}` : url;
  }

  // Le menu « Arbre » de l'en-tête : ses liens suivent l'état de la page, et changent de
  // vue sans la recharger (personne centrale, sélection et lien de parenté gardés).
  const viewLinks = document.querySelectorAll("a[data-tree-view]");

  function updateViewLinks() {
    for (const link of viewLinks) {
      const view = link.dataset.treeView;
      link.href = pageUrl({ ...state, view });
      link.toggleAttribute("data-active", view === state.view);
      // « Page courante » seulement sans personne, comme les autres liens de l'en-tête.
      if (view === state.view && state.person === null) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
  }

  /** Écrit l'état dans l'adresse (nouvelle entrée d'historique avec `push`). */
  function writeAddress(push = false) {
    history[push ? "pushState" : "replaceState"](state, "", pageUrl(state));
    updateViewLinks();
  }

  for (const link of viewLinks) {
    link.addEventListener("click", (event) => {
      // Ctrl, Cmd ou Maj : le lien s'ouvre ailleurs, comme d'ordinaire.
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      link.closest("details")?.removeAttribute("open");
      const view = link.dataset.treeView;
      if (view === state.view) return;
      if (state.person !== null) navigate({ ...state, view });
      else {
        state = { ...state, view };
        writeAddress();
        showViewParts();
      }
    });
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(next) {
    state = next;
    writeAddress(true);
    load();
  }

  /** Sélectionne une personne (null : ferme le panneau), sans nouvelle entrée d'historique. */
  function select(personId, { focus = false } = {}) {
    const previous = state.selection;
    state = { ...state, selection: personId };
    writeAddress();
    showSelection(focus);
    if (personId === null && previous !== null && focus) view?.focusPerson(previous);
  }

  function showSelection(focus) {
    const person = state.selection !== null ? card(state.selection) : null;
    if (!person) {
      view?.select(null);
      if (kinship?.isOpen()) panel?.showBlank();
      else panel?.hide();
      view?.frame(null);
      return;
    }
    view?.select(person.person.id);
    const button = role("panel-kinship");
    if (button) button.hidden = !kinship || kinship.isOpen();
    panel?.show(person.person, {
      central: person.person.id === tree.root,
      places: person.places,
      others: person.others,
      focus,
    });
    // Le panneau, posé sur le dessin, ne doit pas cacher la personne.
    view.frame(person.person.id);
  }

  /** Met en évidence le chemin de parenté de l'outil sur l'arbre affiché (ou le retire). */
  function showKinship() {
    if (!layout) return;
    const result = kinship?.result();
    const path = result?.chain.length ? treePath(result, layout) : null;
    selectFirst();
    // Une sélection hors de l'arbre affiché est oubliée.
    if (state.selection !== null && !card(state.selection)) state = { ...state, selection: null };
    writeAddress();
    // Le panneau d'abord : il réduit la zone de l'arbre, sur laquelle le zoom se règle.
    showSelection(false);
    showMissing(result, path);
    view?.showPath(path);
    const outside = path && (path.missing.length || path.cut);
    setStatus(`${statusText()}${outside ? ` Le chemin de parenté sort de ${drawing()}.` : ""}`);
    if (path) revealKinship();
  }

  /**
   * Ce que l'arbre ne montre pas du chemin : le signale dans le panneau, déplie le chemin
   * complet et propose de l'ouvrir sur le réseau.
   */
  function showMissing(result, path) {
    if (!ui.missing) return;
    const outside = Boolean(path && (path.missing.length || path.cut));
    ui.missing.hidden = !outside;
    if (!outside) return;
    const names = path.missing.map((person) => person.display_name).join(", ");
    ui.missingText.textContent = names
      ? `Hors de ${drawing()} : ${names}.`
      : `Une partie du chemin n'est pas tracée sur ${drawing()}.`;
    const details = role("kinship-path");
    if (details) details.open = true;
    if (ui.missingLink && config.networkUrl) {
      const params = new URLSearchParams({ selection: result.person });
      writeKinship(params, { de: result.person, a: result.other });
      ui.missingLink.href = `${urlFor(config.networkUrl, result.person)}?${params}`;
    }
  }

  function setStatus(text, isError = false) {
    if (!ui.status) return;
    ui.status.textContent = text;
    ui.status.classList.toggle("text-error", isError);
    ui.status.classList.toggle("text-on-surface-variant", !isError);
  }

  /** Met à jour l'en-tête et les réglages d'après l'arbre reçu (ou son absence). */
  function showHeader() {
    const root = tree?.persons.find((person) => person.id === tree.root) ?? null;
    const title = root ? `Arbre · ${root.display_name}` : "Arbre";
    if (ui.title) ui.title.textContent = title;
    // Sur petit écran, le nom reste lisible sur le bouton de la boîte repliée.
    if (ui.toggleName) ui.toggleName.textContent = root?.display_name ?? "";
    if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
    document.title = `${title}${titleSuffix}`;
    const fan = state.view === FAN;
    if (ui.generations && fan) {
      const depth = Math.max(layout?.depth ?? 1, 1);
      ui.generations.max = depth;
      ui.generations.value = Math.max(layout?.shown ?? depth, 1);
      ui.generations.disabled = !root;
      showGenerations();
    }
    for (const [input, output, key] of [
      [ui.ancestors, ui.ancestorsValue, "ancestors"],
      [ui.descendants, ui.descendantsValue, "descendants"],
    ]) {
      // L'éventail ne donne pas la profondeur : ses données ne règlent pas ces curseurs.
      if (!input || fan) continue;
      if (tree) {
        showDepthSlider(input, output, { setting: state[key], known: tree.depth[key], all: "tous" });
      }
    }
    if (ui.siblings) ui.siblings.checked = state.siblings;
    for (const button of [ui.root, ui.fit, ui.kinshipOpen]) if (button) button.disabled = !root;
  }

  /** « 4 », ou « toutes (6) » quand le curseur est au bout. */
  function showGenerations() {
    const { value, max } = ui.generations;
    if (ui.generationsValue) ui.generationsValue.textContent = value === max ? "toutes" : value;
  }

  function fanStatusText() {
    const ancestors = new Set(layout.cards.filter((c) => c.generation).map((c) => c.person.id)).size;
    const unknown = layout.unknown.length;
    const s = (count) => (count > 1 ? "s" : "");
    return (
      `${ancestors} ancêtre${s(ancestors)} sur ${layout.shown} génération${s(layout.shown)}` +
      `${layout.shown < layout.depth ? ` (${layout.depth} connues)` : ""}, ` +
      `${unknown} parent${s(unknown)} à trouver.`
    );
  }

  function statusText() {
    if (state.view === FAN) return fanStatusText();
    const count = tree.persons.length;
    const places = layout.cards.length;
    const people = `${count} personne${count > 1 ? "s" : ""}`;
    const repeated = places > count ? ` (${places} places : implexe)` : "";
    const generations = (count) => `${count} génération${count > 1 ? "s" : ""}`;
    return (
      `${people}${repeated} : ` +
      `ascendants sur ${generations(shownDepth(tree.ancestors, tree.depth.ancestors))}, ` +
      `descendants sur ${generations(shownDepth(tree.descendants, tree.depth.descendants))}.`
    );
  }

  /** Charge et dessine l'arbre de l'état courant ; annule un chargement en cours. */
  async function load() {
    request?.abort();
    showViewParts();
    if (state.person === null) {
      tree = null;
      layout = null;
      ui.graph.hidden = true;
      if (ui.help) ui.help.hidden = true;
      panel?.hide();
      showHeader();
      setStatus("Choisissez une personne pour afficher son arbre.");
      // La recherche est le seul geste possible : la boîte est ouverte, même sur téléphone.
      openBox(true);
      ui.searchInput?.focus();
      return;
    }
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement de l'arbre…");
    try {
      const fan = current.view === FAN;
      tree = await getJSON(
        urlFor(config.api, current.person),
        fan
          ? { ascendants: config.allGenerations, descendants: 0, fratrie: false }
          : {
              ascendants: current.ancestors ?? config.allGenerations,
              descendants: current.descendants ?? config.allGenerations,
              fratrie: current.siblings,
              profondeur: true,
            },
        { signal },
      );
      layout = fan
        ? layoutFan(tree, {
            generations: current.generations,
            byBirth: current.radius === BY_BIRTH,
          })
        : layoutTree(tree);
      showHeader();
      // La zone doit être visible avant le dessin (mesure du texte des cartes).
      ui.graph.hidden = false;
      if (ui.help) ui.help.hidden = false;
      useView(current.view);
      // Un panneau resté de l'arbre précédent fausserait le cadrage.
      if (state.selection === null && !kinship?.isOpen()) panel?.hide();
      view.render(layout);
      // Le chemin de parenté reprend sa place sur le nouvel arbre.
      showKinship();
    } catch (error) {
      if (error.name === "AbortError") return;
      setStatus(error instanceof ApiError ? error.message : "L'arbre n'a pas pu être affiché.", true);
      if (!(error instanceof ApiError)) console.error(error);
    } finally {
      if (!signal.aborted) mount.removeAttribute("aria-busy");
    }
  }

  // Précédent et suivant du navigateur.
  window.addEventListener("popstate", (event) => {
    if (!event.state || !("person" in event.state)) return;
    state = { view: "arbre", generations: null, radius: "generation", selection: null, de: null, a: null, ...event.state };
    // La sélection et le chemin suivent l'entrée d'historique.
    if (kinship) {
      if (state.de === null && state.a === null) kinship.close();
      else kinship.set(state);
    }
    updateViewLinks();
    load();
  });

  // Échap ferme le panneau (sauf dans la liste de recherche, qui gère sa propre Échap).
  mount.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || (state.selection === null && !kinship?.isOpen())) return;
    if (ui.searchForm?.contains(event.target)) return;
    // composedPath : la liste d'une recherche a pu retirer l'élément visé entre-temps.
    if (event.composedPath().includes(role("kinship"))) return;
    clear({ focus: true });
  });

  // Générations : la valeur suit le curseur ; l'arbre change quand on le lâche.
  for (const [input, output, key] of [
    [ui.ancestors, ui.ancestorsValue, "ancestors"],
    [ui.descendants, ui.descendantsValue, "descendants"],
  ]) {
    input?.addEventListener("input", () => labelDepth(input, output, "tous"));
    input?.addEventListener("change", () => {
      const value = depthSetting(input);
      if (state.person === null) state = { ...state, [key]: value };
      else navigate({ ...state, [key]: value });
    });
  }
  ui.siblings?.addEventListener("change", () => {
    const siblings = ui.siblings.checked;
    if (state.person === null) state = { ...state, siblings };
    else navigate({ ...state, siblings });
  });

  ui.radius?.addEventListener("change", (event) => {
    const next = { ...state, radius: event.target.value };
    if (state.person === null) state = next;
    else navigate(next);
  });
  ui.generations?.addEventListener("input", showGenerations);
  ui.generations?.addEventListener("change", () => {
    const { value, max } = ui.generations;
    navigate({ ...state, generations: value === max ? null : integer(value) });
  });

  ui.root?.addEventListener("click", () => view?.focusRoot());
  ui.fit?.addEventListener("click", () => view?.fit());
  ui.kinshipOpen?.addEventListener("click", () => {
    openBox(false);
    if (!kinship || kinship.isOpen()) return;
    const person = state.selection !== null ? card(state.selection)?.person : null;
    // L'outil s'ouvre dans le panneau : avec la personne sélectionnée en premier, s'il y en a une.
    if (person) kinship.pick(person);
    else {
      panel?.showBlank();
      kinship.open();
    }
  });

  setUpSearch(config, ui, (person) => {
    openBox(false);
    navigate({ ...state, person: person.id, selection: null });
  });

  history.replaceState(state, "", location.href);
  updateViewLinks();
  showViewParts();
  kinship?.set({ de: state.de, a: state.a });
  load();
}
