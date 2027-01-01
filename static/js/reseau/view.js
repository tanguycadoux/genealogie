// Dessin du graphe en réseau avec D3 : graphe de forces, où l'année en cours
// est au centre et chaque personne attirée vers le cercle de son année de naissance ;
// zoom, déplacement, info-bulle, sélection et mise en évidence du réseau proche.
//
// Les couleurs viennent du thème (bloc @theme de static/src/app.css) par les classes
// Tailwind qui en découlent (fill-male-container, stroke-outline…) : aucune couleur en
// dur ici. Tailwind lit ce fichier (@source dans app.css) : les classes doivent y être
// écrites en entier.

import { createCanvas, prefersReducedMotion } from "../shared/canvas.js";
import { DIMMED, ON_PATH, sexColor, sexStyle } from "../shared/marks.js";
import { personLines, unionLines } from "../shared/people.js";
import { radiusOf } from "./years.js";

// D3, chargé par canvas.js.
const d3 = globalThis.d3;

// Au-delà de ce nombre de personnes, les noms ne sont plus écrits sous les nœuds (ils
// restent dans l'info-bulle) : le dessin resterait illisible et lent.
const LABEL_LIMIT = 250;
// Surface (en unités du dessin) des symboles de personnes : normale et centrale.
const PERSON_AREA = 180;
const ROOT_AREA = 420;
const UNION_RADIUS = 3;
// Attraction vers le cercle de son année : assez forte pour que la distance au centre se
// lise à quelques années près ; les autres forces jouent surtout le long du cercle.
const YEAR_STRENGTH = 0.9;
// Années entre deux cercles de repère, et taille de leurs années à l'écran.
const RING_STEP = 50;
const RING_LABEL_SIZE = 11;

/**
 * Crée la vue dans `container` (élément positionné, qui contient déjà l'info-bulle
 * `tooltip`). Rappels :
 * - `onSelect(person, { add })` : clic sur une personne, ou Entrée, Espace au clavier ;
 *   `add` : avec Ctrl (ou Cmd), pour la choisir dans un lien de parenté ;
 * - `onCenter(person)` : double-clic sur une personne ;
 * - `onBackground()` : clic sur le fond du dessin ;
 * - `onSettle(nodes)` : la simulation est au repos (positions à enregistrer).
 * `panelId` : identifiant du panneau que la sélection ouvre (aria-controls) ; `panel` : ce
 * panneau, posé sur le graphe, à côté duquel le dessin est cadré, comme à côté de la boîte
 * des commandes `controls`.
 * Renvoie { render, positions, select, highlight, showPath, focusNode, keepVisible,
 * isDragging }.
 */
