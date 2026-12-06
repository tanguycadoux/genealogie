// Dessin du graphe en réseau avec D3 : nœuds à leur place calculée (layout.js), forces
// douces qui les y ramènent, zoom, déplacement, info-bulle, sélection et mise en évidence.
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
// Classe des éléments atténués, hors du réseau proche de la personne sélectionnée.
const DIMMED = "opacity-15";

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
 * `tooltip`). Rappels :
 * - `onSelect(person)` : clic sur une personne, ou Entrée, Espace au clavier ;
 * - `onCenter(person)` : double-clic sur une personne ;
 * - `onBackground()` : clic sur le fond du dessin.
 * `panelId` : identifiant du panneau que la sélection ouvre (aria-controls).
 * Renvoie { render, fit, positions, select, highlight, focusNode }.
 */
export function createView(container, { tooltip, panelId, onSelect, onCenter, onBackground }) {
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
  let selected = null;
  let highlighted = null;

  // Pas de viewBox : une unité du dessin vaut un pixel, l'origine est le coin haut gauche
  // de la zone, et le zoom (transform de la scène) fait tout le reste. Quand la zone
  // change de taille, le dessin est réajusté tant qu'on n'y a pas touché (mise en page
  // qui se termine, fenêtre) ; ensuite, rien ne bouge sous le pointeur (ouverture du
  // panneau entre les deux clics d'un double-clic, par exemple).
  let touched = false;
  new ResizeObserver(() => {
    if (!touched) fit(["tx", "ty"], false);
  }).observe(container);

  // Zoom (molette, pincement) et déplacement (glisser le fond). Pas de zoom au
  // double-clic : il sert à recentrer. D3 n'envoie pas de clic après un déplacement.
  const zoom = d3
    .zoom()
    .scaleExtent([0.05, 6])
    .on("zoom", (event) => {
      scene.attr("transform", event.transform);
      // Zoom ou déplacement par la personne (pas par fit) : on ne réajuste plus.
      if (event.sourceEvent) touched = true;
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
    if (event.pointerType === "touch") return;
    const box = container.getBoundingClientRect();
    showTooltip(linesOf(node), event.clientX - box.left, event.clientY - box.top);
  }

  // Info-bulle au focus du clavier : près du nœud.
  function onFocus(event, node) {
    const box = container.getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    showTooltip(linesOf(node), own.right - box.left, own.bottom - box.top);
  }

  // Glisser un nœud : il suit le pointeur, puis reste où on le pose (sa cible devient
  // ce point). Avec moins d'animations, seul ce nœud bouge.
  function dragBehavior() {
    return d3
      .drag()
      .on("start", (event, node) => {
        hideTooltip();
        touched = true;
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
        node.tx = node.fx;
        node.ty = node.fy;
        node.fx = null;
        node.fy = null;
      });
  }

  let linkSelection = linkLayer.selectAll("line");
  let nodeSelection = nodeLayer.selectAll("g");

  // Place les éléments selon les positions des nœuds.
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
        link.type === "partner"
          ? "stroke-outline-variant transition-opacity motion-reduce:transition-none"
          : "stroke-outline transition-opacity motion-reduce:transition-none",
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
    unions
      .attr("class", "transition-opacity motion-reduce:transition-none")
      .attr("tabindex", null)
      .attr("role", null)
      .attr("aria-label", null);
    unions.append("circle").attr("r", UNION_RADIUS).attr("class", "fill-outline");

    const persons = nodeSelection.filter((node) => node.type === "person");
    persons
      .attr("class", "group cursor-pointer outline-none transition-opacity motion-reduce:transition-none")
      .attr("tabindex", 0)
      .attr("role", "button")
      .attr("aria-controls", panelId || null)
      .attr("aria-describedby", tooltip.id || null)
      .attr("aria-label", (node) => {
        const name = node.person.display_name;
        return node.root
          ? `${name}, personne centrale : afficher son résumé`
          : `${name} : afficher son résumé`;
      })
      .on("click", (event, node) => {
        // Le clic ne doit pas atteindre le fond, qui fermerait le panneau.
        event.stopPropagation();
        touched = true;
        onSelect(node.person);
      })
      .on("dblclick", (event, node) => {
        event.stopPropagation();
        onCenter(node.person);
      })
      .on("keydown", (event, node) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelect(node.person);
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

    // Personne sélectionnée : un anneau plein (affiché par select()).
    persons
      .append("circle")
      .attr("data-selection", "")
      .attr("r", (node) => (node.root ? 26 : 16))
      .attr("class", "hidden fill-none stroke-primary")
      .attr("stroke-width", 3);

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
      .attr("r", (node) => (node.root ? 30 : 20))
      .attr("class", "hidden fill-none stroke-primary group-focus-visible:inline")
      .attr("stroke-width", 1.5)
      .attr("stroke-dasharray", "4 2");

    persons
      .filter((node) => withLabels || node.root)
      .append("text")
      .text((node) => node.person.display_name)
      .attr("y", (node) => (node.root ? 34 : 24))
      .attr("text-anchor", "middle")
      .attr("paint-order", "stroke")
      .attr("stroke-width", 3)
      .attr("class", (node) =>
        `pointer-events-none fill-on-surface stroke-surface-container-low text-[0.625rem] ${
          node.root ? "font-bold" : ""
        }`,
      );
  }

  /**
   * Ajuste le zoom pour que tout le graphe soit visible, d'après les positions actuelles
   * (x, y) ou les cibles (tx, ty) ; `animate` : en douceur, sauf avec moins d'animations.
   */
  function fit(keys = ["x", "y"], animate = true) {
    if (!nodes.length) return;
    const [kx, ky] = keys;
    const { width, height } = container.getBoundingClientRect();
    const xs = nodes.map((node) => node[kx]);
    const ys = nodes.map((node) => node[ky]);
    const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    // Marge pour les symboles et les noms.
    const margin = 50;
    const scale = Math.min(
      1.5,
      width / (maxX - minX + 2 * margin),
      height / (maxY - minY + 2 * margin),
    );
    const transform = d3.zoomIdentity
      .translate(width / 2, height / 2)
      .scale(scale)
      .translate(-(minX + maxX) / 2, -(minY + maxY) / 2);
    const target = !animate || prefersReducedMotion() ? svg : svg.transition().duration(500);
    target.call(zoom.transform, transform);
  }

  /**
   * Dessine un graphe ({ nodes, links } de buildGraph, positions cibles tx, ty calculées
   * par layout), puis ajuste le zoom sur ces cibles.
   */
  function render(graph) {
    hideTooltip();
    simulation?.stop();
    nodes = graph.nodes;
    touched = false;
    selected = null;
    highlighted = null;
    const reduced = prefersReducedMotion();

    // Un nœud nouveau part directement de sa place ; un nœud déjà affiché part de son
    // ancienne place et y glisse (sauf avec moins d'animations).
    for (const node of nodes) {
      if (reduced || node.x === undefined) {
        node.x = node.tx;
        node.y = node.ty;
      }
    }

    // Forces douces, toutes au repos quand chaque nœud est à sa cible : la disposition
    // (et son absence de croisements) n'est pas défaite, mais le graphe reste souple.
    simulation = d3
      .forceSimulation(nodes)
      .force("x", d3.forceX((node) => node.tx).strength(0.3))
      .force("y", d3.forceY((node) => node.ty).strength(0.5))
      .force(
        "link",
        d3
          .forceLink(graph.links)
          .id((node) => node.id)
          .distance((link) => Math.hypot(link.source.tx - link.target.tx, link.source.ty - link.target.ty))
          .strength(0.05),
      )
      .force("collide", d3.forceCollide((node) => (node.type === "union" ? 4 : 16)))
      .stop();

    drawLinks(graph.links);
    drawNodes(nodes.filter((node) => node.type === "person").length <= LABEL_LIMIT);
    // Les liens désignent maintenant leurs nœuds (forceLink a remplacé les identifiants).
    draw();
    svg.attr(
      "aria-label",
      `Graphe en réseau : ${nodes.filter((node) => node.type === "person").length} personne(s)`,
    );
    fit(["tx", "ty"]);

    simulation.on("tick", draw);
    if (!reduced) simulation.alpha(0.6).restart();
  }

  /** Marque la personne sélectionnée (identifiant de personne, ou null). */
  function select(personId) {
    selected = personId === null ? null : `p${personId}`;
    nodeSelection
      .selectAll("[data-selection]")
      .classed("hidden", function () {
        return d3.select(this.parentNode).datum().id !== selected;
      });
    nodeSelection
      .filter((node) => node.type === "person")
      .attr("aria-pressed", (node) => String(node.id === selected));
  }

  /** Atténue tout ce qui n'est pas dans `ids` (ensemble d'identifiants de nœuds) ; null : rien. */
  function highlight(ids) {
    highlighted = ids;
    nodeSelection.classed(DIMMED, (node) => highlighted !== null && !highlighted.has(node.id));
    linkSelection.classed(
      DIMMED,
      (link) =>
        highlighted !== null && !(highlighted.has(link.source.id) && highlighted.has(link.target.id)),
    );
  }

  /** Donne le focus au nœud d'une personne (au retour du panneau). */
  function focusNode(personId) {
    nodeSelection
      .filter((node) => node.id === `p${personId}`)
      .node()
      ?.focus();
  }

  /** Positions actuelles des nœuds, par identifiant (pour le graphe suivant). */
  function positions() {
    return new Map(nodes.map((node) => [node.id, { x: node.x, y: node.y }]));
  }

  return { render, fit: () => fit(), positions, select, highlight, focusNode };
}
