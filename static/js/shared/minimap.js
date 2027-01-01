// La vue d'ensemble, commune à tous les affichages (arbre, éventail, réseau, frise,
// cartes) : tout le dessin en petit, le cadre de la partie visible (cliquer ou glisser
// pour se déplacer) et les boutons zoomer, dézoomer, tout voir. Son balisage est dans le
// gabarit (core/includes/minimap.html) ; elle se replie, et l'est d'emblée sur petit écran.
//
// Elle ne connaît pas l'affichage, seulement son adaptateur :
//
//   container   élément du dessin : la vue d'ensemble est cachée quand il l'est
//   viewport()  partie visible, { x, y, width, height } dans le repère du dessin
//   centerOn(x, y)  met ce point au milieu de la vue
//   zoomIn(), zoomOut(), fit()
//   stretch     facultatif : les deux axes ont chacun leur échelle (frise)
//   minSpan     facultatif : étendue la plus petite montrée
//
// Le contenu (setContent) est une liste de repères { x, y, width, height, color, path,
// stroke, min }, dans le même repère : `color` est le nom d'une couleur du thème
// (« --color-male ») ; `path`, facultatif, un tracé SVG dessiné à la place du rectangle
// (x, y, width, height en restant l'encombrement) ; `stroke` : tracé en trait et non
// rempli ; `min` : son côté le plus petit dans la vignette, en pixels (2 par défaut). Il n'est redessiné que quand le dessin change (invalidate) ; un déplacement de
// la vue (update) ne bouge que le cadre.
//
// La vue d'ensemble est dans un bloc posé en bas à gauche (data-minimap-dock, avec la barre
// des années sur les migrations). Le module monte ce bloc au-dessus de ce qu'il
// recouvrirait : les éléments marqués data-minimap-avoid (la feuille du panneau, sur petit
// écran) et l'attribution de la carte. La place qu'il prend en bas est écrite dans
// --dock-space, sur la section : la boîte du haut et les bulles s'arrêtent avant lui.

import { boundsOf, clearBottom, frameRect, projection } from "./minimap-geometry.js";

// Délai entre deux dessins du contenu pendant qu'il bouge (simulation du réseau).
const REDRAW_DELAY = 150;
// Part de la partie visible parcourue par une flèche du clavier.
const KEY_STEP = 0.2;
// Écran étroit ou bas (téléphone, debout ou couché) : la vue d'ensemble est repliée au
// départ (le contraire de « roomy », static/src/app.css).
const SMALL_SCREEN = "(max-width: 639px), (max-height: 479px)";

/**
 * Branche la boîte `element` (ou rien) sur `adapter`. Renvoie
 * { setContent(marks), invalidate(), update(), rect(), destroy() }.
 * `setContent` : une fonction qui renvoie les repères, ou un tableau.
 */