export function createView(
  container,
  { tooltip, panelId, panel, controls, minimap, onSelect, onCenter, onBackground, onSettle = () => {} },
) {
  const canvas = createCanvas(container, {
    tooltip,
    label: "Graphe en réseau",
    minZoom: 0.05,
    maxZoom: 6,
    controls,
    panel,
    onBackground,
    onHome: () => fit(false),
    minimap,
    onFit: () => {
      canvas.touched = true;
      fit();
    },
    onZoom: (scale) => sizeRingLabels(scale),
  });
  const { svg, scene, hideTooltip } = canvas;
  const ringLayer = scene.append("g").attr("aria-hidden", "true").attr("class", "pointer-events-none");
  const linkLayer = scene.append("g");
  const nodeLayer = scene.append("g");

  let simulation = null;
  let nodes = [];
  let selected = null;
  let highlighted = null;
  // Nombre de glisser en cours (plusieurs doigts) : on n'enregistre rien pendant.
  let dragging = 0;

  function linesOf(node) {
    return node.type === "person" ? personLines(node.person) : unionLines(node.union);
  }

  // Glisser un nœud : il suit le pointeur et la simulation se réchauffe (ses voisins
  // suivent) ; relâché, il est rendu aux forces, comme les autres. Un simple clic ne fait
  // rien bouger. Avec moins d'animations, seul ce nœud bouge pendant le glisser, et le
  // graphe se réorganise d'un coup quand on le relâche.
  function dragBehavior() {
    return d3
      .drag()
      .on("start", (event, node) => {
        hideTooltip();
        canvas.touched = true;
        dragging += 1;
        node.moved = false;
        node.fx = node.x;
        node.fy = node.y;
      })
      .on("drag", (event, node) => {
        // Premier mouvement : la simulation se réchauffe (pas dès l'appui : un simple
        // clic ne fait rien bouger).
        if (!node.moved) {
          node.moved = true;
          if (!prefersReducedMotion()) simulation.alphaTarget(0.3).restart();
        }
        node.fx = event.x;
        node.fy = event.y;
        if (prefersReducedMotion()) {
          node.x = event.x;
          node.y = event.y;
          draw();
        }
      })
      .on("end", (event, node) => {
        dragging = Math.max(0, dragging - 1);
        if (!event.active) simulation.alphaTarget(0);
        node.fx = null;
        node.fy = null;
        if (node.moved && prefersReducedMotion()) {
          simulation.alpha(0.3).tick(100);
          draw();
          onSettle(nodes);
        }
        node.moved = false;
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
    canvas.refreshOverview();
  }

  /** Les personnes, pour la vue d'ensemble. */
  const overviewMarks = () =>
    nodes
      .filter((node) => node.type === "person")
      .map((node) => ({
        x: node.x - 8,
        y: node.y - 8,
        width: 16,
        height: 16,
        color: node.root ? "--color-primary" : sexColor(node.person),
      }));

  /** Dessine les cercles de repère, jusqu'au-delà de la personne la plus ancienne. */
  function drawRings() {
    const currentYear = new Date().getFullYear();
    const farthest = Math.max(...nodes.map((node) => node.radius));
    const rings = [{ year: currentYear, radius: 0 }];
    for (let year = Math.floor((currentYear - 1) / RING_STEP) * RING_STEP; ; year -= RING_STEP) {
      const radius = radiusOf(year, currentYear);
      rings.push({ year, radius });
      if (radius >= farthest) break;
    }
    ringLayer
      .selectAll("circle")
      .data(rings)
      .join("circle")
      .attr("r", (ring) => ring.radius || 2)
      .attr("class", "fill-none stroke-outline-variant")
      .attr("vector-effect", "non-scaling-stroke");
    // L'année est écrite aux quatre points cardinaux de son cercle.
    ringLayer
      .selectAll("text")
      .data(
        rings.flatMap(({ year, radius }) =>
          radius
            ? [[0, -radius], [radius, 0], [0, radius], [-radius, 0]].map(([x, y]) => ({ year, x, y }))
            : [{ year, x: 0, y: 0 }],
        ),
      )
      .join("text")
      .text((label) => label.year)
      .attr("x", (label) => label.x)
      .attr("y", (label) => label.y)
      .attr("dy", "-0.3em")
      .attr("text-anchor", "middle")
      .attr("paint-order", "stroke")
      .attr("class", "fill-on-surface-variant stroke-surface-container-low");
    sizeRingLabels();
  }

  /** Garde aux années des cercles la même taille à l'écran, quel que soit le zoom. */
  function sizeRingLabels(scale = d3.zoomTransform(svg.node()).k) {
    ringLayer
      .selectAll("text")
      .attr("font-size", RING_LABEL_SIZE / scale)
      .attr("stroke-width", 3 / scale);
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
      .on("pointerenter", (event, node) => canvas.onPointerEnter(event, linesOf(node)))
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
        canvas.touched = true;
        onSelect(node.person, { add: event.ctrlKey || event.metaKey });
      })
      .on("dblclick", (event, node) => {
        event.stopPropagation();
        if (!event.ctrlKey && !event.metaKey) onCenter(node.person);
      })
      .on("keydown", (event, node) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelect(node.person, { add: event.ctrlKey || event.metaKey });
        }
      })
      .on("focus", (event, node) => canvas.onFocus(event, linesOf(node)))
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
        const { symbol } = sexStyle(node.person);
        return d3.symbol(symbol, node.root ? ROOT_AREA : PERSON_AREA)();
      })
      .attr("class", (node) => sexStyle(node.person).card)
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

  /** Déplace le dessin juste assez pour que le panneau ne cache pas la personne. */
  function keepVisible(personId) {
    const node = nodes.find((item) => item.id === `p${personId}`);
    if (node) canvas.keepVisible(node.x, node.y);
  }

  /** Ajuste le zoom pour que tout le graphe soit visible ; `animate` : en douceur, sauf
   * avec moins d'animations. */
  function fit(animate = true, shown = nodes) {
    if (!shown.length) return;
    const xs = shown.map((node) => node.x);
    const ys = shown.map((node) => node.y);
    const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    // Marge pour les symboles et les noms.
    const margin = 50;
    const view = canvas.transformFor(minX, minY, maxX - minX, maxY - minY, 1.5, margin);
    canvas.apply(view.transform, animate);
  }

  /**
   * Dessine un graphe ({ nodes, links } de buildGraph), puis ajuste le zoom. `keep` : les
   * personnes déjà placées ne bougent pas, seules les autres cherchent leur place.
   */
  function render(graph, { keep = false } = {}) {
    hideTooltip();
    simulation?.stop();
    nodes = graph.nodes;
    canvas.touched = false;
    selected = null;
    highlighted = null;
    const reduced = prefersReducedMotion();

    const persons = nodes.filter((node) => node.type === "person");
    // Sans les noms, les personnes peuvent être plus serrées : un grand réseau tient mieux
    // sur ses cercles.
    const withLabels = persons.length <= LABEL_LIMIT;
    // Toutes les personnes ont déjà une place (disposition enregistrée, ou recentrage
    // sans nouveau venu) : le graphe s'affiche tel quel, sans que les forces le
    // défassent ; seules les unions se placent entre leurs membres.
    const settled = persons.length > 0 && persons.every((node) => node.known);
    // Part des personnes sans place : la simulation part d'autant plus fort.
    const fresh = persons.length ? persons.filter((node) => !node.known).length / persons.length : 1;

    simulation = d3
      .forceSimulation(nodes)
      .force(
        "link",
        d3
          .forceLink(graph.links)
          .id((node) => node.id)
          // Entre deux cercles, l'arête a au moins la longueur qui les sépare : les liens
          // ne tirent pas les personnes hors de leur année.
          .distance((link) =>
            Math.max(
              link.type === "partner" ? 30 : 60,
              Math.abs(link.source.radius - link.target.radius),
            ),
          )
          .strength(0.8),
      )
      .force(
        "charge",
        d3
          .forceManyBody()
          .strength((node) => (node.type === "union" ? -40 : -150) * (withLabels ? 1 : 0.3))
          .distanceMax(500),
      )
      .force("collide", d3.forceCollide((node) => (node.type === "union" ? 6 : withLabels ? 30 : 14)))
      .force(
        "year",
        d3
          .forceRadial((node) => node.radius)
          .strength(YEAR_STRENGTH),
      )
      .alpha(Math.max(0.1, fresh))
      .stop();

    // Le graphe est alors placé d'avance, sans animation.
    const still = settled || keep;

    if (still) {
      // Les personnes déjà placées sont tenues le temps de placer le reste, puis rendues
      // libres.
      const held = persons.filter((node) => node.known);
      for (const node of held) {
        node.fx = node.x;
        node.fy = node.y;
      }
      simulation.alpha(1).tick(settled ? 60 : 200).alpha(0);
      for (const node of held) {
        node.fx = null;
        node.fy = null;
      }
    } else {
      // Positions calculées d'avance, sans dessin : on peut ajuster le zoom tout de
      // suite, la suite de l'animation ne fait plus qu'affiner. Avec moins d'animations,
      // la simulation va jusqu'au bout et le graphe reste immobile. Un grand réseau est
      // moins calculé d'avance, pour ne pas bloquer la page.
      const ticks = reduced || nodes.length <= 500 ? 300 : nodes.length <= 2000 ? 120 : 40;
      simulation.tick(ticks);
    }

    drawRings();
    drawLinks(graph.links);
    drawNodes(withLabels);
    draw();
    svg.attr(
      "aria-label",
      `Graphe en réseau : ${nodes.filter((node) => node.type === "person").length} personne(s)`,
    );
    canvas.setOverview(overviewMarks);
    fit();

    simulation.on("tick", draw);
    // Au repos : les positions peuvent être enregistrées (rien n'a bougé si le graphe
    // s'affiche tel qu'enregistré).
    simulation.on("end", () => onSettle(nodes));
    if (still) {
      if (!settled) queueMicrotask(() => onSettle(nodes));
      return;
    }
    if (!reduced) simulation.restart();
    else queueMicrotask(() => onSettle(nodes));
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

  /**
   * Met un chemin de parenté en évidence (`ids` : identifiants de ses nœuds) : ses arêtes
   * en couleur, le reste atténué, et le zoom sur lui. `around` : nœuds qui
   * l'accompagnent (les parents d'une union traversée), non atténués, sans arête en
   * couleur. null : plus de chemin.
   */
  function showPath(ids, around = new Set()) {
    const onPath = (link) => ids !== null && ids.has(link.source.id) && ids.has(link.target.id);
    const shown = ids === null ? null : new Set([...ids, ...around]);
    highlight(shown);
    linkSelection.classed(ON_PATH, onPath).attr("stroke-width", (link) => {
      if (onPath(link)) return 3.5;
      return link.type === "partner" ? 2 : 1.5;
    });
    if (ids === null) return;
    canvas.touched = true;
    // Après le remplissage du panneau, à côté duquel cadrer.
    requestAnimationFrame(() => fit(true, nodes.filter((node) => shown.has(node.id))));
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

  return {
    render,
    positions,
    select,
    highlight,
    showPath,
    focusNode,
    keepVisible,
    isDragging: () => dragging > 0,
  };
}
