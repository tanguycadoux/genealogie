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
 * Le cadre de la partie visible `viewport` (monde) dans la vignette, en pixels : borné à
 * `inset` de ses bords, pour rester entier (coins arrondis compris), et d'au moins `min`
 * de côté, pour rester visible même quand la vue est partie loin du dessin.
 */
export function frameRect(view, viewport, size, { min = 6, inset = 3 } = {}) {
  const [left, top] = view.toMap(viewport.x, viewport.y);
  const [right, bottom] = view.toMap(viewport.x + viewport.width, viewport.y + viewport.height);
  const clip = (from, to, max) => {
    const start = Math.min(Math.max(from, inset), max - inset - min);
    const end = Math.max(Math.min(to, max - inset), start + min);
    return [start, end - start];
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
 * Distance au bas de la zone `area` d'un bloc { x, width, height } posé en bas, qui ne
 * doit rien recouvrir : il monte au-dessus de chaque obstacle (dans le repère de la zone)
 * qu'il toucherait, tant qu'il reste dans la zone.
 */
export function clearBottom(area, box, obstacles, gap = 12) {
  let bottom = gap;
  // Chaque tour monte le bloc, au plus une fois par obstacle.
  for (let turn = 0; turn < obstacles.length; turn += 1) {
    const placed = { ...box, y: area.height - bottom - box.height };
    const hit = obstacles.find((obstacle) => overlaps(placed, obstacle));
    if (!hit) break;
    const above = area.height - hit.y + gap;
    if (above + box.height > area.height) break;
    bottom = above;
  }
  return bottom;
}

/**
 * De combien déplacer le point { x, y } pour qu'il ne soit plus sous `block`, à `gap`
 * près : au-dessus de lui ou à sa droite, au plus court, sans sortir de la partie libre
 * `free` ({ left, width, height }). [0, 0] s'il n'est pas dessous, ou sans issue.
 */
export function stepAside({ x, y }, block, free, gap = 32) {
  const right = block.x + block.width + gap;
  const top = block.y - gap;
  const under = x > block.x - gap && x < right && y > top && y < block.y + block.height + gap;
  if (!under) return [0, 0];
  const moves = [];
  if (top >= gap) moves.push([0, top - y]);
  if (right <= free.left + free.width - gap) moves.push([right - x, 0]);
  moves.sort((a, b) => Math.hypot(...a) - Math.hypot(...b));
  return moves[0] ?? [0, 0];
}

/**
 * Les marges d'un cadrage ({ paddingTopLeft, paddingBottomRight }, en [x, y]) réduites en
 * proportion quand elles ne laisseraient pas `keep` pixels de la zone `size` : sans cela,
 * des marges plus grandes que la zone feraient zoomer au maximum.
 */
export function capPadding(size, { paddingTopLeft, paddingBottomRight }, keep = 160) {
  const [left, right] = shrink(paddingTopLeft[0], paddingBottomRight[0], size.width - keep);
  const [top, bottom] = shrink(paddingTopLeft[1], paddingBottomRight[1], size.height - keep);
  return { paddingTopLeft: [left, top], paddingBottomRight: [right, bottom] };
}

function shrink(start, end, room) {
  const ratio = Math.min(1, Math.max(0, room) / (start + end || 1));
  return [start * ratio, end * ratio];
}
