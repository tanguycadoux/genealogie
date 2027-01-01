// La zone de dessin commune au réseau, à l'arbre classique et à l'éventail : le svg avec son
// zoom, son info-bulle et son cadrage, à côté de ce qui est posé dessus.

// D3 v7, copie locale (static/vendor/d3/, voir le README) : le bundle UMD définit
// `globalThis.d3` quand on l'importe.
import "../../vendor/d3/d3.min.js";

import { marksTouch, stepAside } from "./minimap-geometry.js";
import { createMinimap } from "./minimap.js";
import { createTooltip } from "./tooltip.js";

const d3 = globalThis.d3;

// Délai du double-clic (ms), pendant lequel le dessin ne bouge pas sous le pointeur.
const DOUBLE_CLICK = 500;
// Facteur d'un cran de zoom (boutons de la vue d'ensemble).
const ZOOM_STEP = 1.5;

/** Vrai si la personne a demandé moins d'animations (réglage du système). */
export function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Raccourcit le texte d'un élément <text> pour qu'il tienne dans `width` (avec « … »). */
export function fitText(element, width) {
  let text = element.textContent;
  if (element.getComputedTextLength() <= width) return;
  while (text.length > 1 && element.getComputedTextLength() > width) {
    text = text.slice(0, -1);
    element.textContent = `${text.trimEnd()}…`;
  }
}

/**
 * Crée le svg dans `container` (élément positionné, qui contient déjà l'info-bulle
 * `tooltip`), avec zoom et déplacement. `label` : son nom accessible ; `minZoom` et
 * `maxZoom` : bornes du zoom ; `controls` et `panel`, facultatifs : la boîte des commandes et
 * le panneau de la personne, s'ils sont posés sur le dessin, qui se cadre alors à côté ;
 * `onBackground()` : clic sur le fond ; `onHome()` : la zone a changé de taille sans qu'on
 * ait touché au dessin, à réajuster ; `onZoom(échelle)`, facultatif ; `minimap` : la boîte
 * de la vue d'ensemble (minimap.js), facultative, et `onFit()` : son « Tout voir ».
 * L'affichage donne à `canvas.setOverview()` les repères de la vue d'ensemble, avant de
 * cadrer son dessin : le cadrage évite alors qu'ils passent sous la boîte.
 *
 * L'affichage met `touched` à vrai quand la personne a choisi ce qu'elle regarde (zoom,
 * déplacement, « Tout voir »…), et appelle `clicked()` à chaque clic sur une personne.
 */
