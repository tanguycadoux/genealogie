// Boîte des commandes posée sur un affichage en pleine page (réseau, frise, cartes) : sur petit
// écran (étroit ou bas), elle est repliée en un bouton loupe (les classes « roomy: » du
// gabarit la gardent ouverte sur grand écran).

/** La boîte reste ouverte : le contraire d'un écran étroit ou bas (« roomy », app.css). */
export const ROOMY = "(min-width: 640px) and (min-height: 480px)";

/** Branche le bouton `toggle` sur la boîte `box` ; `onOpen` : la boîte vient d'être
 * ouverte par lui. Renvoie la fonction qui l'ouvre ou la referme. */
export function setUpBox(toggle, box, onOpen) {
  function open(shown) {
    box?.classList.toggle("hidden", !shown);
    box?.classList.toggle("flex", shown);
    toggle?.setAttribute("aria-expanded", String(shown));
  }
  toggle?.addEventListener("click", () => {
    const shown = toggle.getAttribute("aria-expanded") !== "true";
    open(shown);
    if (shown) onOpen?.();
  });
  return open;
}
