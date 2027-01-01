// Les bulles d'aide et de légende au pied de la boîte d'un affichage : chacune s'ouvre sous
// la boîte, ou par-dessus elle quand la place manque dessous, sans dépasser du dessin.
// Échap ferme celle qu'on a ouverte en donnant le focus à son bouton.
//
// Module partagé : il n'importe aucun affichage.

// Écart gardé avec le bord du dessin.
const MARGIN = 12;

/** Place les bulles (.help-bubble) du point de montage quand elles vont s'ouvrir. */
export function placeBubbles(mount) {
  for (const bubble of mount.querySelectorAll(".help-bubble")) {
    const place = () => {
      const anchor = bubble.offsetParent?.getBoundingClientRect();
      if (!anchor) return;
      const area = mount.getBoundingClientRect();
      const below = area.bottom - anchor.bottom - MARGIN;
      const above = anchor.top - area.top - MARGIN;
      bubble.style.maxHeight = "none";
      const up = below < bubble.scrollHeight && above > below;
      bubble.toggleAttribute("data-up", up);
      bubble.style.maxHeight = `${Math.max(up ? above : below, 0)}px`;
    };
    const group = bubble.parentElement;
    for (const type of ["pointerenter", "focusin"]) group.addEventListener(type, place);
    group.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      // Seule la bulle se ferme, pas le panneau.
      event.stopPropagation();
      event.target.blur();
    });
  }
}
