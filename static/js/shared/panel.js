// Le panneau de la personne sélectionnée, le même sur le réseau, l'arbre et la frise
// (#124) : identité, événements, actions (centrer, ouvrir la fiche, voir un autre
// affichage, lien de parenté). Chaque affichage y ajoute ce qui lui est propre (place dans
// le dessin, proches).
//
// Le balisage est dans la page (éléments [data-role="panel…"]) ; ce module le remplit et y
// branche les événements. Un bouton ou un lien absent du gabarit est ignoré. Sur grand
// écran, le panneau est à droite du dessin ; sur petit écran, en bas, par dessus (feuille) :
// c'est le gabarit qui en décide, par ses classes.
//
// Module partagé : il n'importe aucun affichage.

import { urlFor } from "./api.js";
import { eventLine, sexLabel } from "./people.js";

// Liens du panneau vers la personne : [data-role=panel-…] et l'URL de la configuration.
const LINKS = {
  link: "personUrl",
  map: "mapUrl",
  tree: "treeUrl",
  network: "networkUrl",
  timeline: "timelineUrl",
};

/** Un paragraphe par ligne. */
export function paragraphs(lines) {
  return lines.map((text) => {
    const p = document.createElement("p");
    p.textContent = text;
    return p;
  });
}

/** Naissance et décès connus de la personne. */
function lifeEvents(person) {
  const rows = [eventLine(person.birth), eventLine(person.death)].filter(Boolean);
  return rows.length ? rows : ["Naissance et décès inconnus"];
}

/**
 * Branche le panneau. `find(name)` trouve un élément [data-role=name] du point de
 * montage. Rappels : `onCenter(person)`, `onClose()`, `onKinship(person)` (lien de
 * parenté). Ce que l'affichage apporte, avec le `context` reçu par show() :
 * - `events(person, context)` : les lignes des événements (sinon naissance et décès) ;
 * - `place(person, context)` : les lignes de sa place dans le dessin ([data-role=panel-place]) ;
 * - `fill(person, context)` : le reste.
 * Renvoie { show, showBlank, hide }, ou null s'il n'y a pas de panneau.
 */
export function createPanel(
  find,
  config,
  { onCenter, onClose, onKinship, events = lifeEvents, place, fill },
) {
  const root = find("panel");
  if (!root) return null;
  const ui = {
    name: find("panel-name"),
    sex: find("panel-sex"),
    events: find("panel-events"),
    place: find("panel-place"),
    close: find("panel-close")?.querySelector("button"),
    center: find("panel-center")?.querySelector("button"),
    kinship: find("panel-kinship")?.querySelector("button"),
  };
  const links = Object.entries(LINKS).map(([name, key]) => [
    find(`panel-${name}`)?.querySelector("a"),
    config[key],
  ]);
  let current = null;

  ui.close?.addEventListener("click", () => onClose());
  ui.center?.addEventListener("click", () => current && onCenter(current));
  ui.kinship?.addEventListener("click", () => current && onKinship(current));

  /**
   * Ouvre (ou met à jour) le panneau pour `person`. `context.central` : c'est la personne
   * centrale ; `focus` : donner le focus au titre du panneau.
   */
  function show(person, context, { focus }) {
    current = person;
    root.removeAttribute("data-blank");
    ui.name.textContent = person.display_name;
    if (ui.sex) ui.sex.textContent = sexLabel(person.sex);
    ui.events?.replaceChildren(...paragraphs(events(person, context)));
    if (place) ui.place?.replaceChildren(...paragraphs(place(person, context)));
    fill?.(person, context);
    for (const [link, url] of links) if (link && url) link.href = urlFor(url, person.id);
    // Le dessin est déjà centré sur la personne centrale.
    if (ui.center) ui.center.disabled = context.central;
    root.hidden = false;
    // Le focus va au titre du panneau, pour qu'un lecteur d'écran l'annonce.
    if (focus) ui.name.focus();
  }

  /** La carte sans personne : il n'en reste que le lien de parenté. */
  function showBlank() {
    current = null;
    root.setAttribute("data-blank", "");
    root.hidden = false;
  }

  function hide() {
    current = null;
    root.hidden = true;
  }

  return { show, showBlank, hide };
}
