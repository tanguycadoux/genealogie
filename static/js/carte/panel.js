// Panneau de la carte : le lieu sélectionné et ses événements, chacun avec les personnes
// qu'il concerne (liens vers leur fiche, vers la carte de leur lignée et vers leur lien de
// parenté). La même carte porte, sous le lieu, l'outil « lien de parenté » : sans lieu
// sélectionné, il n'en reste que lui.
//
// Le balisage est dans la page (apps/core/templates/core/map.html).

import { urlFor } from "../shared/api.js";
import { eventLabel } from "../shared/people.js";

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

/**
 * Branche le panneau. `find(name)` trouve un élément [data-role=name] du point de
 * montage. Rappels : `onCenter(person)` (carte de sa lignée), `onClose()`,
 * `onKinship(person, add)` (lien de parenté ; `add` : Ctrl ou Cmd, pour la seconde
 * personne) et `onName(person, add)` (clic sur un nom ; vrai si l'affichage l'a pris, au
 * lieu d'ouvrir la fiche). Renvoie null s'il n'y a pas de panneau.
 */
export function createPanel(find, config, { onCenter, onClose, onKinship, onName }) {
  const root = find("panel");
  if (!root) return null;
  const ui = {
    name: find("panel-name"),
    fullName: find("panel-full-name"),
    events: find("panel-events"),
    close: find("panel-close")?.querySelector("button"),
  };
  ui.close?.addEventListener("click", () => onClose());

  /** Un bouton rond avec la seule icône `name` ; `label` est son nom accessible. */
  function iconButton(name, label, onClick) {
    const button = element("button", "", "rounded-full p-1 text-on-surface-variant hover:bg-surface-container-high");
    button.type = "button";
    // La police des icônes est sur un élément intérieur : sur un bouton, la remise à
    // zéro des styles de Tailwind l'emporte sur elle.
    const icon = element("span", name, "material-symbols-rounded block select-none text-lg/none");
    icon.setAttribute("aria-hidden", "true");
    button.append(icon);
    button.title = label;
    button.setAttribute("aria-label", label);
    button.addEventListener("click", onClick);
    return button;
  }

  const adds = (event) => event.ctrlKey || event.metaKey;

  /** Une personne : lien vers sa fiche, sa lignée sur la carte, son lien de parenté. */
  function personLine(person, suffix = "") {
    const line = element("p", "", "flex items-center gap-1");
    const link = element("a", person.display_name, "text-primary underline");
    link.href = urlFor(config.personUrl, person.id);
    link.addEventListener("click", (event) => {
      if (onName?.(person, adds(event))) event.preventDefault();
    });
    const center = iconButton("center_focus_strong", `Carte de la lignée de ${person.display_name}`, () =>
      onCenter(person),
    );
    line.append(link, center);
    if (onKinship) {
      const label = `Lien de parenté de ${person.display_name}`;
      line.append(iconButton("route", label, (event) => onKinship(person, adds(event))));
    }
    if (suffix) line.append(element("span", suffix, "text-on-surface-variant"));
    return line;
  }

  function eventItem(event) {
    const item = element("li", "", "flex flex-col gap-0.5 border-t border-outline-variant pt-2");
    const title = [eventLabel(event.kind), event.date?.text ?? "date inconnue"].join(" · ");
    item.append(element("p", title, "font-medium"));
    if (event.description) item.append(element("p", event.description));
    // Lieu exact de l'événement, quand le marqueur est celui d'un lieu englobant.
    if (event.approximate) {
      item.append(
        element("p", `À ${event.place.name} (position approchée)`, "text-on-surface-variant"),
      );
    }
    for (const person of event.subjects) item.append(personLine(person));
    for (const { person, role } of event.others) item.append(personLine(person, `(${role})`));
    return item;
  }

  /** Ouvre le panneau pour `{ place, events }` ; `focus` : donner le focus à son titre. */
  function show({ place, events }, { focus }) {
    ui.name.textContent = place.name;
    if (ui.fullName) ui.fullName.textContent = place.full_name;
    ui.events?.replaceChildren(...events.map(eventItem));
    if (ui.events) ui.events.scrollTop = 0;
    root.removeAttribute("data-blank");
    root.hidden = false;
    root.scrollTop = 0;
    if (focus) ui.name.focus();
  }

  /** La carte sans lieu : il n'en reste que le lien de parenté. */
  function showBlank() {
    root.setAttribute("data-blank", "");
    root.hidden = false;
  }

  function hide() {
    root.hidden = true;
  }

  return { show, showBlank, hide };
}
