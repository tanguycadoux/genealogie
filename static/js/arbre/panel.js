// Panneau de l'arbre : le résumé de la personne sélectionnée (identité, naissance,
// décès, place dans l'arbre) et ses actions : centrer l'arbre sur elle, ouvrir sa fiche,
// voir son réseau, chercher son
// lien de parenté.
//
// Le balisage du panneau est dans la page (éléments [data-role="panel…"], voir
// apps/core/templates/core/tree.html) ; ce module le remplit et y branche les
// événements. Sur grand écran, il est à droite de l'arbre ; sur petit écran, en bas, par
// dessus (feuille) : c'est le gabarit qui en décide, par ses classes.

import { urlFor } from "../shared/api.js";
import { eventLine, filiationLabel, sexLabel, siblingLabel } from "../shared/people.js";

/** « 1 génération au-dessus », « 2 générations au-dessous »… pour une génération du contrat. */
function generationLabel(generation) {
  if (generation === 0) return "génération de la personne centrale";
  const count = Math.abs(generation);
  const plural = count > 1 ? "s" : "";
  return `${count} génération${plural} ${generation > 0 ? "au-dessus" : "au-dessous"}`;
}

/**
 * Branche le panneau. `find(name)` trouve un élément [data-role=name] du point de
 * montage. Rappels : `onCenter(person)`, `onClose()`,
 * `onKinship(person)` (lien de parenté). Renvoie null s'il n'y a pas de panneau.
 */
export function createPanel(find, config, { onCenter, onClose, onKinship }) {
  const root = find("panel");
  if (!root) return null;
  const ui = {
    name: find("panel-name"),
    sex: find("panel-sex"),
    events: find("panel-events"),
    place: find("panel-place"),
    close: find("panel-close")?.querySelector("button"),
    center: find("panel-center")?.querySelector("button"),
    link: find("panel-link")?.querySelector("a"),
    map: find("panel-map")?.querySelector("a"),
    network: find("panel-network")?.querySelector("a"),
    timeline: find("panel-timeline")?.querySelector("a"),
    kinship: find("panel-kinship")?.querySelector("button"),
  };
  let current = null;

  ui.close?.addEventListener("click", () => onClose());
  ui.center?.addEventListener("click", () => current && onCenter(current));
  ui.kinship?.addEventListener("click", () => current && onKinship(current));

  /** Lignes sur la place de la personne dans l'arbre affiché. */
  function placeLines(person, central, places, others) {
    // Éventail : les parents qui n'y ont pas de place (adoption, par exemple).
    const extra = others.map(
      ({ person: parent, kind }) =>
        `Autre parent : ${parent.display_name} (filiation ${filiationLabel(kind)}).`,
    );
    if (central) return ["Personne centrale de l'arbre.", ...extra];
    const lines = [];
    const sibling = siblingLabel(person.sibling, person.sex);
    if (sibling) lines.push(`${sibling} de la personne centrale.`);
    else if (person.generations.length) {
      const where = person.generations.map(generationLabel).join(", ");
      lines.push(`${where.charAt(0).toUpperCase()}${where.slice(1)}.`);
    } else {
      lines.push("Conjoint ou conjointe d'une personne de la lignée.");
    }
    if (places > 1) {
      lines.push(
        `Implexe : elle figure à ${places} places de l'arbre, toutes encadrées. Ses ` +
          "ascendants et descendants ne sont dessinés qu'à l'une d'elles ; les autres " +
          "(bord en tirets) sont des renvois.",
      );
    } else if (person.implex) {
      lines.push("Implexe : elle est atteinte par plusieurs chemins.");
    }
    return [...lines, ...extra];
  }

  function paragraphs(lines) {
    return lines.map((text) => {
      const p = document.createElement("p");
      p.textContent = text;
      return p;
    });
  }

  /**
   * Ouvre (ou met à jour) le panneau pour `person` (TreePerson du contrat). `central` :
   * c'est la personne centrale ; `places` : nombre de cartes de la personne ; `focus` :
   * donner le focus au titre du panneau.
   */
  function show(person, { central, places, others = [], focus }) {
    current = person;
    root.removeAttribute("data-blank");
    ui.name.textContent = person.display_name;
    if (ui.sex) ui.sex.textContent = sexLabel(person.sex);
    if (ui.events) {
      const rows = [eventLine(person.birth), eventLine(person.death)].filter(Boolean);
      ui.events.replaceChildren(...paragraphs(rows.length ? rows : ["Naissance et décès inconnus"]));
    }
    if (ui.place) ui.place.replaceChildren(...paragraphs(placeLines(person, central, places, others)));
    if (ui.link) ui.link.href = urlFor(config.personUrl, person.id);
    if (ui.map && config.mapUrl) ui.map.href = urlFor(config.mapUrl, person.id);
    if (ui.network && config.networkUrl) ui.network.href = urlFor(config.networkUrl, person.id);
    if (ui.timeline && config.timelineUrl) ui.timeline.href = urlFor(config.timelineUrl, person.id);
    // L'arbre est déjà centré sur la personne centrale.
    if (ui.center) ui.center.disabled = central;
    root.hidden = false;
    // Le focus va au titre du panneau, pour qu'un lecteur d'écran l'annonce.
    if (focus) ui.name.focus();
  }

  /** La carte sans personne de l'arbre : il n'en reste que le lien de parenté. */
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
