// Les bulles d'aide et de légende au pied de la boîte d'un affichage : chacune s'ouvre sous
// la boîte, ou par-dessus elle quand la place manque dessous, sans dépasser du dessin.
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
    for (const type of ["pointerenter", "focusin"]) bubble.parentElement.addEventListener(type, place);
  }
}
