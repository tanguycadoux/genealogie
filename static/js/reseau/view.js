// Dessin du graphe en réseau avec D3 (graphe de forces), zoom, déplacement et info-bulle.
//
// Les couleurs viennent du thème (bloc @theme de static/src/app.css) par les classes
// Tailwind qui en découlent (fill-male-container, stroke-outline…) : aucune couleur en
// dur ici. Tailwind lit ce fichier (@source dans app.css) : les classes doivent y être
// écrites en entier.

// D3 v7, copie locale (static/vendor/d3/, voir le README) : le bundle UMD définit
// `globalThis.d3` quand on l'importe.
import "../../vendor/d3/d3.min.js";

import { personLines, unionLines } from "../shared/people.js";

const d3 = globalThis.d3;

// Au-delà de ce nombre de personnes, les noms ne sont plus écrits sous les nœuds (ils
// restent dans l'info-bulle) : le dessin resterait illisible et lent.
const LABEL_LIMIT = 250;
// Surface (en unités du dessin) des symboles de personnes : normale et centrale.
const PERSON_AREA = 180;
const ROOT_AREA = 420;
const UNION_RADIUS = 3;

// Forme et couleurs selon le sexe (la forme seule suffit à les distinguer, sans couleur).
const SEX_STYLES = {
  M: { symbol: d3.symbolSquare, className: "fill-male-container stroke-male" },
  F: { symbol: d3.symbolCircle, className: "fill-female-container stroke-female" },
};
const OTHER_SEX_STYLE = {
  symbol: d3.symbolDiamond,
  className: "fill-surface-container-high stroke-outline",
};

/** Vrai si la personne a demandé moins d'animations (réglage du système). */
function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Taille d'un rem en pixels : pour placer l'info-bulle en rem. */
function remInPixels() {
  return parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
}

/**
 * Crée la vue dans `container` (élément positionné, qui contient déjà l'info-bulle
 * `tooltip`). `onActivate(person)` est appelé quand on clique sur une personne (ou
 * Entrée, Espace au clavier). Renvoie { render(graph), fit() }.
 */