export function createMinimap(element, adapter) {
  if (!element) {
    const nothing = () => {};
    return { setContent: nothing, invalidate: nothing, update: nothing, rect: () => null, destroy: nothing };
  }
  const part = (name) => element.querySelector(`[data-minimap="${name}"]`);
  const overview = part("overview");
  const canvas = overview.querySelector("canvas");
  const frame = part("frame");
  const toggle = part("toggle");
  const dock = element.closest("[data-minimap-dock]");
  const scope = element.closest("section") ?? document.body;
  const listeners = new AbortController();
  const { signal } = listeners;

  let content = () => [];
  let marks = [];
  let view = null;
  let redraw = null;
  let pending = null;
  let drawn = "";

  const shown = () => !element.hidden;
  const size = () => ({ width: overview.clientWidth, height: overview.clientHeight });
  // La taille de la vignette et la densité de l'écran : la toile est dessinée pour elles.
  const format = () => `${overview.clientWidth}×${overview.clientHeight}@${window.devicePixelRatio}`;

  function colorOf(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "gray";
  }

  function drawContent() {
    redraw = null;
    marks = content();
    const bounds = boundsOf(marks);
    element.hidden = !bounds || !adapter.container.offsetWidth;
    place();
    if (element.hidden) return;
    view = null;
    if (overview.hidden) return;
    const { width, height } = size();
    const ratio = window.devicePixelRatio || 1;
    drawn = format();
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    view = projection(bounds, { width, height }, adapter);
    const context = canvas.getContext("2d");
    const colors = new Map();
    const toScene = () =>
      context.setTransform(
        view.scaleX * ratio, 0, 0, view.scaleY * ratio, view.offsetX * ratio, view.offsetY * ratio,
      );
    for (const mark of marks) {
      if (!colors.has(mark.color)) colors.set(mark.color, colorOf(mark.color));
      context.fillStyle = context.strokeStyle = colors.get(mark.color);
      if (mark.path) {
        toScene();
        const path = new Path2D(mark.path);
        if (mark.stroke) {
          context.lineWidth = 1 / view.scaleX;
          context.stroke(path);
        } else {
          context.fill(path);
        }
        continue;
      }
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      const [x, y] = view.toMap(mark.x, mark.y);
      const w = (mark.width ?? 0) * view.scaleX;
      const h = (mark.height ?? 0) * view.scaleY;
      // Au moins `min` pixels : un repère reste visible, quel que soit le dessin.
      const min = mark.min ?? 2;
      context.fillRect(x - Math.max(0, min - w) / 2, y - Math.max(0, min - h) / 2, Math.max(min, w), Math.max(min, h));
    }
    moveFrame();
  }

  function moveFrame() {
    pending = null;
    if (!view || !shown() || overview.hidden) return;
    const { x, y, width, height } = frameRect(view, adapter.viewport(), size());
    frame.style.transform = `translate(${x}px, ${y}px)`;
    frame.style.width = `${width}px`;
    frame.style.height = `${height}px`;
  }

  const update = () => {
    pending ??= requestAnimationFrame(moveFrame);
  };

  /** Monte le bloc au-dessus de ce qu'il recouvrirait, et dit la place qu'il prend. */
  function place() {
    const parent = dock?.offsetParent;
    // Bloc caché (rien à montrer) : il ne prend plus de place.
    if (!parent) {
      scope.style.removeProperty("--dock-space");
      return;
    }
    const area = parent.getBoundingClientRect();
    const obstacles = [...scope.querySelectorAll("[data-minimap-avoid], .leaflet-control-attribution")]
      .map((item) => item.getBoundingClientRect())
      .filter((box) => box.width && box.height)
      .map((box) => ({ x: box.left - area.left, y: box.top - area.top, width: box.width, height: box.height }));
    const height = dock.offsetHeight;
    const bottom = clearBottom(area, { x: dock.offsetLeft, width: dock.offsetWidth, height }, obstacles);
    dock.style.bottom = `${bottom}px`;
    scope.style.setProperty("--dock-space", `${bottom + height}px`);
  }

  function open(expanded) {
    overview.hidden = !expanded;
    toggle.setAttribute("aria-expanded", String(expanded));
    const label = expanded ? "Replier la vue d'ensemble" : "Déplier la vue d'ensemble";
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
    drawContent();
  }

  const centre = ({ x, y, width, height }) => [x + width / 2, y + height / 2];

  // Cliquer met le point au milieu de la vue ; glisser la déplace. Saisi dans le cadre, il
  // ne saute pas : il suit le pointeur.
  let grab = null;
  const worldAt = (event) => {
    const box = overview.getBoundingClientRect();
    return view.toWorld(event.clientX - box.left, event.clientY - box.top);
  };
  overview.addEventListener(
    "pointerdown",
    (event) => {
      if (event.button !== 0 || !view) return;
      event.preventDefault();
      overview.setPointerCapture(event.pointerId);
      const [x, y] = worldAt(event);
      const visible = adapter.viewport();
      const inside =
        x >= visible.x && x <= visible.x + visible.width && y >= visible.y && y <= visible.y + visible.height;
      const [cx, cy] = centre(visible);
      grab = inside ? [x - cx, y - cy] : [0, 0];
      if (!inside) adapter.centerOn(x, y);
    },
    { signal },
  );
  // Un seul déplacement par image : sur un grand dessin, les mouvements ne s'empilent pas.
  let target = null;
  let following = null;
  overview.addEventListener(
    "pointermove",
    (event) => {
      if (!grab) return;
      const [x, y] = worldAt(event);
      target = [x - grab[0], y - grab[1]];
      following ??= requestAnimationFrame(() => {
        following = null;
        adapter.centerOn(...target);
      });
    },
    { signal },
  );
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    overview.addEventListener(type, () => (grab = null), { signal });
  }

  element.addEventListener(
    "keydown",
    (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      const move = moves[event.key];
      if (move) {
        const visible = adapter.viewport();
        const [x, y] = centre(visible);
        adapter.centerOn(x + move[0] * KEY_STEP * visible.width, y + move[1] * KEY_STEP * visible.height);
      } else if (event.key === "+" || event.key === "=") {
        adapter.zoomIn();
      } else if (event.key === "-") {
        adapter.zoomOut();
      } else {
        return;
      }
      event.preventDefault();
    },
    { signal },
  );

  for (const [name, action] of [["zoom-in", "zoomIn"], ["zoom-out", "zoomOut"], ["fit", "fit"]]) {
    part(name)?.addEventListener("click", () => adapter[action](), { signal });
  }
  // Le choix reste sur la boîte : l'arbre et l'éventail se la passent.
  toggle.addEventListener(
    "click",
    () => {
      element.dataset.expanded = String(overview.hidden);
      open(overview.hidden);
    },
    { signal },
  );

  // La zone du dessin, ce qui est posé dessus, la vignette : la boîte se replace, le
  // dessin est refait si sa taille a changé, et le cadre suit.
  const resized = () => {
    const appears = element.hidden !== !(marks.length && adapter.container.offsetWidth);
    const stale = shown() && !overview.hidden && drawn !== format();
    if (appears || stale) drawContent();
    else place();
    update();
  };
  const observer = new ResizeObserver(resized);
  observer.observe(adapter.container);
  observer.observe(overview);
  // La densité change aussi sans changement de taille (autre écran, zoom du navigateur).
  const watchDensity = () =>
    window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`).addEventListener(
      "change",
      () => {
        resized();
        watchDensity();
      },
      { once: true, signal },
    );
  watchDensity();
  if (dock) observer.observe(dock);
  for (const item of scope.querySelectorAll("[data-minimap-avoid], .leaflet-control-attribution")) {
    observer.observe(item);
  }

  open(element.dataset.expanded ? element.dataset.expanded === "true" : !window.matchMedia(SMALL_SCREEN).matches);

  return {
    setContent(next) {
      clearTimeout(redraw);
      content = typeof next === "function" ? next : () => next;
      drawContent();
    },
    invalidate() {
      redraw ??= setTimeout(drawContent, REDRAW_DELAY);
    },
    update,
    /** La place qu'occupe le bloc à l'écran (getBoundingClientRect), ou null. */
    rect() {
      if (!dock) return null;
      place();
      return dock.getBoundingClientRect();
    },
    destroy() {
      listeners.abort();
      observer.disconnect();
      clearTimeout(redraw);
      cancelAnimationFrame(pending);
      cancelAnimationFrame(following);
      element.hidden = true;
    },
  };
}
