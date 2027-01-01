// La personne sélectionnée d'un dessin de personnes et le lien de parenté (#124), les mêmes
// gestes sur le réseau, l'arbre et la frise : un clic sélectionne, Ctrl+clic choisit la
// seconde personne d'un lien, un clic sur le fond ou Échap ferme tout. La personne
// sélectionnée est dans l'état (`selection`), les deux du lien aussi (`de`, `a`).
//
// Module partagé : il n'importe aucun affichage.

import { createKinshipTool } from "./kinship.js";

/**
 * Branche la sélection et l'outil « lien de parenté ». `find(name)` trouve un élément
 * [data-role=name] du point de montage ; `store` : l'état (display.js) ; `panel` : le
 * panneau de la personne (panel.js), ou null.
 *
 * Ce que l'affichage apporte :
 * - `entry(id)` : ce qu'il dessine de la personne (null ou undefined si elle n'y est pas) ;
 * - `mark(entry)` : la marque sur le dessin (null : plus de sélection) ;
 * - `details(entry)` : [personne, contexte] pour le panneau ;
 * - `settle(entry)`, facultatif : le panneau est en place (cadrage du dessin à côté) ;
 * - `ready()`, facultatif : le dessin peut montrer la carte sans personne ;
 * - `first(id)`, facultatif : la première personne d'un lien est-elle à sélectionner ;
 * - `focusPerson(id)` : donne le focus à la personne dans le dessin ;
 * - `onPath()` : le lien de parenté affiché change ;
 * - `onPathName(person)` : clic sur un nom du chemin ;
 * - `revealed()`, facultatif : l'élément du panneau à faire défiler jusqu'à la vue.
 */
export function createSelection(
  find,
  config,
  store,
  {
    panel,
    entry,
    mark,
    details,
    settle,
    ready = () => true,
    first = () => true,
    focusPerson,
    onPath,
    onPathName,
    revealed = () => find("kinship"),
  },
) {
  const kinship = createKinshipTool(find, config, {
    onChange: () => onPath(),
    onState: (people) => {
      store.replace(people);
      follow();
    },
    onSelect: onPathName,
  });
  if (!kinship) {
    find("kinship-open")?.setAttribute("hidden", "");
    find("panel-kinship")?.setAttribute("hidden", "");
  }

  /** Montre la sélection de l'état courant ; `focus` : le donner au titre du panneau. */
  function show(focus = false) {
    const { selection } = store.state;
    const found = selection !== null ? entry(selection) : null;
    if (!found) {
      mark(null);
      // La première personne d'un lien peut être hors du dessin : la carte garde l'outil.
      if (ready() && kinship?.isOpen()) panel?.showBlank();
      else panel?.hide();
      settle?.(null);
      return;
    }
    mark(found);
    const button = find("panel-kinship");
    if (button) button.hidden = !kinship || kinship.isOpen();
    panel?.show(...details(found), { focus });
    settle?.(found);
  }

  /** Sélectionne une personne (null : ferme le panneau), sans nouvelle entrée d'historique. */
  function select(id, { focus = false } = {}) {
    const previous = store.state.selection;
    store.replace({ selection: id });
    show(focus);
    // Fermeture au clavier : le focus revient à la personne d'où l'on venait.
    if (id === null && previous !== null && focus) focusPerson(previous);
  }

  /** Ferme le panneau : la sélection, et le lien de parenté avec elle. */
  function clear(options) {
    kinship?.close();
    select(null, options);
  }

  /** La carte est celle de la première personne du lien, tant que l'outil est ouvert. */
  function selectFirst() {
    if (!kinship?.isOpen()) return;
    const { de } = kinship.state();
    store.set({ selection: first(de) ? de : null });
  }

  function follow() {
    selectFirst();
    store.replace();
    show();
  }

  /** L'outil est au bas de la carte : le fait défiler jusqu'à la vue. */
  function reveal(block = "nearest") {
    // Après le remplissage de la carte, qui en change la hauteur.
    requestAnimationFrame(() => revealed()?.scrollIntoView({ block }));
  }

  return {
    kinship,
    show,
    select,
    clear,
    selectFirst,
    follow,
    reveal,
    /**
     * Un clic sur une personne du dessin : pour la place de l'outil qui l'attend, s'il y
     * en a une. Sinon elle est sélectionnée et, l'outil ouvert, devient la première
     * personne d'un nouveau lien. Avec Ctrl (`add`), elle est la seconde (outil fermé :
     * après la personne déjà sélectionnée).
     */
    choose(person, add) {
      if (kinship?.take(person)) return;
      if (!add || !kinship) {
        if (kinship?.isOpen()) kinship.set({ de: person.id, a: null }, { notify: true });
        select(person.id, { focus: true });
        return;
      }
      const start = kinship.isOpen() ? kinship.state().de : store.state.selection;
      if (start === null) kinship.pick(person);
      else if (start !== person.id) kinship.set({ de: start, a: person.id }, { notify: true });
    },
    /** « Lien de parenté » depuis le panneau de `person`. */
    pick(person) {
      kinship?.pick(person);
      reveal();
    },
    /** « Lien de parenté » de la boîte des commandes : avec `person` en premier, s'il y en a. */
    open(person) {
      if (person) kinship.pick(person);
      else {
        panel?.showBlank();
        kinship.open();
      }
    },
    /** Un clic dans le vide efface tout, sauf si l'outil attend une personne du dessin. */
    background() {
      if (!kinship?.isAiming()) clear();
    },
    /** Précédent et suivant du navigateur : le lien suit l'entrée d'historique. */
    restore() {
      if (!kinship) return;
      const { de, a } = store.state;
      if (de === null && a === null) kinship.close();
      else kinship.set({ de, a });
    },
    /** Échap : y a-t-il quelque chose à fermer ? */
    isOpen: () => store.state.selection !== null || Boolean(kinship?.isOpen()),
    element: () => find("kinship"),
  };
}
