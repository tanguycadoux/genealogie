// Graphe en réseau des personnes (#42) : point d'entrée du module.
//
// Le module ne parle qu'à l'API (GET /api/v1/reseau, /api/v1/personnes pour la
// recherche, PUT et DELETE /api/v1/reseau/positions pour la disposition). La page lui fournit un point de montage, l'élément [data-reseau], dont les
// attributs data-* donnent les URL et la personne de départ (voir
// apps/core/templates/core/network.html et docs/architecture.md). Les éléments
// [data-role] qu'il contient (titre, commandes, zone du graphe, panneau…) sont
// facultatifs.
//
// Ergonomie : un clic (ou Entrée) sur une personne la sélectionne : le panneau latéral
// montre son résumé et ses proches, et son réseau proche est mis en évidence (le reste
// est atténué). Depuis le panneau : « Centrer le réseau ici » (ou double-clic sur la
// personne), « Ouvrir la fiche » et « Arbre ». Échap, le bouton « Fermer » ou un clic
// sur le fond ferment le panneau. L'adresse de la page suit (history) : la personne centrale et les
// degrés (une entrée d'historique par recentrage), la sélection (?selection=, sans
// nouvelle entrée).
//
// Chemin de parenté (#65) : l'outil (shared/kinship.js) choisit deux personnes, dans la
// recherche ou depuis le panneau. Le chemin est mis en évidence, les personnes qui
// manquent au réseau affiché sont ajoutées (sans enregistrer leur place), et les deux
// personnes sont dans l'adresse (?de=, ?a=).
//
// Disposition (#53) : un seul plan pour tous les réseaux, l'année en cours au centre et
// chacun autour, selon son année de naissance. Les positions sont enregistrées en base
// quand le graphe est au repos, pour le retrouver identique ; « Réinitialiser la
// disposition » efface tout.

import { ApiError, getJSON, urlFor } from "../shared/api.js";
import { setUpBox } from "../shared/box.js";
import { lifeDates } from "../shared/people.js";
import { depthSetting, labelDepth, showDepthSlider, shownDepth } from "../shared/depth.js";
import { createKinshipTool, readKinship, writeKinship } from "../shared/kinship.js";
import { setUpSearch } from "../shared/search.js";
import { buildGraph, familyIndex, neighborhood, pathNodes, relatives, withPath } from "./graph.js";
import { createPanel } from "./panel.js";
import { createSaver } from "./positions.js";
import { createView } from "./view.js";

for (const mount of document.querySelectorAll("[data-reseau]")) {
  start(mount);
}

/** Entier lu dans un attribut data-* ou l'adresse ; null s'il est vide ou invalide. */
function integer(value) {
  const number = Number.parseInt(value ?? "", 10);
  return Number.isNaN(number) ? null : number;
}