export function createCanvas(
  container,
  { tooltip, label, minZoom = 0.03, maxZoom, controls, panel, onBackground, onHome, onZoom, minimap, onFit },
) {
  const svg = d3
    .select(container)
    .insert("svg", ":first-child")
    .attr("class", "absolute inset-0 size-full touch-none select-none")
    .attr("role", "group")
    .attr("aria-label", label);
  const scene = svg.append("g");

  // Pas de viewBox : une unité du dessin vaut un pixel, et le zoom (transform de la
  // scène) fait le reste. Tant qu'on n'a pas touché au dessin, il est réajusté quand la
  // zone change de taille (mise en page qui se termine, fenêtre, panneau) ; ensuite, rien ne
  // bouge sous le pointeur (entre les deux clics d'un double-clic, par exemple).
  const { hide, onPointerEnter, onFocus } = createTooltip(container, tooltip);
  const canvas = { svg, scene, touched: false, hideTooltip: hide, onPointerEnter, onFocus };
  let clickedAt = -Infinity;
  let framing = null;
  canvas.clicked = () => {
    clickedAt = performance.now();
  };
  /** Annule un cadrage en attente (afterClick). */
  canvas.cancelFraming = () => clearTimeout(framing);
  /**
   * Appelle `frame()`, qui déplace le dessin : tout de suite, ou, après un clic sur une
   * personne, une fois passé le délai d'un double-clic.
   */
  canvas.afterClick = (frame) => {
    canvas.cancelFraming();
    const wait = clickedAt + DOUBLE_CLICK - performance.now();
    if (wait > 0) framing = setTimeout(frame, wait);
    else frame();
  };
  const observer = new ResizeObserver(() => {
    if (!canvas.touched) onHome();
  });
  observer.observe(container);

  // Zoom (molette, pincement) et déplacement (glisser le fond). Pas de zoom au
  // double-clic : il sert à recentrer. D3 n'envoie pas de clic après un déplacement.
  const zoom = d3
    .zoom()
    .scaleExtent([minZoom, maxZoom])
    .on("zoom", (event) => {
      scene.attr("transform", event.transform);
      onZoom?.(event.transform.k);
      overview.update();
      if (event.sourceEvent) canvas.touched = true;
    });
  svg.call(zoom).on("dblclick.zoom", null);
  svg.on("click", () => onBackground());

  /** La personne règle elle-même la vue : plus de cadrage automatique. */
  function take() {
    canvas.cancelFraming();
    canvas.touched = true;
    hide();
  }

  function zoomBy(factor) {
    take();
    const target = prefersReducedMotion() ? svg : svg.transition().duration(200);
    target.call(zoom.scaleBy, factor);
  }

  let marks = () => [];
  const overview = createMinimap(minimap, {
    container,
    viewport() {
      const transform = d3.zoomTransform(svg.node());
      const [x, y] = transform.invert([0, 0]);
      return { x, y, width: container.clientWidth / transform.k, height: container.clientHeight / transform.k };
    },
    centerOn(x, y) {
      take();
      svg.interrupt().call(zoom.translateTo, x, y);
    },
    zoomIn: () => zoomBy(ZOOM_STEP),
    zoomOut: () => zoomBy(1 / ZOOM_STEP),
    fit: () => onFit?.(),
    minSpan: 200,
  });
  /** `next()` : les repères de la vue d'ensemble (voir minimap.js), au dessin courant. */
  canvas.setOverview = (next) => {
    marks = next;
    overview.setContent(next);
  };
  /** Les repères ont bougé (simulation) : la vue d'ensemble est redessinée sous peu. */
  canvas.refreshOverview = () => overview.invalidate();

  /**
   * La partie du dessin que ne couvrent ni le panneau (à droite, ou en bas) ni, sur grand
   * écran, la boîte des commandes (à gauche) : { left, width, height }.
   */
  function freeArea() {
    const area = container.getBoundingClientRect();
    let left = 0;
    let right = area.width;
    let height = area.height;
    const box = controls?.getBoundingClientRect();
    if (box?.width && box.width < area.width / 2) left = box.right - area.left;
    if (panel && !panel.hidden) {
      const cover = panel.getBoundingClientRect();
      if (cover.width < area.width / 2) right = cover.left - area.left;
      else height = Math.max(0, cover.top - area.top);
    }
    return { left, width: Math.max(0, right - left), height };
  }

  /** Transformation qui montre la zone (x, y, largeur, hauteur) du dessin, centrée dans `free`. */
  function transformIn(free, x, y, width, height, maxScale, margin) {
    const scale = Math.min(
      maxScale,
      free.width / (width + 2 * margin),
      free.height / (height + 2 * margin),
    );
    return {
      scale,
      transform: d3.zoomIdentity
        .translate(free.left + free.width / 2, free.height / 2)
        .scale(scale)
        .translate(-(x + width / 2), -(y + height / 2)),
    };
  }

  /** Comme transformIn, dans la place libre ; si un repère passait sous le bloc de la vue
   * d'ensemble (en bas à gauche), au-dessus ou à côté de lui, selon ce qui laisse le dessin
   * le plus grand. */
  canvas.transformFor = (x, y, width, height, maxScale, margin = 40) => {
    const free = freeArea();
    const view = transformIn(free, x, y, width, height, maxScale, margin);
    const box = overview.rect();
    if (!box) return view;
    const area = container.getBoundingClientRect();
    const corner = { x: box.left - area.left, y: box.top - area.top, width: box.width, height: box.height };
    const shown = marks().filter(
      (mark) => mark.x >= x - margin && mark.x <= x + width + margin && mark.y >= y - margin && mark.y <= y + height + margin,
    );
    const { x: dx, y: dy, k } = view.transform;
    if (!marksTouch(shown, { x: dx, y: dy, k }, corner)) return view;
    const smaller = [
      { ...free, height: Math.min(free.height, corner.y) },
      {
        ...free,
        left: Math.max(free.left, corner.x + corner.width),
        width: free.left + free.width - Math.max(free.left, corner.x + corner.width),
      },
    ]
      .filter((part) => part.width > 0 && part.height > 0)
      .map((part) => transformIn(part, x, y, width, height, maxScale, margin))
      .sort((a, b) => b.scale - a.scale);
    // Trop peu de place à côté : mieux vaut passer sous le bloc que réduire à presque rien.
    return smaller[0]?.scale >= view.scale / 3 ? smaller[0] : view;
  };

  /** Le point (0, 0) du dessin au milieu de la zone, à l'échelle `scale`. */
  canvas.centeredOn = (scale) => {
    const { left, width, height } = freeArea();
    return d3.zoomIdentity.translate(left + width / 2, height / 2).scale(scale);
  };

  /** Applique une transformation ; `animate` : en douceur, sauf avec moins d'animations. */
  canvas.apply = (transform, animate, duration = 500) => {
    const target = !animate || prefersReducedMotion() ? svg : svg.transition().duration(duration);
    target.call(zoom.transform, transform);
  };

  /** Déplace le dessin juste assez pour que ni le panneau ni le bloc ne cachent (x, y). */
  canvas.keepVisible = (x, y) => {
    const current = d3.zoomTransform(svg.node());
    const [left, top] = current.apply([x, y]);
    const free = freeArea();
    const margin = 40;
    // Seulement ce que le panneau couvre : un point hors champ ailleurs y reste.
    const box = container.getBoundingClientRect();
    const end = free.left + free.width;
    const dx = end < box.width && left > end - margin ? end - margin - left : 0;
    const dy = free.height < box.height && top > free.height - margin ? free.height - margin - top : 0;
    let [ex, ey] = [0, 0];
    const dock = overview.rect();
    if (dock) {
      const block = { x: dock.left - box.left, y: dock.top - box.top, width: dock.width, height: dock.height };
      [ex, ey] = stepAside({ x: left + dx, y: top + dy }, block, free);
    }
    if (!dx && !dy && !ex && !ey) return;
    const moved = d3.zoomIdentity.translate(current.x + dx + ex, current.y + dy + ey).scale(current.k);
    canvas.apply(moved, true, 300);
  };

  /** Retire le dessin (changement de vue). */
  canvas.destroy = () => {
    observer.disconnect();
    overview.destroy();
    canvas.cancelFraming();
    canvas.hideTooltip();
    svg.remove();
  };

  return canvas;
}
