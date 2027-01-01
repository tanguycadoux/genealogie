// Les gestes sur une personne d'un dessin, les mêmes sur le réseau, l'arbre, l'éventail et
// la frise (#124) : clic ou Entrée (ou Espace) la sélectionne, Ctrl ou Cmd la choisit dans
// un lien de parenté, double-clic centre dessus, le survol et le focus montrent son
// info-bulle. Chaque élément est un bouton nommé pour les lecteurs d'écran.
//
// Module partagé : il n'importe aucun affichage.

/**
 * Branche les gestes sur les éléments d'une sélection D3, chacun une personne.
 * - `person(datum)` : sa personne (`datum.person` par défaut) ;
 * - `name(datum)` : son nom pour les lecteurs d'écran (suivi de « afficher son résumé ») ;
 * - `lines(datum)` : les lignes de son info-bulle ;
 * - `tooltip` : l'élément de l'info-bulle ; `panelId` : celui du panneau qu'elle ouvre ;
 * - `hints` : { onPointerEnter(event, lines), onFocus(event, lines), hideTooltip() } (la zone de
 *   dessin de canvas.js les a) ;
 * - `onSelect(person, { add })`, `onCenter(person)` ;
 * - `onClick(datum)`, facultatif : avant la sélection à la souris ;
 * - `onFocus(event, datum)`, facultatif : à la place de l'info-bulle au focus.
 */
export function bindPerson(
  selection,
  { person = (datum) => datum.person, name, lines, tooltip, panelId, hints, onSelect, onCenter, onClick, onFocus },
) {
  const adds = (event) => event.ctrlKey || event.metaKey;
  selection
    .attr("tabindex", 0)
    .attr("role", "button")
    .attr("aria-controls", panelId || null)
    .attr("aria-describedby", tooltip.id || null)
    .attr("aria-label", (datum) => `${name(datum)} : afficher son résumé`)
    .on("click", (event, datum) => {
      // Le clic ne doit pas atteindre le fond, qui fermerait le panneau.
      event.stopPropagation();
      onClick?.(datum);
      onSelect(person(datum), { add: adds(event) });
    })
    .on("dblclick", (event, datum) => {
      event.stopPropagation();
      if (!adds(event)) onCenter(person(datum));
    })
    .on("keydown", (event, datum) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      event.stopPropagation();
      onSelect(person(datum), { add: adds(event) });
    })
    .on("pointerenter", (event, datum) => hints.onPointerEnter(event, lines(datum)))
    .on("pointerleave", () => hints.hideTooltip())
    .on("focus", (event, datum) => {
      if (onFocus) onFocus(event, datum);
      else hints.onFocus(event, lines(datum));
    })
    .on("blur", () => hints.hideTooltip());
}