export function createView(container, { tooltip, onActivate }) {
  const svg = d3
    .select(container)
    .insert("svg", ":first-child")
    .attr("class", "absolute inset-0 size-full touch-none select-none")
    .attr("role", "group")
    .attr("aria-label", "Graphe en réseau");
  const scene = svg.append("g");
  const linkLayer = scene.append("g");
  const nodeLayer = scene.append("g");

  let simulation = null;
  let nodes = [];

  // Le centre du dessin (0, 0) est au milieu de la zone, quelle que soit sa taille.
  function resize() {
    const { width, height } = container.getBoundingClientRect();
    svg.attr("viewBox", [-width / 2, -height / 2, width, height]);
  }
  resize();
  new ResizeObserver(resize).observe(container);

  // Zoom (molette, pincement) et déplacement (glisser le fond). Pas de zoom au
  // double-clic : le clic sert à recentrer.
  const zoom = d3
    .zoom()
    .scaleExtent([0.05, 6])
    .on("zoom", (event) => scene.attr("transform", event.transform));
  svg.call(zoom).on("dblclick.zoom", null);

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
    // À droite et au-dessous du point, ou de l'autre côté s'il n'y a pas la place.
    let left = x + margin;
    let top = y + margin;
    if (left + tooltip.offsetWidth > box.width) left = Math.max(0, x - margin - tooltip.offsetWidth);
    if (top + tooltip.offsetHeight > box.height) top = Math.max(0, y - margin - tooltip.offsetHeight);
    tooltip.style.left = `${left / rem}rem`;
    tooltip.style.top = `${top / rem}rem`;
  }

  function hideTooltip() {
    tooltip.classList.add("hidden");
  }

  function linesOf(node) {
    return node.type === "person" ? personLines(node.person) : unionLines(node.union);
  }

  // Info-bulle au survol de la souris : près du pointeur.
  function onPointerEnter(event, node) {
    const box = container.getBoundingClientRect();
    showTooltip(linesOf(node), event.clientX - box.left, event.clientY - box.top);
  }

  // Info-bulle au focus du clavier : près du nœud.
  function onFocus(event, node) {
    const box = container.getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    showTooltip(linesOf(node), own.right - box.left, own.bottom - box.top);
  }

  // Glisser un nœud : il suit le pointeur, puis est relâché (sauf la personne centrale,
  // qui reste où on la pose). Avec moins d'animations, seul ce nœud bouge.
  function dragBehavior() {
    return d3
      .drag()
      .on("start", (event, node) => {
        hideTooltip();
        if (!event.active && !prefersReducedMotion()) simulation.alphaTarget(0.3).restart();
        node.fx = node.x;
        node.fy = node.y;
      })
      .on("drag", (event, node) => {
        node.fx = event.x;
        node.fy = event.y;
        if (prefersReducedMotion()) {
          node.x = event.x;
          node.y = event.y;
          draw();
        }
      })
      .on("end", (event, node) => {
        if (!event.active) simulation.alphaTarget(0);
        if (!node.root) {
          node.fx = null;
          node.fy = null;
        }
      });
  }

  let linkSelection = linkLayer.selectAll("line");
  let nodeSelection = nodeLayer.selectAll("g");

  // Place les éléments selon les positions calculées par la simulation.
  function draw() {
    linkSelection
      .attr("x1", (link) => link.source.x)
      .attr("y1", (link) => link.source.y)
      .attr("x2", (link) => link.target.x)
      .attr("y2", (link) => link.target.y);
    nodeSelection.attr("transform", (node) => `translate(${node.x},${node.y})`);
  }

  function drawLinks(links) {
    linkSelection = linkLayer
      .selectAll("line")
      .data(links)
      .join("line")
      .attr("class", (link) =>
        link.type === "partner" ? "stroke-outline-variant" : "stroke-outline",
      )
      .attr("stroke-width", (link) => (link.type === "partner" ? 2 : 1.5))
      // Filiation adoptive, d'accueil, inconnue… : pointillés.
      .attr("stroke-dasharray", (link) => (link.type === "child" && !link.biological ? "4 3" : null));
  }

  function drawNodes(withLabels) {
    nodeSelection = nodeLayer
      .selectAll("g")
      .data(nodes, (node) => node.id)
      .join("g")
      .call(dragBehavior())
      .on("pointerenter", onPointerEnter)
      .on("pointerleave", hideTooltip);
    nodeSelection.selectAll("*").remove();

    const unions = nodeSelection.filter((node) => node.type === "union");
    unions.attr("class", null).attr("tabindex", null).attr("role", null).attr("aria-label", null);
    unions.append("circle").attr("r", UNION_RADIUS).attr("class", "fill-outline");

    const persons = nodeSelection.filter((node) => node.type === "person");
    persons
      .attr("class", "group cursor-pointer outline-none")
      .attr("tabindex", 0)
      .attr("role", "button")
      .attr("aria-describedby", tooltip.id || null)
      .attr("aria-label", (node) => {
        const name = node.person.display_name;
        return node.root ? `${name} (personne centrale)` : `Centrer le graphe sur ${name}`;
      })
      .on("click", (event, node) => onActivate(node.person))
      .on("keydown", (event, node) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onActivate(node.person);
        }
      })
      .on("focus", onFocus)
      .on("blur", hideTooltip);

    // Personne centrale : un halo.
    persons
      .filter((node) => node.root)
      .append("circle")
      .attr("r", 22)
      .attr("class", "fill-primary/15 stroke-primary")
      .attr("stroke-width", 1);

    // D'autres proches hors du réseau : un anneau en pointillés.
    persons
      .filter((node) => node.expandable)
      .append("circle")
      .attr("r", (node) => (node.root ? 17 : 12))
      .attr("class", "fill-none stroke-outline")
      .attr("stroke-width", 1.5)
      .attr("stroke-dasharray", "3 2");

    persons
      .append("path")
      .attr("d", (node) => {
        const style = SEX_STYLES[node.person.sex] ?? OTHER_SEX_STYLE;
        return d3.symbol(style.symbol, node.root ? ROOT_AREA : PERSON_AREA)();
      })
      .attr("class", (node) => (SEX_STYLES[node.person.sex] ?? OTHER_SEX_STYLE).className)
      .attr("stroke-width", (node) => (node.root ? 3 : 1.5));

    // Anneau de focus du clavier, visible seulement au focus (classes group-*).
    persons
      .append("circle")
      .attr("r", (node) => (node.root ? 26 : 15))
      .attr("class", "hidden fill-none stroke-primary group-focus-visible:inline")
      .attr("stroke-width", 2.5);

    persons
      .filter((node) => withLabels || node.root)
      .append("text")
      .text((node) => node.person.display_name)
      .attr("y", (node) => (node.root ? 34 : 22))
      .attr("text-anchor", "middle")
      .attr("paint-order", "stroke")
      .attr("stroke-width", 3)
      .attr("class", (node) =>
        `pointer-events-none fill-on-surface stroke-surface-container-low text-[0.625rem] ${
          node.root ? "font-bold" : ""
        }`,
      );
  }

  /** Ajuste le zoom pour que tout le graphe soit visible. */
  function fit() {
    if (!nodes.length) return;
    const { width, height } = container.getBoundingClientRect();
    const xs = nodes.map((node) => node.x);
    const ys = nodes.map((node) => node.y);
    const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    // Marge pour les symboles et les noms.
    const margin = 40;
    const scale = Math.min(
      1.5,
      width / (maxX - minX + 2 * margin),
      height / (maxY - minY + 2 * margin),
    );
    const transform = d3.zoomIdentity
      .scale(scale)
      .translate(-(minX + maxX) / 2, -(minY + maxY) / 2);
    const target = prefersReducedMotion() ? svg : svg.transition().duration(500);
    target.call(zoom.transform, transform);
  }

  /** Dessine un graphe ({ nodes, links } de buildGraph), puis ajuste le zoom. */
  function render(graph) {
    hideTooltip();
    simulation?.stop();
    nodes = graph.nodes;
    const reduced = prefersReducedMotion();

    simulation = d3
      .forceSimulation(nodes)
      .force(
        "link",
        d3
          .forceLink(graph.links)
          .id((node) => node.id)
          .distance((link) => (link.type === "partner" ? 30 : 60))
          .strength(0.8),
      )
      .force(
        "charge",
        d3
          .forceManyBody()
          .strength((node) => (node.type === "union" ? -40 : -300))
          .distanceMax(500),
      )
      .force("collide", d3.forceCollide((node) => (node.type === "union" ? 6 : 30)))
      // Une légère attraction vers le centre garde ensemble les groupes sans lien entre
      // eux (réseau entier, personne isolée).
      .force("x", d3.forceX(0).strength(0.04))
      .force("y", d3.forceY(0).strength(0.04))
      .stop();

    // Positions calculées d'avance, sans dessin : on peut ajuster le zoom tout de suite,
    // la suite de l'animation ne fait plus qu'affiner. Avec moins d'animations, la
    // simulation va jusqu'au bout et le graphe reste immobile. Un grand réseau est moins
    // calculé d'avance, pour ne pas bloquer la page.
    const ticks = reduced || nodes.length <= 500 ? 300 : nodes.length <= 2000 ? 120 : 40;
    simulation.tick(ticks);

    drawLinks(graph.links);
    drawNodes(nodes.filter((node) => node.type === "person").length <= LABEL_LIMIT);
    draw();
    svg.attr(
      "aria-label",
      `Graphe en réseau : ${nodes.filter((node) => node.type === "person").length} personne(s)`,
    );
    fit();

    simulation.on("tick", draw);
    if (!reduced) simulation.restart();
  }

  /** Positions actuelles des nœuds, par identifiant (pour le graphe suivant). */
  function positions() {
    return new Map(nodes.map((node) => [node.id, { x: node.x, y: node.y }]));
  }

  return { render, fit, positions };
}