function start(mount) {
  const config = {
    api: mount.dataset.api,
    search: mount.dataset.search,
    personUrl: mount.dataset.personUrl,
    pageUrl: mount.dataset.pageUrl,
    wholeUrl: mount.dataset.wholeUrl,
    positions: mount.dataset.positions,
    positionsLimit: integer(mount.dataset.positionsLimit),
    csrf: mount.dataset.csrf,
    kinship: mount.dataset.kinship,
    person: mount.dataset.personApi,
    allDegrees: integer(mount.dataset.allDegrees),
  };
  const role = (name) => mount.querySelector(`[data-role="${name}"]`);
  const ui = {
    title: role("title"),
    dates: role("dates"),
    box: role("box"),
    toggle: role("toggle"),
    toggleName: role("toggle-name"),
    controls: role("controls"),
    status: role("status"),
    graph: role("graph"),
    tooltip: role("tooltip"),
    help: role("help"),
    panel: role("panel"),
    degrees: role("degrees"),
    degreesValue: role("degrees-value"),
    whole: role("whole")?.querySelector("button"),
    fit: role("fit")?.querySelector("button"),
    reset: role("reset")?.querySelector("button"),
    saveStatus: role("save-status"),
    kinshipOpen: role("kinship-open")?.querySelector("button"),
    searchForm: role("search-form"),
    searchInput: role("search-input"),
    searchResults: role("search-results"),
  };
  if (!ui.graph || !ui.tooltip) return;

  // Ce qui n'a de sens qu'avec JavaScript est caché par la page : on le montre.
  for (const element of [ui.controls, ui.graph, ui.help]) element?.removeAttribute("hidden");
  const openBox = setUpBox(ui.toggle, ui.box, () => ui.searchInput?.focus());

  // État affiché : la personne centrale (null : réseau entier), les degrés choisis
  // (null : tous) et la personne sélectionnée (null : aucune). Il est aussi
  // dans l'historique du navigateur.
  let state = {
    person: integer(mount.dataset.person),
    degrees: integer(mount.dataset.degrees),
    selection: integer(new URLSearchParams(location.search).get("selection")),
    ...readKinship(location.search),
  };
  // Dernière personne centrale, pour revenir du réseau entier.
  let lastPerson = state.person;
  let request = null;
  // Données du réseau affiché : la réponse de l'API, et l'index de la famille, chemin de
  // parenté compris.
  let network = null;
  let family = null;
  // Suffixe du titre de la page (« · Généalogie »), gardé tel que la page l'a écrit.
  const titleSuffix = document.title.includes(" · ")
    ? document.title.slice(document.title.lastIndexOf(" · "))
    : "";

  // Vrai si le graphe affiché contient des personnes ajoutées pour un chemin.
  let extended = false;

  const center = (person) => {
    if (person.id === state.person) return;
    navigate({ ...state, person: person.id });
  };

  // Enregistrement de la disposition : sans URL (page d'un autre gabarit), rien.
  const saver = config.positions
    ? createSaver(config, {
        isBusy: () => view.isDragging(),
        onError: (message) => setSaveStatus(message),
        onSaved: () => setSaveStatus(""),
      })
    : null;

  const view = createView(ui.graph, {
    tooltip: ui.tooltip,
    panel: ui.panel,
    controls: ui.box,
    panelId: ui.panel?.id,
    onSelect: (person, { add }) => choose(person, add),
    onCenter: center,
    // Un clic dans le vide efface tout : la sélection et le lien de parenté. Sauf quand
    // l'outil attend une personne du dessin : le clic l'a seulement manquée.
    onBackground: () => {
      if (!kinship?.isAiming()) clear();
    },
    onSettle: (nodes) => saver?.settle(nodes),
  });

  const panel = createPanel(role, config, {
    onSelect: (person) => choose(person, false),
    onCenter: center,
    onScope: () => showSelection(false),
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
      history.replaceState(state, "", pageUrl(state));
      followFirst();
    },
    // Un nom du chemin : le graphe le désigne, la carte reste sur la première personne.
    onSelect: (person) => view.focusNode(person.id),
  });
  if (!kinship) {
    role("kinship-open")?.setAttribute("hidden", "");
    role("panel-kinship")?.setAttribute("hidden", "");
  }

  /** Ferme la carte : la sélection, et le lien de parenté avec elle. */
  function clear(options) {
    kinship?.close();
    select(null, options);
  }

  /** L'outil est au bas de la carte : le fait défiler jusqu'à la vue. */
  function revealKinship() {
    // Après le remplissage de la carte, qui en change la hauteur.
    requestAnimationFrame(() => role("kinship")?.scrollIntoView({ block: "nearest" }));
  }

  /** La carte est celle de la première personne du lien, tant que l'outil est ouvert. */
  function followFirst() {
    if (kinship?.isOpen()) state = { ...state, selection: kinship.state().de };
    history.replaceState(state, "", pageUrl(state));
    showSelection(false);
  }

  /**
   * Un clic sur une personne du graphe : pour la place de l'outil qui l'attend, s'il y en a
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

  function setSaveStatus(text) {
    if (ui.saveStatus) ui.saveStatus.textContent = text;
  }

  function pageUrl({ person, degrees, selection, de, a }) {
    const url = person === null ? config.wholeUrl : urlFor(config.pageUrl, person);
    const params = new URLSearchParams();
    if (person !== null && degrees !== null) params.set("degres", degrees);
    if (selection !== null) params.set("selection", selection);
    writeKinship(params, { de, a });
    return params.size ? `${url}?${params}` : url;
  }

  /** Va vers un nouvel état : nouvelle entrée de l'historique, puis chargement. */
  function navigate(next) {
    state = next;
    history.pushState(state, "", pageUrl(state));
    load();
  }

  /**
   * Sélectionne une personne du réseau affiché (null : ferme le panneau). La sélection
   * remplace l'entrée courante de l'historique : pas une entrée par clic.
   */
  function select(personId, { focus = false } = {}) {
    const previous = state.selection;
    state = { ...state, selection: personId };
    history.replaceState(state, "", pageUrl(state));
    showSelection(focus);
    // Fermeture au clavier : le focus revient au nœud d'où l'on venait.
    if (personId === null && previous !== null && focus) view.focusNode(previous);
  }

  /** Montre la sélection de l'état courant : anneau, panneau, réseau proche en évidence. */
  function showSelection(focus) {
    const person = state.selection !== null ? family?.persons.get(state.selection) : null;
    // Un chemin de parenté affiché l'emporte sur le réseau proche de la sélection.
    const path = kinship?.result();
    const showing = Boolean(path?.chain.length);
    if (!person) {
      view.select(null);
      if (!showing) view.highlight(null);
      if (kinship?.isOpen()) panel?.showBlank();
      else panel?.hide();
      return;
    }
    view.select(person.id);
    const button = role("panel-kinship");
    if (button) button.hidden = !kinship || kinship.isOpen();
    if (!showing) view.highlight(neighborhood(family, person.id, panel ? panel.scope() : 1));
    panel?.show(person, relatives(family, person.id), {
      expandable: person.expandable,
      central: person.id === network.root,
      focus,
    });
    // La carte, posée sur le graphe, ne doit pas cacher la personne.
    view.keepVisible(person.id);
  }

  /**
   * Dessine le chemin de parenté de l'outil sur le réseau chargé (ou le retire) : ajoute
   * les personnes qui manquent, puis met le chemin en évidence.
   */
  function showKinship() {
    if (!network) return;
    const path = kinship?.result();
    const found = Boolean(path?.chain.length);
    const shown = found ? withPath(network, path) : { network, added: 0 };
    // Le graphe n'est redessiné que si des personnes arrivent ou repartent.
    if (shown.network !== network || extended) {
      extended = shown.network !== network;
      family = familyIndex(shown.network);
      view.render(buildGraph(shown.network, view.positions()), { keep: true });
    }
    if (found) revealKinship();
    const nodes = found ? pathNodes(path) : { ids: null };
    view.showPath(nodes.ids, nodes.around);
    if (kinship?.isOpen()) state = { ...state, selection: kinship.state().de };
    if (state.selection !== null && !family.persons.has(state.selection)) {
      state = { ...state, selection: null };
      history.replaceState(state, "", pageUrl(state));
    }
    showSelection(false);
    let text = statusText();
    if (shown.added) {
      const s = shown.added > 1 ? "s" : "";
      text += ` ${shown.added} personne${s} ajoutée${s} pour montrer le chemin.`;
    }
    setStatus(text);
  }

  function setStatus(text, isError = false) {
    if (!ui.status) return;
    ui.status.textContent = text;
    ui.status.classList.toggle("text-error", isError);
    ui.status.classList.toggle("text-on-surface-variant", !isError);
  }

  /** Met à jour l'en-tête et les commandes d'après le réseau reçu. */
  function showHeader() {
    const root = network.persons.find((person) => person.id === network.root) ?? null;
    const title = root ? `Réseau · ${root.display_name}` : "Réseau entier";
    if (ui.title) ui.title.textContent = title;
    if (ui.dates) ui.dates.textContent = root ? lifeDates(root) : "";
    if (ui.toggleName) ui.toggleName.textContent = root ? root.display_name : "";
    document.title = `${title}${titleSuffix}`;
    if (ui.degrees) {
      if (root) {
        showDepthSlider(ui.degrees, ui.degreesValue, {
          setting: state.degrees,
          known: network.depth,
          all: "tous",
        });
      } else {
        ui.degrees.disabled = true;
        if (ui.degreesValue) ui.degreesValue.textContent = "–";
      }
    }
    if (ui.whole) {
      ui.whole.setAttribute("aria-pressed", String(!root));
      // Depuis le réseau entier, le bouton ramène à la dernière personne centrale.
      ui.whole.disabled = !root && lastPerson === null;
    }
  }

  function statusText() {
    const count = network.persons.length;
    const people = `${count} personne${count > 1 ? "s" : ""}`;
    if (network.truncated) {
      const which =
        network.root === null ? "les premières saisies" : "les plus proches de la personne centrale";
      return `Réseau tronqué : seules ${people} sont affichées (${which}), la limite étant atteinte.`;
    }
    if (network.root === null) return `Réseau entier : ${people}.`;
    const shown = shownDepth(network.degrees, network.depth);
    const degrees = `${shown} degré${shown > 1 ? "s" : ""}`;
    return `${people} à ${degrees} au plus.`;
  }

  /**
   * Charge et dessine le réseau de l'état courant ; annule un chargement en cours.
   * `fresh` : ne pas repartir des positions affichées (après une réinitialisation).
   */
  async function load({ fresh = false } = {}) {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    const current = state;
    mount.setAttribute("aria-busy", "true");
    setStatus("Chargement du réseau…");
    try {
      network = await getJSON(
        config.api,
        current.person === null
          ? {}
          : {
              personne: current.person,
              degres: current.degrees ?? config.allDegrees,
              profondeur: true,
            },
        { signal },
      );
      family = familyIndex(network);
      if (current.person !== null) lastPerson = current.person;
      showHeader();
      view.render(buildGraph(network, fresh ? new Map() : view.positions()));
      extended = false;
      // Le chemin de parenté reprend sa place ; une sélection hors du graphe est oubliée.
      showKinship();
    } catch (error) {
      if (error.name === "AbortError") return;
      setStatus(
        error instanceof ApiError ? error.message : "Le graphe n'a pas pu être affiché.",
        true,
      );
      if (!(error instanceof ApiError)) console.error(error);
    } finally {
      if (!signal.aborted) mount.removeAttribute("aria-busy");
    }
  }

  // Précédent et suivant du navigateur.
  window.addEventListener("popstate", (event) => {
    if (!event.state || !("person" in event.state)) return;
    state = { selection: null, de: null, a: null, ...event.state };
    // La sélection et le chemin suivent l'entrée d'historique.
    if (kinship) {
      if (state.de === null && state.a === null) kinship.close();
      else kinship.set(state);
    }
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

  // Degrés : la valeur suit le curseur ; le graphe change quand on le lâche.
  ui.degrees?.addEventListener("input", () => labelDepth(ui.degrees, ui.degreesValue, "tous"));
  ui.degrees?.addEventListener("change", () => {
    if (state.person !== null) navigate({ ...state, degrees: depthSetting(ui.degrees) });
  });

  ui.whole?.addEventListener("click", () => {
    if (state.person !== null) navigate({ ...state, person: null });
    else if (lastPerson !== null) navigate({ ...state, person: lastPerson });
  });

  ui.fit?.addEventListener("click", () => view.fit());
  ui.kinshipOpen?.addEventListener("click", () => {
    openBox(false);
    if (!kinship || kinship.isOpen()) return;
    const person = state.selection !== null ? family?.persons.get(state.selection) : null;
    // L'outil s'ouvre dans la carte : avec la personne sélectionnée en premier, s'il y en a une.
    if (person) kinship.pick(person);
    else {
      panel?.showBlank();
      kinship.open();
    }
  });

  if (saver) {
    ui.reset?.addEventListener("click", async () => {
      const ok = window.confirm(
        "Réinitialiser la disposition ? Toutes les positions enregistrées seront effacées, " +
          "pour tous les réseaux.",
      );
      if (!ok) return;
      try {
        await saver.reset();
        load({ fresh: true });
      } catch {
        // Message déjà affiché (onError) ; le graphe reste tel quel.
      }
    });
    // La page se ferme ou passe en arrière-plan : ce qui attend part tout de suite.
    window.addEventListener("pagehide", () => saver.flush({ keepalive: true }));
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") saver.flush({ keepalive: true });
    });
  } else {
    role("reset")?.setAttribute("hidden", "");
  }

  setUpSearch(config, ui, (person) => {
    openBox(false);
    navigate({ ...state, person: person.id, selection: null });
  });

  history.replaceState(state, "", location.href);
  kinship?.set({ de: state.de, a: state.a });
  load();
}
