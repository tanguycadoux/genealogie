// Dessin de l'arbre classique avec D3 : les cartes des personnes, les unions et les
// traits, aux positions calculées par layout.js (pas de forces : rien ne bouge seul),
// avec zoom, déplacement, info-bulle et sélection.
//
// Les couleurs viennent du thème (bloc @theme de static/src/app.css) par les classes
// Tailwind qui en découlent (fill-male-container, stroke-outline…) : aucune couleur en
// dur ici. Tailwind lit ce fichier (@source dans app.css) : les classes doivent y être
// écrites en entier.

// D3 v7, copie locale (static/vendor/d3/, voir le README) : le bundle UMD définit
// `globalThis.d3` quand on l'importe.
import "../../vendor/d3/d3.min.js";

import { lifeYears, personLines, siblingLabel, unionLines } from "../shared/people.js";
import { CARD_HEIGHT, CARD_WIDTH } from "./layout.js";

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
// Traits des filiations : plein (biologique), tirets (adoptive, d'accueil, autre),
// pointillés (nature inconnue : lien incertain).
const FILIATION_DASHES = { biological: null, unknown: "2 3" };
const OTHER_FILIATION_DASH = "6 4";
// Largeur utile du texte d'une carte (à droite du symbole du sexe).
const TEXT_LEFT = -CARD_WIDTH / 2 + 22;
const TEXT_WIDTH = CARD_WIDTH - 28;
// Vue de départ : tout l'arbre s'il tient à cette échelle au moins ; sinon la personne
// centrale, à l'échelle DETAIL_SCALE.
const MIN_FIT_SCALE = 0.45;
const DETAIL_SCALE = 0.9;
// Chemin de parenté : ses traits en couleur, le reste atténué.
const DIMMED = "opacity-15";
const ON_PATH = "stroke-primary!";

/** Vrai si la personne a demandé moins d'animations (réglage du système). */
function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Taille d'un rem en pixels : pour placer l'info-bulle en rem. */
function remInPixels() {
  return parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
}

/** Raccourcit le texte d'un élément <text> pour qu'il tienne dans `width` (avec « … »). */
function fitText(element, width) {
  let text = element.textContent;
  if (element.getComputedTextLength() <= width) return;
  while (text.length > 1 && element.getComputedTextLength() > width) {
    text = text.slice(0, -1);
    element.textContent = `${text.trimEnd()}…`;
  }
}

/**
 * Crée la vue dans `container` (élément positionné, qui contient déjà l'info-bulle
 * `tooltip`). Rappels :
 * - `onSelect(person, { add })` : clic sur une carte, ou Entrée, Espace au clavier ;
 *   `add` : avec Ctrl (ou Cmd), pour la choisir dans un lien de parenté ;
 * - `onCenter(person)` : double-clic sur une carte ;
 * - `onBackground()` : clic sur le fond du dessin.
 * `panelId` : identifiant du panneau que la sélection ouvre (aria-controls).
 * Renvoie { render, fit, focusRoot, select, showPath, focusPerson }.
 */
