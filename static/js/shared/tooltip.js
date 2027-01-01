// L'info-bulle des dessins : quelques lignes de texte près du pointeur ou de l'élément qui
// a le focus.

/** Taille d'un rem en pixels : pour placer l'info-bulle en rem. */
function remInPixels() {
  return parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
}

/**
 * Info-bulle `element` de la zone `container` (élément positionné, qui la contient).
 * Renvoie { show, hide, onPointerEnter, onFocus }.
 */
export function createTooltip(container, element) {
  /** Montre des lignes près du point (x, y), en pixels relatifs à la zone. */
  function show(lines, x, y) {
    element.replaceChildren(
      ...lines.map((line, index) => {
        const p = document.createElement("p");
        p.textContent = line;
        if (index === 0) p.className = "font-medium";
        return p;
      }),
    );
    element.classList.remove("hidden");
    const rem = remInPixels();
    const box = container.getBoundingClientRect();
    const margin = 0.75 * rem;
    // À droite et au-dessous du point, ou de l'autre côté s'il n'y a pas la place.
    let left = x + margin;
    let top = y + margin;
    if (left + element.offsetWidth > box.width) left = Math.max(0, x - margin - element.offsetWidth);
    if (top + element.offsetHeight > box.height) top = Math.max(0, y - margin - element.offsetHeight);
    element.style.left = `${left / rem}rem`;
    element.style.top = `${top / rem}rem`;
  }

  function hide() {
    element.classList.add("hidden");
  }

  /** Au survol : sous le pointeur (pas au toucher). */
  function onPointerEnter(event, lines) {
    if (event.pointerType === "touch") return;
    const box = container.getBoundingClientRect();
    show(lines, event.clientX - box.left, event.clientY - box.top);
  }

  /** Au focus du clavier : près de l'élément. */
  function onFocus(event, lines) {
    const box = container.getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    show(lines, own.right - box.left, own.bottom - box.top);
  }

  return { show, hide, onPointerEnter, onFocus };
}
