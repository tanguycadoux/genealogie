// Dessin de l'éventail des ancêtres (#69) avec D3 : un secteur par place, aux positions
// de fan-layout.js, avec les mêmes interactions que l'arbre classique (view.js).
//
// Tailwind lit ce fichier : les classes doivent y être écrites en entier.

import { createCanvas, fitText } from "../shared/canvas.js";
import { DIMMED, filiationDash, sexColor, sexStyle } from "../shared/marks.js";
import { lifeYears, personLines } from "../shared/people.js";

// D3, chargé par canvas.js.
const d3 = globalThis.d3;

/** Longueur d'arc à partir de laquelle le texte suit le cercle. */
const ALONG_ARC = 84;
/** Épaisseur au moins pour que le texte suive le cercle. */
const ALONG_BAND = 60;
/** Taille à l'écran des années des cercles de repère. */
const RING_LABEL_SIZE = 11;
const FONT = 10;
const LINE = 1.2 * FONT;
const UNKNOWN_LABELS = { father: "Père", mother: "Mère" };

/** Angles (0 en haut, sens horaire) et rayons d'une place : l'angle part du bas. */
function sector({ generation, slot, inner, outer }) {
  const width = (2 * Math.PI) / 2 ** generation;
  const startAngle = Math.PI + slot * width;
  return {
    startAngle,
    endAngle: startAngle + width,
    innerRadius: inner,
    outerRadius: outer,
  };
}

const arc = d3.arc();
/** Le point du dessin à l'angle et au rayon donnés. */
const point = (angle, radius) => [radius * Math.sin(angle), -radius * Math.cos(angle)];

function outline(card) {
  if (card.generation === 0) {
    return arc({ innerRadius: 0, outerRadius: card.outer - 4, startAngle: 0, endAngle: 2 * Math.PI });
  }
  return arc(sector(card));
}

/** Où et comment écrire dans un secteur : le long de l'arc, ou en rayon s'il est étroit. */
function textPlace(card) {
  if (card.generation === 0) {
    return { x: 0, y: 0, angle: 0, width: 2 * card.outer - 20, height: card.outer };
  }
  const { startAngle, endAngle, innerRadius: inner, outerRadius: outer } = sector(card);
  const middle = (startAngle + endAngle) / 2;
  const radius = (inner + outer) / 2;
  const length = (endAngle - startAngle) * radius;
  const degrees = ((middle * 180) / Math.PI) % 360;
  const [x, y] = point(middle, radius);
  if (length >= ALONG_ARC && outer - inner >= ALONG_BAND) {
    // La corde au bord intérieur : le texte ne doit pas en déborder.
    const chord = 2 * inner * Math.sin(Math.min(Math.PI, endAngle - startAngle) / 2);
    const flip = degrees > 90 && degrees < 270;
    return {
      x,
      y,
      angle: flip ? degrees + 180 : degrees,
      width: Math.max(chord, length * 0.7),
      height: outer - inner,
    };
  }
  return {
    x,
    y,
    angle: degrees > 180 ? degrees + 90 : degrees - 90,
    width: outer - inner - 8,
    height: (length * inner) / radius,
  };
}

/** Étendue des secteurs de ces places, d'après des points de leurs bords. */
function extent(places) {
  const xs = [];
  const ys = [];
  const add = ([x, y]) => {
    xs.push(x);
    ys.push(y);
  };
  for (const place of places) {
    if (place.generation === 0) {
      add([-place.outer, -place.outer]);
      add([place.outer, place.outer]);
      continue;
    }
    const { startAngle, endAngle, innerRadius: inner, outerRadius: outer } = sector(place);
    for (let i = 0; i <= 8; i++) {
      const angle = startAngle + (i / 8) * (endAngle - startAngle);
      add(point(angle, inner));
      add(point(angle, outer));
    }
  }
  const x = xs.reduce((a, b) => Math.min(a, b));
  const y = ys.reduce((a, b) => Math.min(a, b));
  return {
    x,
    y,
    width: xs.reduce((a, b) => Math.max(a, b)) - x,
    height: ys.reduce((a, b) => Math.max(a, b)) - y,
  };
}

/**
 * Crée la vue : mêmes rappels et même interface que createView (view.js).
 */