export function createView(container, { tooltip, panelId, onSelect, onCenter, onBackground }) {
  const svg = d3
    .select(container)
    .insert("svg", ":first-child")
    .attr("class", "absolute inset-0 size-full touch-none select-none")
    .attr("role", "group")
    .attr("aria-label", "Arbre généalogique");
  const scene = svg.append("g");
  const linkLayer = scene.append("g").attr("fill", "none");
  const unionLayer = scene.append("g");
  const cardLayer = scene.append("g");

  let layout = null;
  let cardSelection = cardLayer.selectAll("g");

  // Pas de viewBox : une unité du dessin vaut un pixel, et le zoom (transform de la
  // scène) fait le reste. Tant qu'on n'a pas touché au dessin, il est réajusté quand la
  // zone change de taille (mise en page qui se termine, fenêtre, panneau).
  let touched = false;
  new ResizeObserver(() => {
    if (!touched) home(false);
  }).observe(container);

  // Zoom (molette, pincement) et déplacement (glisser le fond). Pas de zoom au
  // double-clic : il sert à recentrer l'arbre. D3 n'envoie pas de clic après un
  // déplacement.
  const zoom = d3
    .zoom()
    .scaleExtent([0.03, 4])
    .on("zoom", (event) => {
      scene.attr("transform", event.transform);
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

  /** Lignes de l'info-bulle d'une carte : la personne, puis sa place dans l'arbre. */
  function cardLines(card) {
    const lines = personLines(card.person);
    const sibling = card.role === "sibling" ? siblingLabel(card.person.sibling, card.person.sex) : null;
    if (sibling) lines.push(`${sibling} de la personne centrale`);
    if (card.places > 1) {
      const which = card.repeat ? "celle-ci est un renvoi" : "celle-ci est la principale";
      lines.push(`Implexe : présente à ${card.places} places de l'arbre (${which})`);
    } else if (card.implex) {
      lines.push("Implexe : atteinte par plusieurs chemins");
    }
    return lines;
  }

  function onPointerEnter(event, lines) {
    if (event.pointerType === "touch") return;
    const box = container.getBoundingClientRect();
    showTooltip(lines, event.clientX - box.left, event.clientY - box.top);
  }

  function onFocus(event, card) {
    const box = container.getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    showTooltip(cardLines(card), own.right - box.left, own.bottom - box.top);
  }

  function drawLinks() {
    const partnerPath = (link) => {
      if (!link.level) return `M${link.x1},${link.y}H${link.x2}`;
      // Un autre conjoint est entre les deux : le trait passe au-dessus des cartes, par
      // le point d'union. Côté de la personne aux conjoints multiples, il part du haut de
      // sa carte, à l'écart du milieu (où arrive le trait de ses parents) ; côté du
      // conjoint, il arrive au milieu du haut de sa carte.
      if (link.hub) {
        const start = link.x1 + Math.sign(link.x2 - link.x1) * (CARD_WIDTH / 2 - 14);
        return `M${start},${link.top}V${link.lifted}H${link.x2}`;
      }
      return `M${link.x2},${link.lifted}H${link.x1}V${link.top}`;
    };
    const childPath = (link) =>
      `M${link.x1},${link.y1}V${link.barY}H${link.x2}V${link.y2}`;

    linkLayer
      .selectAll("path.partner")
      .data(layout.partnerLinks)
      .join("path")
      .attr("class", "partner stroke-outline")
      .attr("stroke-width", 2)
      .attr("d", partnerPath);

    linkLayer
      .selectAll("path.child")
      .data(layout.childLinks)
      .join("path")
      .attr("class", "child stroke-outline")
      .attr("stroke-width", 1.5)
      .attr("stroke-dasharray", (link) =>
        link.kind in FILIATION_DASHES ? FILIATION_DASHES[link.kind] : OTHER_FILIATION_DASH,
      )
      .attr("d", childPath);
  }

  function drawUnions() {
    unionLayer
      .selectAll("circle")
      .data(layout.unions, (union) => union.key)
      .join("circle")
      .attr("cx", (union) => union.x)
      .attr("cy", (union) => union.y)
      .attr("r", 4)
      .attr("class", "fill-outline")
      .on("pointerenter", (event, union) => onPointerEnter(event, unionLines(union.union)))
      .on("pointerleave", hideTooltip);
  }

  function drawCards() {
    cardSelection = cardLayer
      .selectAll("g")
      .data(layout.cards, (card) => card.key)
      .join("g")
      .attr("transform", (card) => `translate(${card.x},${card.y})`)
      .attr("class", "group cursor-pointer outline-none")
      .attr("tabindex", 0)
      .attr("role", "button")
      .attr("aria-controls", panelId || null)
      .attr("aria-describedby", tooltip.id || null)
      .attr("aria-label", (card) => {
        const name = card.person.display_name;
        const where = card.role === "root" ? ", personne centrale" : "";
        return `${name}${where} : afficher son résumé`;
      })
      .on("click", (event, card) => {
        // Le clic ne doit pas atteindre le fond, qui fermerait le panneau.
        event.stopPropagation();
        touched = true;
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
      .on("focus", onFocus)
      .on("blur", hideTooltip);
    cardSelection.selectAll("*").remove();

    const style = (card) => SEX_STYLES[card.person.sex] ?? OTHER_SEX_STYLE;
    const box = (selection, inset, attributes) =>
      selection
        .append("rect")
        .attr("x", -CARD_WIDTH / 2 - inset)
        .attr("y", -CARD_HEIGHT / 2 - inset)
        .attr("width", CARD_WIDTH + 2 * inset)
        .attr("height", CARD_HEIGHT + 2 * inset)
        .attr("rx", 8 + inset)
        .call((rect) => {
          for (const [name, value] of Object.entries(attributes)) rect.attr(name, value);
        });

    // Personne centrale : un halo.
    box(
      cardSelection.filter((card) => card.role === "root"),
      6,
      { class: "fill-primary/15 stroke-primary", "stroke-width": 1 },
    );
    // Personne sélectionnée (toutes ses places) : un cadre plein (affiché par select()).
    box(cardSelection, 4, {
      "data-selection": "",
      class: "hidden fill-none stroke-primary",
      "stroke-width": 3,
    });
    // La carte. Un renvoi (autre place d'une personne déjà dessinée) : bord en tirets.
    box(cardSelection, 0, {}).each(function (card) {
      d3.select(this)
        .attr("class", style(card).card)
        .attr("stroke-width", card.role === "root" ? 2.5 : 1.5)
        .attr("stroke-dasharray", card.repeat ? "5 3" : null);
    });
    // Anneau de focus du clavier, visible seulement au focus (classes group-*).
    box(cardSelection, 8, {
      class: "hidden fill-none stroke-primary group-focus-visible:inline",
      "stroke-width": 1.5,
      "stroke-dasharray": "4 2",
    });

    cardSelection
      .append("path")
      .attr("transform", `translate(${-CARD_WIDTH / 2 + 12},${-CARD_HEIGHT / 2 + 14})`)
      .attr("d", (card) => d3.symbol(style(card).symbol, 50)())
      .attr("class", (card) => style(card).mark);

    // Trois lignes : prénoms, NOM, années de vie.
    const text = (selection, y, className, value) =>
      selection
        .append("text")
        .attr("x", TEXT_LEFT)
        .attr("y", y)
        .attr("class", `pointer-events-none ${className}`)
        .text(value)
        .each(function () {
          fitText(this, TEXT_WIDTH);
        });
    const given = (card) => card.person.given_names || (card.person.surname ? "" : card.person.display_name);
    text(cardSelection, -9, "fill-on-surface text-[0.6875rem]", given);
    text(cardSelection, 6, "fill-on-surface text-[0.6875rem] font-bold", (card) =>
      card.person.surname.toLocaleUpperCase("fr"),
    );
    text(cardSelection, 21, "fill-on-surface-variant text-[0.625rem]", (card) => lifeYears(card.person));

    // Implexe : une pastille avec le nombre de places de la personne (une personne
    // atteinte par plusieurs chemins mais dessinée une seule fois n'en a pas : l'info-bulle
    // et le panneau le disent).
    const implex = cardSelection.filter((card) => card.places > 1);
    implex
      .append("circle")
      .attr("cx", CARD_WIDTH / 2 - 2)
      .attr("cy", -CARD_HEIGHT / 2 + 2)
      .attr("r", 9)
      .attr("class", "fill-primary");
    implex
      .append("text")
      .attr("x", CARD_WIDTH / 2 - 2)
      .attr("y", -CARD_HEIGHT / 2 + 5.5)
      .attr("text-anchor", "middle")
      .attr("class", "pointer-events-none fill-on-primary text-[0.5625rem] font-bold")
      .text((card) => `×${card.places}`);
  }

  /** Transformation qui montre la zone (x, y, largeur, hauteur) du dessin, centrée. */
  function transformFor(x, y, width, height, maxScale) {
    const box = container.getBoundingClientRect();
    const margin = 40;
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
  }

  function apply(transform, animate) {
    const target = !animate || prefersReducedMotion() ? svg : svg.transition().duration(500);
    target.call(zoom.transform, transform);
  }

  /** Tout l'arbre à l'écran (zoom au plus 1). */
  function fit(animate = true) {
    if (!layout) return;
    const { minX, maxX, minY, maxY } = layout.bounds;
    apply(transformFor(minX, minY, maxX - minX, maxY - minY, 1).transform, animate);
  }

  /** La personne centrale au milieu, à une échelle lisible. */
  function focusRoot(animate = true) {
    if (!layout) return;
    const box = container.getBoundingClientRect();
    apply(
      d3.zoomIdentity.translate(box.width / 2, box.height / 2).scale(DETAIL_SCALE),
      animate,
    );
  }

  /** Vue de départ : tout l'arbre s'il reste lisible, sinon la personne centrale. */
  function home(animate = true) {
    if (!layout) return;
    const { minX, maxX, minY, maxY } = layout.bounds;
    const { scale, transform } = transformFor(minX, minY, maxX - minX, maxY - minY, 1);
    if (scale >= MIN_FIT_SCALE) apply(transform, animate);
    else focusRoot(animate);
  }

  /** Dessine une disposition (résultat de layoutTree), puis règle la vue de départ. */
  function render(next) {
    hideTooltip();
    layout = next;
    touched = false;
    drawLinks();
    drawUnions();
    drawCards();
    const count = new Set(layout.cards.map((card) => card.person.id)).size;
    svg.attr("aria-label", `Arbre généalogique : ${count} personne${count > 1 ? "s" : ""}`);
    home(false);
  }

  /** Marque toutes les places de la personne sélectionnée (identifiant, ou null). */
  function select(personId) {
    cardSelection
      .selectAll("[data-selection]")
      .classed("hidden", function () {
        return d3.select(this.parentNode).datum().person.id !== personId;
      });
    cardSelection.attr("aria-pressed", (card) => String(card.person.id === personId));
  }

  /**
   * Met un chemin de parenté en évidence (résultat de treePath) : ses traits en couleur,
   * le reste atténué, et le zoom sur celles de ses personnes qui sont dans l'arbre.
   * null : plus de chemin.
   */
  function showPath(path) {
    const has = (id) => path.persons.has(id) || path.around.has(id);
    const dimmed = (selection, on) => selection.classed(DIMMED, (d) => path !== null && !on(d));
    dimmed(cardSelection, (card) => has(card.person.id));
    dimmed(unionLayer.selectAll("circle"), (mark) => path.unions.has(mark.union.id));
    for (const [kind, on] of [
      ["partner", (link) => path.unions.has(link.union) && path.persons.has(link.person)],
      ["child", (link) => path.filiations.has(`${link.union}-${link.child}`)],
    ]) {
      const links = linkLayer.selectAll(`path.${kind}`);
      dimmed(links, on);
      const highlighted = links.filter((link) => path !== null && on(link));
      links.classed(ON_PATH, false).attr("stroke-width", kind === "partner" ? 2 : 1.5);
      // Par-dessus les autres : des traits peuvent se recouvrir.
      highlighted.classed(ON_PATH, true).attr("stroke-width", 3.5).raise();
    }
    if (path === null) return;
    const cards = layout.cards.filter((card) => has(card.person.id));
    if (!cards.length) return;
    touched = true;
    const xs = cards.map((card) => card.x);
    const ys = cards.map((card) => card.y);
    const x = Math.min(...xs) - CARD_WIDTH / 2;
    const y = Math.min(...ys) - CARD_HEIGHT / 2;
    const width = Math.max(...xs) + CARD_WIDTH / 2 - x;
    const height = Math.max(...ys) + CARD_HEIGHT / 2 - y;
    apply(transformFor(x, y, width, height, 1).transform, true);
  }

  /** Donne le focus à la (première) carte d'une personne. */
  function focusPerson(personId) {
    cardSelection
      .filter((card) => card.person.id === personId && !card.repeat)
      .node()
      ?.focus();
  }

  return {
    render,
    fit: () => {
      touched = true;
      fit();
    },
    focusRoot: () => {
      touched = true;
      focusRoot();
    },
    select,
    showPath,
    focusPerson,
  };
}
