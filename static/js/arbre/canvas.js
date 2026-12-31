// La zone de dessin commune à l'arbre classique (view.js) et à l'éventail (fan-view.js) :
// le svg avec son zoom, l'info-bulle, les couleurs selon le sexe.

// D3 v7, copie locale (static/vendor/d3/, voir le README) : le bundle UMD définit
// `globalThis.d3` quand on l'importe.
import "../../vendor/d3/d3.min.js";

const d3 = globalThis.d3;

// Couleurs et symbole selon le sexe (le symbole seul suffit à les distinguer, sans
// couleur), comme dans le graphe en réseau.
const SEX_STYLES = {
  M: { symbol: d3.symbolSquare, card: "fill-male-container stroke-male", mark: "fill-male" },
  F: { symbol: d3.symbolCircle, card: "fill-female-container stroke-female", mark: "fill-female" },
};
const OTHER_SEX_STYLE = {
  symbol: d3.symbolDiamond,
  card: "fill-surface-container-high stroke-outline",
  mark: "fill-outline",
};

export function sexStyle(person) {
  return SEX_STYLES[person.sex] ?? OTHER_SEX_STYLE;
}

// Chemin de parenté : le reste est atténué.
export const DIMMED = "opacity-15";

/** Vrai si la personne a demandé moins d'animations (réglage du système). */
function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Taille d'un rem en pixels : pour placer l'info-bulle en rem. */
function remInPixels() {
  return parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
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
 * `tooltip`), avec zoom et déplacement. `label` : son nom accessible ; `maxZoom` : zoom au
 * plus ; `onBackground()` : clic sur le fond ; `onHome()` : la zone a changé de taille sans
 * qu'on ait touché au dessin, à réajuster ; `onZoom(échelle)`, facultatif.
 */
export function createCanvas(container, { tooltip, label, maxZoom, onBackground, onHome, onZoom }) {
  const svg = d3
    .select(container)
    .insert("svg", ":first-child")
    .attr("class", "absolute inset-0 size-full touch-none select-none")
    .attr("role", "group")
    .attr("aria-label", label);
  const scene = svg.append("g");

  // Pas de viewBox : une unité du dessin vaut un pixel, et le zoom (transform de la
  // scène) fait le reste. Tant qu'on n'a pas touché au dessin, il est réajusté quand la
  // zone change de taille (mise en page qui se termine, fenêtre, panneau).
  const canvas = { svg, scene, touched: false };
  const observer = new ResizeObserver(() => {
    if (!canvas.touched) onHome();
  });
  observer.observe(container);

  // Zoom (molette, pincement) et déplacement (glisser le fond). Pas de zoom au
  // double-clic : il sert à recentrer l'arbre. D3 n'envoie pas de clic après un
  // déplacement.
  const zoom = d3
    .zoom()
    .scaleExtent([0.03, maxZoom])
    .on("zoom", (event) => {
      scene.attr("transform", event.transform);
      onZoom?.(event.transform.k);
      if (event.sourceEvent) canvas.touched = true;
    });
  svg.call(zoom).on("dblclick.zoom", null);
  svg.on("click", () => onBackground());

  // Info-bulle : quelques lignes de texte, placées près du point (x, y), en pixels
  // relatifs à la zone, convertis en rem.
  function showTooltip(lines, x, y) {
    tooltip.replaceChildren(
      ...lines.map((line, index) => {
        const p = document.createElement("p");
        p.textContent = line;
        if (index === 0) p.className = "font-medium";
        return p;
      }),
    );
    tooltip.classList.remove("hidden");
    const rem = remInPixels();
    const box = container.getBoundingClientRect();
    const margin = 0.75 * rem;
    let left = x + margin;
    let top = y + margin;
    if (left + tooltip.offsetWidth > box.width) left = Math.max(0, x - margin - tooltip.offsetWidth);
    if (top + tooltip.offsetHeight > box.height) top = Math.max(0, y - margin - tooltip.offsetHeight);
    tooltip.style.left = `${left / rem}rem`;
    tooltip.style.top = `${top / rem}rem`;
  }

  canvas.hideTooltip = () => tooltip.classList.add("hidden");

  /** Info-bulle sous le pointeur (pas au toucher). */
  canvas.onPointerEnter = (event, lines) => {
    if (event.pointerType === "touch") return;
    const box = container.getBoundingClientRect();
    showTooltip(lines, event.clientX - box.left, event.clientY - box.top);
  };

  /** Info-bulle près de l'élément qui a le focus. */
  canvas.onFocus = (event, lines) => {
    const box = container.getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    showTooltip(lines, own.right - box.left, own.bottom - box.top);
  };

  /** Transformation qui montre la zone (x, y, largeur, hauteur) du dessin, centrée. */
  canvas.transformFor = (x, y, width, height, maxScale, margin = 40) => {
    const box = container.getBoundingClientRect();
    const scale = Math.min(
      maxScale,
      box.width / (width + 2 * margin),
      box.height / (height + 2 * margin),
    );
    return {
      scale,
      transform: d3.zoomIdentity
        .translate(box.width / 2, box.height / 2)
        .scale(scale)
        .translate(-(x + width / 2), -(y + height / 2)),
    };
  };

  /** Le point (0, 0) du dessin au milieu de la zone, à l'échelle `scale`. */
  canvas.centeredOn = (scale) => {
    const box = container.getBoundingClientRect();
    return d3.zoomIdentity.translate(box.width / 2, box.height / 2).scale(scale);
  };

  canvas.apply = (transform, animate) => {
    const target = !animate || prefersReducedMotion() ? svg : svg.transition().duration(500);
    target.call(zoom.transform, transform);
  };

  /** Retire le dessin (changement de vue). */
  canvas.destroy = () => {
    observer.disconnect();
    canvas.hideTooltip();
    svg.remove();
  };

  return canvas;
}