export function createFanView(
  container,
  { tooltip, panelId, panel, controls, minimap, onSelect, onCenter, onBackground },
) {
  const canvas = createCanvas(container, {
    tooltip,
    controls,
    panel,
    label: "Éventail des ancêtres",
    // Les anneaux lointains se lisent en zoomant.
    maxZoom: 40,
    onBackground,
    onHome: () => home(false),
    minimap,
    onFit: () => fitAll(),
    onZoom: (scale) => sizeRingLabels(scale),
  });
  const { svg, scene, hideTooltip, onPointerEnter, transformFor, apply } = canvas;
  const unknownLayer = scene.append("g");
  const cardLayer = scene.append("g");
  // Les cercles des années, par-dessus les secteurs qu'ils traversent.
  const ringLayer = scene.append("g").attr("aria-hidden", "true").attr("class", "pointer-events-none");
  let zoomScale = 1;

  let layout = null;
  // La place cliquée en dernier : d'une personne à plusieurs places, celle à garder visible.
  let clickedCard = null;
  let cardSelection = cardLayer.selectAll("g");

  function cardLines(card) {
    const lines = personLines(card.person);
    if (card.estimated) lines.push(`Placée vers ${card.year} (naissance estimée)`);
    if (card.places > 1) {
      const which = card.repeat ? "celle-ci est un renvoi" : "celle-ci est la principale";
      lines.push(`Implexe : présente à ${card.places} places de l'éventail (${which})`);
    } else if (card.implex) {
      lines.push("Implexe : atteinte par plusieurs chemins");
    }
    if (card.others.length) {
      lines.push(`Autres parents : ${card.others.map((o) => o.person.display_name).join(", ")}`);
    }
    return lines;
  }

  const unknownLine = ({ parent, child }) =>
    `${UNKNOWN_LABELS[parent]} de ${child.display_name} : ${parent === "mother" ? "inconnue" : "inconnu"}`;

  function drawUnknown() {
    unknownLayer
      .selectAll("path")
      .data(layout.unknown, (place) => place.key)
      .join("path")
      .attr("d", (place) => arc(sector(place)))
      .attr("class", "fill-surface-container-low stroke-outline")
      .attr("stroke-dasharray", "4 3")
      .on("click", (event) => event.stopPropagation())
      .on("pointerenter", (event, place) => onPointerEnter(event, [unknownLine(place)]))
      .on("pointerleave", hideTooltip);
  }

  /** Cercles de repère et leurs années, aux quatre points cardinaux (rayon en années). */
  function drawRings() {
    ringLayer
      .selectAll("circle")
      .data(layout.rings)
      .join("circle")
      .attr("r", (ring) => ring.radius)
      .attr("class", "fill-none stroke-on-surface/35")
      .attr("stroke-dasharray", "2 4")
      .attr("vector-effect", "non-scaling-stroke");
    ringLayer
      .selectAll("text")
      .data(
        layout.rings.flatMap(({ year, radius }) =>
          [[0, -radius], [radius, 0], [0, radius], [-radius, 0]].map(([x, y]) => ({ year, x, y })),
        ),
      )
      .join("text")
      .attr("x", (label) => label.x)
      .attr("y", (label) => label.y)
      .attr("text-anchor", "middle")
      .attr("dominant-baseline", "middle")
      .attr("class", "fill-on-surface-variant stroke-surface font-medium")
      .attr("paint-order", "stroke")
      .text((label) => label.year);
    sizeRingLabels(zoomScale);
  }

  /** Garde aux années des cercles la même taille à l'écran, quel que soit le zoom. */
  function sizeRingLabels(scale) {
    zoomScale = scale;
    ringLayer
      .selectAll("text")
      .attr("font-size", RING_LABEL_SIZE / scale)
      .attr("stroke-width", 3 / scale);
  }

  /** Prénoms, NOM et années de vie, à la taille que le secteur permet. */
  function drawText(card) {
    const place = textPlace(card);
    const { person } = card;
    const given = person.given_names || (person.surname ? "" : person.display_name);
    const rows = [
      { value: given, className: "fill-on-surface" },
      { value: person.surname.toLocaleUpperCase("fr"), className: "fill-on-surface font-bold" },
      { value: lifeYears(person), className: "fill-on-surface-variant" },
    ].filter((row) => row.value);
    // Les années ne sont écrites que s'il y a la place de trois lignes lisibles.
    if (rows.length === 3 && place.height < 3 * LINE * 0.8) rows.pop();
    if (!rows.length) return;
    const scale = Math.min(1.1, place.height / (rows.length * LINE));
    if (scale < 0.12) return;
    const group = d3
      .select(this)
      .append("g")
      .attr("class", "pointer-events-none")
      .attr("transform", `translate(${place.x},${place.y}) rotate(${place.angle}) scale(${scale})`);
    rows.forEach((row, index) => {
      group
        .append("text")
        .attr("y", (index - (rows.length - 1) / 2) * LINE + FONT * 0.35)
        .attr("text-anchor", "middle")
        .attr("font-size", FONT)
        .attr("class", row.className)
        .text(row.value)
        .each(function () {
          fitText(this, place.width / scale);
        });
    });
  }

  /** Pastille au bord extérieur d'une place : implexe (×2) ou autres parents (+). */
  function badge(selection, position, label) {
    selection.each(function (card) {
      let x = position * (card.outer - 8);
      let y = -(card.outer - 8) * 0.75;
      let scale = 1;
      if (card.generation > 0) {
        const { startAngle, endAngle, outerRadius: outer } = sector(card);
        const width = endAngle - startAngle;
        const length = width * outer;
        scale = Math.min(1, length / 40);
        const angle = (startAngle + endAngle) / 2 + position * (width / 2 - (11 * scale) / outer);
        [x, y] = point(angle, outer - 11 * scale);
      }
      const group = d3
        .select(this)
        .append("g")
        .attr("class", "pointer-events-none")
        .attr("transform", `translate(${x},${y}) scale(${scale})`);
      group.append("circle").attr("r", 9).attr("class", "fill-primary");
      group
        .append("text")
        .attr("y", 3.5)
        .attr("text-anchor", "middle")
        .attr("class", "fill-on-primary text-[0.5625rem] font-bold")
        .text(label(card));
    });
  }

  function drawCards() {
    cardSelection = cardLayer
      .selectAll("g.place")
      .data(layout.cards, (card) => card.key)
      .join("g")
      .attr("class", "place group cursor-pointer outline-none")
      .attr("tabindex", 0)
      .attr("role", "button")
      .attr("aria-controls", panelId || null)
      .attr("aria-describedby", tooltip.id || null)
      .attr("aria-label", (card) => {
        const where = card.role === "root" ? ", personne centrale" : "";
        return `${card.person.display_name}${where} : afficher son résumé`;
      })
      .on("click", (event, card) => {
        event.stopPropagation();
        canvas.clicked();
        clickedCard = card.key;
        onSelect(card.person, { add: event.ctrlKey || event.metaKey });
      })
      .on("dblclick", (event, card) => {
        event.stopPropagation();
        if (event.ctrlKey || event.metaKey) return;
        onCenter(card.person);
      })
      .on("keydown", (event, card) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelect(card.person, { add: event.ctrlKey || event.metaKey });
        }
      })
      .on("pointerenter", (event, card) => onPointerEnter(event, cardLines(card)))
      .on("pointerleave", hideTooltip)
      .on("focus", (event, card) => canvas.onFocus(event, cardLines(card)))
      .on("blur", hideTooltip);
    cardSelection.selectAll("*").remove();

    cardSelection
      .append("path")
      .attr("d", outline)
      .attr("class", (card) => sexStyle(card.person).card)
      .attr("fill-opacity", (card) => (card.repeat ? 0.5 : 1))
      .attr("stroke-width", (card) => (card.role === "root" ? 2.5 : 1))
      // Le bord dit la filiation qui a placé le secteur, comme les traits de l'arbre.
      .attr("stroke-dasharray", (card) => {
        if (card.repeat) return "5 3";
        return card.kind === null ? null : filiationDash(card.kind);
      });
    // Cadres : sélection (affiché par select()), chemin de parenté (showPath()), focus.
    for (const [mark, className, width] of [
      ["data-path", "hidden fill-none stroke-primary", 3],
      ["data-selection", "hidden fill-none stroke-on-surface", 3.5],
      [null, "hidden fill-none stroke-primary group-focus-visible:inline", 2],
    ]) {
      const path = cardSelection
        .append("path")
        .attr("d", outline)
        .attr("class", `pointer-events-none ${className}`);
      path.attr("stroke-width", width);
      if (mark) path.attr(mark, "");
      else path.attr("stroke-dasharray", "4 2");
    }
    cardSelection.each(drawText);
    badge(cardSelection.filter((card) => card.places > 1), 1, (card) => `×${card.places}`);
    badge(cardSelection.filter((card) => card.others.length > 0), -1, () => "+");
  }

  /** « Tout voir » demandé : le dessin n'est plus réajusté seul. */
  function fitAll() {
    canvas.cancelFraming();
    canvas.touched = true;
    fit();
  }

  /** Les secteurs, pour la vue d'ensemble. */
  const overviewMarks = () =>
    layout.cards.map((card) => ({
      ...extent([card]),
      path: outline(card),
      color: card.role === "root" ? "--color-primary" : sexColor(card.person),
    }));

  /** Tout l'éventail à l'écran : les branches profondes d'un seul côté le décentrent. */
  function fit(animate = true) {
    if (!layout) return;
    const { x, y, width, height } = extent([...layout.cards, ...layout.unknown]);
    apply(transformFor(x, y, width, height, 1.4, 16).transform, animate);
  }

  const home = (animate = true) => fit(animate);

  function focusRoot(animate = true) {
    if (layout) apply(canvas.centeredOn(1.2), animate);
  }

  /** Comme frame() de view.js : l'éventail, lui, se voit toujours en entier au départ. */
  function frame(personId) {
    canvas.afterClick(() => {
      if (!canvas.touched) return home();
      const places = layout.cards.filter((card) => card.person.id === personId);
      const card =
        places.find((item) => item.key === clickedCard) ??
        places.find((item) => !item.repeat) ??
        places[0];
      if (!card) return;
      const { x, y } = textPlace(card);
      canvas.keepVisible(x, y);
    });
  }

  function render(next) {
    hideTooltip();
    canvas.cancelFraming();
    layout = next;
    canvas.touched = false;
    drawUnknown();
    drawCards();
    drawRings();
    const count = new Set(layout.cards.map((card) => card.person.id)).size;
    svg.attr("aria-label", `Éventail des ancêtres : ${count} personne${count > 1 ? "s" : ""}`);
    canvas.setOverview(overviewMarks);
    home(false);
  }

  /**
   * Passe des places par-dessus leurs voisines. Déplacer l'élément qui a le focus le lui
   * ferait perdre, et Échap ne serait plus entendu : on le lui rend.
   */
  function raise(selection) {
    const active = document.activeElement;
    selection.raise();
    if (active !== document.activeElement && svg.node().contains(active)) {
      active.focus({ preventScroll: true });
    }
  }

  function select(personId) {
    cardSelection
      .selectAll("[data-selection]")
      .classed("hidden", function () {
        return d3.select(this.parentNode).datum().person.id !== personId;
      });
    cardSelection.attr("aria-pressed", (card) => String(card.person.id === personId));
    raise(cardSelection.filter((card) => card.person.id === personId));
  }

  /** Met un chemin de parenté en évidence (résultat de treePath), ou le retire (null). */
  function showPath(path) {
    const has = (card) => path.persons.has(card.person.id) || path.around.has(card.person.id);
    cardSelection.classed(DIMMED, (card) => path !== null && !has(card));
    unknownLayer.selectAll("path").classed(DIMMED, path !== null);
    cardSelection.selectAll("[data-path]").classed("hidden", function () {
      return path === null || !has(d3.select(this.parentNode).datum());
    });
    if (path === null) return;
    // Le cadrage du chemin l'emporte sur celui de la sélection.
    canvas.cancelFraming();
    const cards = layout.cards.filter(has);
    if (!cards.length) return;
    raise(cardSelection.filter(has));
    canvas.touched = true;
    const { x, y, width, height } = extent(cards);
    apply(transformFor(x, y, width, height, 1.4).transform, true);
  }

  function focusPerson(personId) {
    cardSelection
      .filter((card) => card.person.id === personId && !card.repeat)
      .node()
      ?.focus();
  }

  return {
    render,
    focusRoot: () => {
      canvas.cancelFraming();
      canvas.touched = true;
      focusRoot();
    },
    select,
    frame,
    showPath,
    focusPerson,
    destroy: canvas.destroy,
  };
}
