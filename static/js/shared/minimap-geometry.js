// Géométrie de la vue d'ensemble (minimap.js) : les calculs, sans DOM.
//
// Le « monde » est le repère du dessin de l'affichage (pixels de la scène, années de la
// frise, projection de la carte) ; la « vignette » est la vue d'ensemble, en pixels. Un
// rectangle est { x, y, width, height } ; un repère (marque) en est un, la largeur et la
// hauteur facultatives (un point).

/** Le rectangle qui contient tous les repères, ou null s'il n'y en a aucun. */
export function boundsOf(marks) {
  if (!marks.length) return null;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const { x, y, width = 0, height = 0 } of marks) {
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x + width);
    maxY = Math.max(maxY, y + height);
  }
  return { x: minX, y: minY, width: maxX - minX, height: maxY - minY };
}

/**
 * Passage du monde à la vignette de taille `size` : le rectangle `bounds` y tient, centré,
 * avec `margin` pixels autour. Les deux axes ont la même échelle, sauf avec `stretch`
 * (la frise : des années en hauteur, des colonnes en largeur). `minSpan` : étendue la plus
 * petite du monde montré (un seul lieu, une seule personne).
 */
export function projection(bounds, size, { stretch = false, minSpan = 1, margin = 6 } = {}) {
  const spanX = Math.max(bounds.width, minSpan);
  const spanY = Math.max(bounds.height, minSpan);
  let scaleX = (size.width - 2 * margin) / spanX;
  let scaleY = (size.height - 2 * margin) / spanY;
  if (!stretch) scaleX = scaleY = Math.min(scaleX, scaleY);
  const offsetX = size.width / 2 - (bounds.x + bounds.width / 2) * scaleX;
  const offsetY = size.height / 2 - (bounds.y + bounds.height / 2) * scaleY;
  return {
    scaleX,
    scaleY,
    offsetX,
    offsetY,
    toMap: (x, y) => [x * scaleX + offsetX, y * scaleY + offsetY],
    toWorld: (x, y) => [(x - offsetX) / scaleX, (y - offsetY) / scaleY],
  };
}

/**
 * Le cadre de la partie visible `viewport` (monde) dans la vignette, en pixels : coupé à
 * ses bords, et d'au moins `min` de côté, pour rester visible même quand la vue est
 * partie loin du dessin.
 */
export function frameRect(view, viewport, size, min = 6) {
  const [left, top] = view.toMap(viewport.x, viewport.y);
  const [right, bottom] = view.toMap(viewport.x + viewport.width, viewport.y + viewport.height);
  const clip = (from, to, max) => {
    const start = Math.min(Math.max(from, 0), max - min);
    const end = Math.max(Math.min(to, max), start + min);
    return [start, Math.min(end, max) - start];
  };
  const [x, width] = clip(left, right, size.width);
  const [y, height] = clip(top, bottom, size.height);
  return { x, y, width, height };
}

/** Vrai si les deux rectangles se recouvrent. */
export function overlaps(a, b) {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/** Vrai si l'un des repères, transformé ({ x, y, k } : écran = monde × k + (x, y)), touche `rect`. */
export function marksTouch(marks, { x, y, k }, rect) {
  return marks.some((mark) =>
    overlaps(
      { x: mark.x * k + x, y: mark.y * k + y, width: (mark.width ?? 0) * k, height: (mark.height ?? 0) * k },
      rect,
    ),
  );
}

/**
 * Place d'une boîte de taille `size` en bas à droite de la zone `area`, à côté de ce qui
 * y est déjà (`obstacles`, dans le repère de la zone) : devant chacun, le plus petit des
 * deux déplacements, vers la gauche ou vers le haut, qui la garde dans la zone.
 * Renvoie { right, bottom } : les distances aux bords de la zone.
 */
export function cornerPlace(area, size, obstacles, gap = 12) {
  let right = gap;
  let bottom = gap;
  // Chaque tour écarte la boîte d'un obstacle, et ne la ramène jamais en arrière.
  for (let turn = 0; turn <= obstacles.length; turn += 1) {
    const box = {
      x: area.width - right - size.width,
      y: area.height - bottom - size.height,
      width: size.width,
      height: size.height,
    };
    const hit = obstacles.find((obstacle) => overlaps(box, obstacle));
    if (!hit) break;
    const left = area.width - hit.x + gap;
    const up = area.height - hit.y + gap;
    const fitsLeft = left + size.width <= area.width;
    const fitsUp = up + size.height <= area.height;
    if (fitsLeft && (!fitsUp || left - right < up - bottom)) right = left;
    else if (fitsUp) bottom = up;
    else break;
  }
  return { right, bottom };
}
