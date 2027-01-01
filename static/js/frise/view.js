// Dessin de la frise avec D3 : les barres de vie sur un axe du temps vertical, les
// traits vers les enfants et les unions, avec zoom sur le temps, déplacement,
// info-bulle et sélection.
//
// Le zoom ne change que l'échelle verticale (les années) : les colonnes gardent leur
// largeur et le texte sa taille. « Tout voir » est le seul à resserrer les colonnes.
//
// La frise occupe la page ; la boîte des réglages (en haut à gauche), le bloc de la vue
// d'ensemble (en bas à gauche) et le panneau de la personne sont posés dessus. « Tout
// voir », « Personne centrale » et le cadrage d'un chemin de parenté ou d'une personne se
// font à côté d'eux (freeArea, measure, inset).
//
// Les couleurs viennent du thème, par les classes Tailwind : aucune couleur en dur ici.
// Tailwind lit ce fichier : les classes doivent y être écrites en entier.

import "../../vendor/d3/d3.min.js";

import { fitText } from "../shared/canvas.js";
import { overlaps } from "../shared/minimap-geometry.js";
import { createMinimap } from "../shared/minimap.js";
import { DIMMED, filiationDash, SEX_STYLES, sexColor, sexKey } from "../shared/marks.js";
import { lifeYears, personLines, unionLines } from "../shared/people.js";
import { createTooltip } from "../shared/tooltip.js";
import { dateNotes, yearsLabel } from "./notes.js";

const d3 = globalThis.d3;

// Unités du dessin (pixels).
const COLUMN = 128;
const BAR = 12;
const AXIS = 52;
const TOP = 12;
const LABEL_HEIGHT = 42;
const TEXT_WIDTH = COLUMN - BAR - 14;
// Colonnes resserrées : en dessous de ce rapport, le nom s'écrit le long de la barre ;
// trop serrées, il n'est plus écrit (l'info-bulle le donne).
const MIN_LABEL_SCALE = 0.75;
const MIN_NAME_SCALE = 0.22;
const MIN_COLUMN_SCALE = 0.12;
// Pixels par année au plus.
const MAX_ZOOM = 120;
const ZOOM_STEP = 1.5;
const PAN_STEP = 60;

/**
 * Crée la vue dans `container` (élément positionné, qui contient déjà l'info-bulle).
 * `panel` et `controls`, facultatifs : le panneau de la personne et la boîte des réglages,
 * posés sur la frise, qui se cadre alors à côté (`controls` : tout ce qui est en haut à
 * gauche, bouton replié compris). `minimap`, facultatif : la boîte de la vue
 * d'ensemble (shared/minimap.js), où la frise se voit en entier, colonnes à leur taille.
 * Rappels : `onSelect(person, { add })` (`add` : avec Ctrl ou Cmd, pour la choisir dans un
 * lien de parenté), `onCenter(person)`, `onBackground()`, `onPeriod(from, to)` (années
 * visibles, après chaque mouvement).
 * Renvoie { render, home, showPeriod, select, focusPerson, showPath,
 * showPerson }.
 */
export function createView(container, { tooltip, panelId, panel, controls, minimap, onSelect, onCenter, onBackground, onPeriod }) {
  const svg = d3
    .select(container)
    .insert("svg", ":first-child")
    .attr("class", "absolute inset-0 size-full touch-none select-none outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary")
    .attr("role", "group")
    .attr("tabindex", 0)
    .attr("aria-label", "Frise chronologique");

  // Dégradés des extrémités incertaines : « in » apparaît, « out » s'estompe.
  const defs = svg.append("defs");
  for (const [sex, style] of Object.entries(SEX_STYLES)) {
    for (const [direction, from, to] of [["in", 0.05, 1], ["out", 1, 0.05]]) {
      const gradient = defs
        .append("linearGradient")
        .attr("id", `frise-${direction}-${sex}`)
        .attr("x1", 0).attr("y1", 0).attr("x2", 0).attr("y2", 1);
      for (const [offset, opacity] of [[0, from], [1, to]]) {
        gradient.append("stop").attr("offset", offset).attr("stop-opacity", opacity).attr("class", style.stop);
      }
    }
  }

  const { show: showTooltip, hide: hideTooltip, onPointerEnter } = createTooltip(container, tooltip);

  const gridLayer = svg.append("g").attr("aria-hidden", "true");
  const scene = svg.append("g");
  const linkLayer = scene.append("g").attr("fill", "none");
  // Traits du chemin de parenté, par-dessus les autres et sous les barres.
  const pathLayer = scene.append("g").attr("fill", "none").attr("aria-hidden", "true");
  const barLayer = scene.append("g");
  const axisLayer = svg.append("g").attr("aria-hidden", "true");
  const axisBackground = axisLayer.append("rect").attr("width", AXIS).attr("class", "fill-surface-container");
  const tickLayer = axisLayer.append("g");

  let layout = null;
  let barSelection = barLayer.selectAll("g");
  // Vue : pixels par année, année en haut de la zone, décalage et resserrement des colonnes.
  const view = { zoom: 4, year: 1800, x: 0, columns: 1 };
  let touched = false;
  let frame = null;
  let selected = null;
  let uncovering = null;
  // Marge au-dessus de la première année (plus grande quand « Tout voir » passe sous la
  // boîte repliée).
  let margin = TOP;
  // Ce qui est posé à gauche de la frise, dans le repère de la zone (voir measure).
  let blocks = [];
  // Chemin de parenté montré (voir showPath), ou null.
  let path = null;

  const size = () => container.getBoundingClientRect();
  const y = (year) => (year - layout.minYear) * view.zoom;
  const offsetY = () => TOP - y(view.year);
  const columnX = (column) => column * COLUMN * view.columns;
  const barX = (bar) => columnX(bar.column) + 6;

  /**
   * La partie de la zone que le panneau ne couvre pas : à droite sur grand écran, en bas
   * quand il est une feuille sur toute la largeur. { width, height }, axe compris.
   */
  function freeArea() {
    const area = size();
    let { width, height } = area;
    if (panel && !panel.hidden) {
      const cover = panel.getBoundingClientRect();
      if (cover.width < area.width / 2) width = cover.left - area.left;
      else height = Math.max(0, cover.top - area.top);
    }
    return { width, height };
  }

  /**
   * Relève ce qui est posé à gauche de la frise : la boîte des réglages (ou son bouton) et
   * le bloc de la vue d'ensemble. Une boîte ouverte sur presque toute la largeur ne compte
   * pas. À appeler avant tout cadrage.
   */
  function measure() {
    const area = size();
    blocks = [controls?.getBoundingClientRect(), overview.rect()]
      .filter((box) => box?.width && box.width < area.width * 0.7)
      .map((box) => ({
        x: box.left - area.left,
        y: box.top - area.top,
        width: box.width,
        height: box.height,
      }));
  }

  /** Un bloc peu haut (bouton replié, petit écran) : la frise passe au-dessous ou au-dessus. */
  const isLow = (block) => block.height < size().height / 4;

  /**
   * Abscisse (après l'axe) à partir de laquelle une barre se voit : à droite des blocs
   * qu'elle croise en hauteur, avec le temps montré. `among` : les blocs qui comptent.
   */
  function inset(bar, among = blocks) {
    const top = TOP + (bar.top - view.year) * view.zoom;
    const bottom = TOP + (bar.bottom - view.year) * view.zoom;
    return Math.max(
      8,
      ...among
        .filter((block) => top < block.y + block.height && bottom > block.y)
        .map((block) => block.x + block.width - AXIS + 4),
    );
  }

  /** Le plus petit `view.x` auquel aucune de ces barres n'est sous la boîte. */
  const clearing = (bars, among) => Math.max(...bars.map((bar) => inset(bar, among) - columnX(bar.column)));

  /**
   * Resserrement des colonnes pour que celles de `first` à `end` (exclue) tiennent dans
   * `room`, les barres `bars` restant à côté de la boîte des réglages.
   */
  function squeeze(bars, first, end, room, among) {
    const limits = bars
      .filter((bar) => inset(bar, among) > 8)
      .map((bar) => (room - 8 - inset(bar, among)) / ((end - bar.column) * COLUMN));
    return Math.max(MIN_COLUMN_SCALE, Math.min((room - 16) / ((end - first) * COLUMN), ...limits));
  }

  function fitZoom() {
    return Math.max(0.2, (freeArea().height - 2 * TOP) / Math.max(1, layout.maxYear - layout.minYear));
  }

  /**
   * Garde le temps dans la frise : on ne remonte pas avant la première barre, on ne
   * descend pas après la dernière (au plus tard aujourd'hui, voir layoutTimeline).
   */
  function clamp() {
    const { width } = size();
    // La hauteur libre : le bas de la frise peut remonter au-dessus d'une feuille.
    const { height } = freeArea();
    const first = layout.minYear - Math.max(TOP, margin - TOP) / view.zoom;
    const last = layout.maxYear - (height - 2 * TOP) / view.zoom;
    // La première année reste permise même sur une frise plus courte que la place (« Tout
    // voir » au-dessus de la vue d'ensemble).
    view.year = Math.min(Math.max(last, layout.minYear), Math.max(first, view.year));
    const total = layout.columns * COLUMN * view.columns;
    view.x = Math.min(width - AXIS - 40, Math.max(40 - total, view.x));
  }

  // Géométrie (dépend du zoom et du resserrement), puis position (déplacement).
  let drawnScale = "";
  function update() {
    frame = null;
    if (!layout || !container.offsetHeight) return;
    clamp();
    const scale = `${view.zoom}/${view.columns}`;
    if (scale !== drawnScale) {
      drawnScale = scale;
      drawGeometry();
    }
    scene.attr("transform", `translate(${AXIS + view.x},${offsetY()})`);
    placeLabels();
    drawAxis();
    overview.update();
    onPeriod(view.year + 0, Math.min(layout.maxYear, view.year + (freeArea().height - TOP) / view.zoom));
  }

  function schedule() {
    frame ??= requestAnimationFrame(update);
  }

  // La vue d'ensemble a ses deux axes indépendants : les colonnes, à leur taille (pas
  // resserrées), et les années. Le zoom n'y change donc que la hauteur du cadre.
  const overview = createMinimap(minimap, {
    container,
    stretch: true,
    viewport() {
      const { width, height } = size();
      return {
        x: -view.x / view.columns,
        y: view.year - TOP / view.zoom,
        width: (width - AXIS) / view.columns,
        height: height / view.zoom,
      };
    },
    centerOn(x, year) {
      if (!layout) return;
      const { width, height } = size();
      view.x = (width - AXIS) / 2 - x * view.columns;
      view.year = year - (height / 2 - TOP) / view.zoom;
      touched = true;
      hideTooltip();
      schedule();
    },
    zoomIn: () => zoomBy(ZOOM_STEP),
    zoomOut: () => zoomBy(1 / ZOOM_STEP),
    fit: () => fit(),
  });

  const overviewMarks = () =>
    layout.bars.map((bar) => ({
      x: bar.column * COLUMN + 6,
      y: bar.top,
      width: BAR,
      height: bar.bottom - bar.top,
      color: bar.role === "root" ? "--color-primary" : sexColor(bar.person),
    }));

  function drawAxis() {
    const { width, height } = size();
    axisBackground.attr("height", height);
    const scale = d3
      .scaleLinear()
      .domain([view.year - TOP / view.zoom, view.year + (height - TOP) / view.zoom])
      .range([0, height]);
    const ticks = layout.undatable ? [] : scale
      .ticks(Math.max(2, Math.floor(height / 50)))
      .filter((year) => Number.isInteger(year) && year <= layout.maxYear);
    gridLayer
      .selectAll("line")
      .data(ticks)
      .join("line")
      .attr("x1", AXIS)
      .attr("x2", width)
      .attr("y1", scale)
      .attr("y2", scale)
      .attr("class", "stroke-outline-variant")
      .attr("stroke-width", 1)
      .attr("stroke-opacity", 0.6);
    tickLayer
      .selectAll("text")
      .data(ticks)
      .join("text")
      .attr("x", AXIS - 8)
      .attr("y", (year) => scale(year) + 4)
      .attr("text-anchor", "end")
      .attr("class", "fill-on-surface-variant text-xs")
      .text((year) => year);
  }

  /** Le nom reste visible quand le haut de la barre est sorti de la zone. */
  function placeLabels() {
    const top = -offsetY() + 4;
    const labels = view.columns >= MIN_LABEL_SCALE;
    const stick = (bar, height) => {
      const start = y(bar.top);
      const lowest = Math.max(start, y(bar.bottom) - height);
      return Math.min(lowest, Math.max(start, top));
    };
    barSelection
      .select("[data-label]")
      .attr("display", labels ? null : "none")
      .attr("transform", (bar) => `translate(${barX(bar) + BAR + 6},${stick(bar, LABEL_HEIGHT)})`);
    barSelection
      .select("[data-name]")
      .attr("display", !labels && view.columns >= MIN_NAME_SCALE ? null : "none")
      .attr("transform", (bar) => `translate(${barX(bar) + BAR + 3},${stick(bar, 4 * LABEL_HEIGHT)}) rotate(90)`);
  }

  function drawLinks() {
    const middle = (bar) => barX(bar) + BAR / 2;
    linkLayer
      .selectAll("path.child")
      .data(layout.childLinks)
      .join("path")
      .attr("class", "child stroke-outline")
      .attr("stroke-width", 1.5)
      .attr("stroke-dasharray", (link) => filiationDash(link.kind))
      .attr("d", (link) => {
        // À la hauteur de la naissance (le début de la partie pleine ou estompée).
        const birth = y(childYear(link.child));
        return `M${middle(link.parent)},${birth}H${middle(link.child)}`;
      });
    // Un point sur la barre de l'autre parent : de quelle union est l'enfant.
    linkLayer
      .selectAll("circle")
      .data(layout.childLinks.filter((link) => link.other))
      .join("circle")
      .attr("cx", (link) => middle(link.other))
      .attr("cy", (link) => y(childYear(link.child)))
      .attr("r", 3.5)
      .attr("class", "fill-surface stroke-on-surface")
      .attr("stroke-width", 1.5)
      .raise();

    const unions = linkLayer
      .selectAll("g.union")
      .data(layout.unionLinks)
      .join((enter) => {
        const group = enter.append("g").attr("class", "union");
        group.append("path").attr("data-line", "").attr("class", "stroke-primary").attr("stroke-width", 2);
        group.append("path").attr("data-mark", "").attr("class", "fill-primary");
        return group;
      })
      .on("pointerenter", (event, link) => onPointerEnter(event, unionLines(link.union)))
      .on("pointerleave", hideTooltip);
    unions
      .select("[data-line]")
      .attr("stroke-dasharray", (link) => (link.dated ? null : "3 3"))
      .attr("d", (link) => `M${middle(link.from)},${y(link.year)}H${middle(link.to)}`);
    unions
      .select("[data-mark]")
      .attr("display", (link) => (link.dated ? null : "none"))
      .attr("transform", (link) => `translate(${barX(link.to) - 6},${y(link.year)})`)
      .attr("d", d3.symbol(d3.symbolDiamond, 55)());
  }

  /** Année où le trait d'une filiation rejoint la barre de l'enfant. */
  function childYear(bar) {
    if (bar.undated) return bar.top;
    return bar.start.open && bar.start.from < bar.start.to ? bar.start.to : (bar.start.from + bar.start.to) / 2;
  }

  /** Les segments d'une barre : partie pleine, extrémités estompées, pointillés. */
  function drawBar(group, bar) {
    const sex = sexKey(bar.person);
    const style = SEX_STYLES[sex];
    const x = barX(bar);
    const shapes = group.select("[data-shapes]");
    shapes.selectAll("*").remove();
    const rect = (from, to, className) =>
      shapes
        .append("rect")
        .attr("x", x)
        .attr("y", y(from))
        .attr("width", BAR)
        .attr("height", Math.max(0, y(to) - y(from)))
        .attr("class", className);
    const line = (x1, y1, x2, y2, width, dash = null) =>
      shapes
        .append("line")
        .attr("x1", x1).attr("y1", y1).attr("x2", x2).attr("y2", y2)
        .attr("class", style.stroke)
        .attr("stroke-width", width)
        .attr("stroke-dasharray", dash);
    const sides = (from, to) => {
      for (const side of [x + 0.5, x + BAR - 0.5]) line(side, y(from), side, y(to), 1, "3 3");
    };

    // Surface cliquable, plus large que la barre.
    shapes
      .append("rect")
      .attr("x", x - 6).attr("y", y(bar.top)).attr("width", BAR + 12)
      .attr("height", Math.max(8, y(bar.bottom) - y(bar.top)))
      .attr("class", "fill-transparent");

    if (bar.undated) {
      rect(bar.top, bar.bottom, `fill-surface ${style.stroke}`).attr("stroke-width", 1.5).attr("stroke-dasharray", "2 4");
      return;
    }
    const { start, end } = bar;
    // Partie pleine (au moins 3 unités, pour qu'une vie très brève reste visible).
    rect(start.to, end.from, style.fill).attr("height", Math.max(3, y(end.from) - y(start.to)));

    if (start.missing) {
      line(x + BAR / 2, y(start.from), x + BAR / 2, y(start.to), 2, "2 4");
    } else if (!start.sharp) {
      rect(start.from, start.to, "").attr("fill", `url(#frise-in-${sex})`);
      if (start.open) sides(start.from, start.to);
    }
    if (start.sharp) line(x - 2, y(start.to), x + BAR + 2, y(start.to), 2);

    if (end.missing) {
      // Décès connu sans date : on ne sait pas quand la vie s'arrête.
      line(x + BAR / 2, y(end.from), x + BAR / 2, y(end.to), 2, "2 4");
      shapes
        .append("text")
        .attr("x", x + BAR / 2).attr("y", y(end.to) + 11)
        .attr("text-anchor", "middle")
        .attr("class", `text-xs ${style.fill}`)
        .text("†?");
    } else if (end.status === "alive") {
      // En vie (aucun décès connu) : la barre va jusqu'à aujourd'hui, sans trait de fin.
    } else if (!end.sharp) {
      rect(end.from, end.to, "").attr("fill", `url(#frise-out-${sex})`);
      if (end.open) sides(end.from, end.to);
    } else {
      line(x - 2, y(end.from), x + BAR + 2, y(end.from), 2);
    }

    for (const mark of bar.marks) {
      line(x + 2, y(mark.year), x + BAR - 2, y(mark.year), 2).attr("class", "stroke-surface");
    }
  }

  /** Les barres d'un chemin : celles de ses personnes et des parents qui l'accompagnent. */
  function pathBars() {
    if (!path) return [];
    return layout.bars.filter((bar) => path.ids.has(bar.person.id) || path.around.has(bar.person.id));
  }

  /** Met le chemin en évidence : le reste atténué, ses traits en couleur. */
  function drawPath() {
    // Rien du chemin n'est sur la frise : elle reste telle quelle.
    const shown = new Set(pathBars());
    const active = shown.size > 0;
    linkLayer.classed(DIMMED, active);
    barSelection.classed(DIMMED, (bar) => active && !shown.has(bar));
    barSelection.select("[data-path]").classed("hidden", (bar) => !path?.ids.has(bar.person.id));

    const middle = (bar) => barX(bar) + BAR / 2;
    const onPath = (bar) => Boolean(bar) && path.ids.has(bar.person.id);
    const segments = [];
    const dots = [];
    if (active) {
      for (const link of layout.childLinks) {
        if (!path.filiations.has(`${link.union}-${link.child.person.id}`)) continue;
        // Le trait part du parent par où passe le chemin : l'autre parent est sur son point.
        const from = !onPath(link.parent) && onPath(link.other) ? link.other : link.parent;
        const year = childYear(link.child);
        segments.push({ d: `M${middle(from)},${y(year)}H${middle(link.child)}` });
        if (link.other) dots.push({ x: middle(link.other), y: y(year) });
      }
      for (const link of layout.unionLinks) {
        if (!path.unions.has(link.union.id) || !onPath(link.from) || !onPath(link.to)) continue;
        segments.push({ d: `M${middle(link.from)},${y(link.year)}H${middle(link.to)}` });
      }
    }
    pathLayer
      .selectAll("path")
      .data(segments)
      .join("path")
      .attr("class", "stroke-primary")
      .attr("stroke-width", 3.5)
      .attr("d", (segment) => segment.d);
    pathLayer
      .selectAll("circle")
      .data(dots)
      .join("circle")
      .attr("cx", (dot) => dot.x)
      .attr("cy", (dot) => dot.y)
      .attr("r", 4)
      .attr("class", "fill-surface stroke-primary")
      .attr("stroke-width", 2);
  }

  /** Amène les barres données dans la zone : colonnes resserrées et temps dézoomé au besoin. */
  function frameBars(bars) {
    measure();
    const { width, height } = freeArea();
    if (!bars.length || !width || !height) return;
    const room = width - AXIS;
    // Les naissances du chemin, d'où partent ses traits, doivent toutes être visibles.
    const tops = bars.map((bar) => bar.top);
    const last = view.year + (height - 2 * TOP) / view.zoom;
    if (Math.min(...tops) < view.year || Math.max(...tops) > last) {
      view.zoom = fitZoom();
      view.year = layout.minYear;
    }
    const first = Math.min(...bars.map((bar) => bar.column));
    const end = Math.max(...bars.map((bar) => bar.column)) + 1;
    const beyond = () => clearing(bars) + columnX(end) > room;
    if (columnX(end - first) > room || beyond()) {
      view.columns = Math.min(view.columns, squeeze(bars, first, end, room));
    }
    const left = columnX(first);
    const right = columnX(end);
    if (view.x + left < 0 || view.x + right > room || view.x < clearing(bars)) {
      view.x = Math.max((room - left - right) / 2, clearing(bars));
    }
    touched = true;
  }

  /**
   * Met un chemin de parenté en évidence et le cadre. `next` : { ids (personnes du chemin),
   * around (parents d'une union traversée), unions, filiations (« union-enfant ») }, ou
   * null pour le retirer.
   */
  function showPath(next) {
    path = next;
    if (!layout) return;
    frameBars(pathBars());
    drawnScale = "";
    drawPath();
    schedule();
  }

  /** Amène une personne dans la zone et lui donne le focus ; faux si elle n'y est pas. */
  function showPerson(personId) {
    const bar = layout?.bars.find((candidate) => candidate.person.id === personId && !candidate.repeat);
    if (!bar) return false;
    reveal(bar);
    update();
    focusPerson(personId);
    return true;
  }

  function drawGeometry() {
    drawLinks();
    barSelection.each(function (bar) {
      const group = d3.select(this);
      drawBar(group, bar);
      const box = {
        x: barX(bar) - 4,
        y: y(bar.top) - 4,
        width: BAR + 8,
        height: Math.max(8, y(bar.bottom) - y(bar.top)) + 8,
      };
      for (const frame of group.selectAll("[data-frame]")) {
        for (const [name, value] of Object.entries(box)) frame.setAttribute(name, value);
      }
    });
    drawPath();
  }

  function createBars() {
    barSelection = barLayer
      .selectAll("g.bar")
      .data(layout.bars, (bar) => `${bar.key}-${bar.person.id}`)
      .join("g")
      .attr("class", "bar group cursor-pointer outline-none")
      .attr("tabindex", 0)
      .attr("role", "button")
      .attr("aria-controls", panelId || null)
      .attr("aria-describedby", tooltip.id || null)
      .attr("aria-label", (bar) => {
        const roles = { root: ", personne centrale", partner: ", conjoint", ancestor: ", ascendant" };
        const who = roles[bar.role] ?? "";
        return `${bar.person.display_name}${who}, ${lifeYears(bar.person) || "sans date"} : afficher son résumé`;
      })
      .on("click", (event, bar) => {
        event.stopPropagation();
        onSelect(bar.person, { add: event.ctrlKey || event.metaKey });
      })
      .on("dblclick", (event, bar) => {
        event.stopPropagation();
        if (!event.ctrlKey && !event.metaKey) onCenter(bar.person);
      })
      .on("keydown", (event, bar) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          event.stopPropagation();
          onSelect(bar.person, { add: event.ctrlKey || event.metaKey });
        }
      })
      .on("pointerenter", (event, bar) => onPointerEnter(event, barLines(bar)))
      .on("pointerleave", hideTooltip)
      .on("focus", function (event, bar) {
        if (!this.matches(":focus-visible")) return;
        reveal(bar);
        update();
        const own = this.getBoundingClientRect();
        showTooltip(barLines(bar), own.right - size().left, Math.max(0, own.top - size().top));
      })
      .on("blur", hideTooltip);
    barSelection.selectAll("*").remove();

    barSelection.append("rect").attr("data-frame", "").attr("data-path", "").attr("rx", 6)
      .attr("class", "hidden fill-none stroke-primary").attr("stroke-width", 1.5);
    barSelection.append("rect").attr("data-frame", "").attr("data-selection", "").attr("rx", 6)
      .attr("class", "hidden fill-none stroke-primary").attr("stroke-width", 3);
    barSelection.append("rect").attr("data-frame", "").attr("rx", 6)
      .attr("class", "hidden fill-none stroke-primary group-focus-visible:inline")
      .attr("stroke-width", 1.5).attr("stroke-dasharray", "4 2");
    barSelection.append("g").attr("data-shapes", "");

    const label = barSelection.append("g").attr("data-label", "");
    const text = (dy, className, value) =>
      label
        .append("text")
        .attr("y", dy)
        // Un liseré de la couleur du fond garde le texte lisible sur les traits.
        .attr("class", `stroke-surface-container-low [paint-order:stroke] [stroke-width:3] ${className}`)
        .text(value)
        .each(function () {
          fitText(this, TEXT_WIDTH);
        });
    const given = (bar) => bar.person.given_names || (bar.person.surname ? "" : bar.person.display_name);
    text(11, "fill-on-surface text-[0.6875rem]", given);
    text(25, "fill-on-surface text-[0.6875rem] font-bold", (bar) => bar.person.surname.toLocaleUpperCase("fr"));
    text(39, "fill-on-surface-variant text-[0.625rem]", (bar) =>
      `${bar.places > 1 ? `×${bar.places} · ` : ""}${yearsLabel(bar.person)}`,
    );
    barSelection
      .append("text")
      .attr("data-name", "")
      .attr("class", "fill-on-surface text-[0.6875rem] stroke-surface-container-low [paint-order:stroke] [stroke-width:3]")
      .classed("italic", (bar) => bar.role === "partner")
      .text((bar) => bar.person.display_name);
    // Renvoi (implexe) : barre à demi effacée ; conjoint : nom en italique.
    barSelection.select("[data-shapes]").attr("opacity", (bar) => (bar.repeat ? 0.4 : null));
    label.classed("italic", (bar) => bar.role === "partner");
  }

  function barLines(bar) {
    const lines = [...personLines(bar.person), ...dateNotes(bar.person)];
    if (bar.undated) lines.push("Aucune date : placée d'après ses proches");
    if (bar.places > 1) lines.push(`Implexe : présente à ${bar.places} places de la frise`);
    return lines;
  }

  // Mouvements.

  function pan(dx, dy) {
    view.x += dx;
    view.year -= dy / view.zoom;
    touched = true;
    hideTooltip();
    schedule();
  }

  /** Zoome sur le temps en gardant l'année à la hauteur `at` (pixels de la zone). */
  function zoomBy(factor, at = size().height / 2) {
    if (!layout) return;
    const year = view.year + (at - TOP) / view.zoom;
    // « Tout voir » peut être plus serré que fitZoom() (place de la vue d'ensemble).
    view.zoom = Math.min(MAX_ZOOM, Math.max(Math.min(view.zoom, fitZoom()), view.zoom * factor));
    view.year = year - (at - TOP) / view.zoom;
    touched = true;
    hideTooltip();
    schedule();
  }

  const node = svg.node();
  node.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const unit = event.deltaMode === 1 ? 16 : 1;
      // Molette horizontale, ou Maj + molette : défiler les colonnes.
      if (event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
        pan(-(event.deltaX || event.deltaY) * unit, 0);
        return;
      }
      zoomBy(Math.exp(-event.deltaY * unit * (event.ctrlKey ? 0.01 : 0.002)), event.clientY - size().top);
    },
    { passive: false },
  );

  // Glisser pour se déplacer ; deux doigts pour zoomer. Après un déplacement, le clic
  // qui suit est ignoré.
  const pointers = new Map();
  let moved = 0;
  node.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    if (!pointers.size) moved = 0;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
  });
  node.addEventListener("pointermove", (event) => {
    const last = pointers.get(event.pointerId);
    if (!last) return;
    const next = { x: event.clientX, y: event.clientY };
    const other = [...pointers.entries()].find(([id]) => id !== event.pointerId)?.[1];
    pointers.set(event.pointerId, next);
    moved += Math.abs(next.x - last.x) + Math.abs(next.y - last.y);
    if (other) {
      const distance = (point) => Math.hypot(point.x - other.x, point.y - other.y);
      if (distance(last) > 0) zoomBy(distance(next) / distance(last), (next.y + other.y) / 2 - size().top);
    } else if (moved > 4) {
      if (!node.hasPointerCapture(event.pointerId)) node.setPointerCapture(event.pointerId);
      pan(next.x - last.x, next.y - last.y);
    }
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    node.addEventListener(type, (event) => pointers.delete(event.pointerId));
  }
  node.addEventListener(
    "click",
    (event) => {
      if (moved > 4) event.stopPropagation();
    },
    true,
  );
  svg.on("click", () => onBackground());
  node.addEventListener("keydown", (event) => {
    const actions = {
      ArrowUp: () => pan(0, PAN_STEP),
      ArrowDown: () => pan(0, -PAN_STEP),
      ArrowLeft: () => pan(PAN_STEP, 0),
      ArrowRight: () => pan(-PAN_STEP, 0),
      "+": () => zoomBy(ZOOM_STEP),
      "-": () => zoomBy(1 / ZOOM_STEP),
    };
    if (!actions[event.key] || event.ctrlKey || event.metaKey || event.altKey) return;
    event.preventDefault();
    actions[event.key]();
  });

  /**
   * Vue de départ : toute la période, colonnes à leur taille, à gauche si elles tiennent
   * à l'écran ; sinon à droite, sur la personne centrale.
   */
  function home() {
    if (!layout) return;
    measure();
    const { width, height } = freeArea();
    // Les blocs peu hauts se contournent en hauteur, les autres en largeur.
    const low = blocks.filter(isLow);
    const tall = blocks.filter((block) => !isLow(block));
    const head = Math.max(TOP, ...low.filter((b) => b.y < height / 2).map((b) => b.y + b.height + 4));
    const foot = Math.max(TOP, ...low.filter((b) => b.y >= height / 2 && b.y < height).map((b) => height - b.y + 4));
    margin = head;
    view.columns = 1;
    view.zoom = Math.max(2, (height - head - foot) / Math.max(1, layout.maxYear - layout.minYear));
    view.year = layout.minYear - (head - TOP) / view.zoom;
    const room = width - AXIS;
    // Trop large : la personne centrale (et ses deux colonnes suivantes) contre le bord
    // droit. Elle et ses parents ne passent pas sous un bloc.
    const last = Math.min(layout.columns, layout.rootColumn + 3);
    const near = layout.bars.filter((bar) => bar.column >= layout.rootColumn - 2 && bar.column <= layout.rootColumn);
    view.x = Math.max(
      Math.min(clearing(layout.bars, tall), room - 8 - columnX(last)),
      near.length ? clearing(near, tall) : 8 - columnX(layout.rootColumn),
    );
    // Sur un écran étroit, la personne centrale passe avant : elle reste à l'écran.
    view.x = Math.min(view.x, room - columnX(layout.rootColumn + 1));
    schedule();
  }

  /**
   * Toute la frise entre les marges `head` et `foot`, sur `room` en largeur (axe exclu) ;
   * `among` : les blocs à contourner par la droite.
   */
  function fitIn(room, height, head, foot, among) {
    margin = head;
    view.zoom = Math.max(0.2, (height - head - foot) / Math.max(1, layout.maxYear - layout.minYear));
    view.year = layout.minYear - (head - TOP) / view.zoom;
    view.columns = Math.min(1, squeeze(layout.bars, 0, layout.columns, room, among));
    // Fenêtre trop étroite pour éviter les blocs, ou pour garder la marge de gauche à côté
    // de la dernière barre (colonnes déjà au plus serré) : tout voir passe avant.
    const x = Math.max(8, Math.min(clearing(layout.bars, among), room - 8 - columnX(layout.columns)));
    view.x = Math.max(0, Math.min(x, room - columnX(layout.columns - 1) - BAR - 12));
  }

  /** Vrai si une barre passe sous un des blocs. */
  function hides() {
    return layout.bars.some((bar) =>
      blocks.some((block) =>
        overlaps(block, {
          x: AXIS + view.x + columnX(bar.column),
          y: TOP + (bar.top - view.year) * view.zoom,
          width: BAR + 12,
          height: (bar.bottom - bar.top) * view.zoom,
        }),
      ),
    );
  }

  /**
   * Toute la frise : la période entière et, s'il le faut, des colonnes resserrées. Deux
   * façons d'éviter les blocs : passer à leur droite, ou entre ceux du haut et ceux du bas.
   * Sans barre cachée, celle qui laisse la frise la plus grande l'emporte.
   */
  function fit() {
    if (!layout) return;
    measure();
    const { width, height } = freeArea();
    const head = Math.max(TOP, ...blocks.filter((b) => b.y < height / 2).map((b) => b.y + b.height + 4));
    const foot = Math.max(TOP, ...blocks.filter((b) => b.y >= height / 2 && b.y < height).map((b) => height - b.y + 4));
    const ways = [[width - AXIS, height, TOP, TOP, blocks]];
    if (height - head - foot > height / 2) ways.push([width - AXIS, height, head, foot, []]);
    const score = (way) => {
      fitIn(...way);
      return (hides() ? 0 : 1e6) + view.zoom * view.columns;
    };
    const scores = ways.map(score);
    fitIn(...ways[scores.indexOf(Math.max(...scores))]);
    touched = true;
    schedule();
  }

  /** Montre la période de l'année `from` à l'année `to`. */
  function showPeriod(from, to) {
    if (!layout || !(to > from)) return;
    margin = TOP;
    view.zoom = Math.min(MAX_ZOOM, (freeArea().height - 2 * TOP) / (to - from));
    view.year = from;
    touched = true;
    schedule();
  }

  /** Amène une barre dans la zone, sans changer le zoom. */
  function reveal(bar) {
    measure();
    const { width, height } = freeArea();
    const visible = height / view.zoom;
    if (bar.top > view.year + visible * 0.9 || bar.bottom < view.year) view.year = bar.top - visible * 0.1;
    const room = width - AXIS;
    const left = view.x + columnX(bar.column);
    const hidden = inset(bar) > 8 && left < inset(bar);
    if (hidden || left < 0 || left + COLUMN * view.columns > room) {
      view.x = Math.max(inset(bar), 8 + room / 3) - columnX(bar.column);
    }
    touched = true;
  }

  /** Déplace le dessin juste assez pour que le panneau ne cache pas la personne choisie. */
  /**
   * De combien décaler la vue pour que le bloc du bas ne cache pas la barre choisie (de
   * `left` à `right`, à partir de `top`) : [vers la droite] s'il reste de la place à côté
   * du bloc, sinon [_, vers le haut]. Rien tant que son début se lit au-dessus du bloc.
   */
  function besideDock(left, right, top, height, free) {
    const dock = overview.rect();
    if (!dock) return [0, 0];
    const box = size();
    const block = { left: dock.left - box.left, right: dock.right - box.left, top: dock.top - box.top };
    const under =
      left < block.right && right > block.left && top + height > block.top &&
      top < size().height && block.top - Math.max(top, TOP) < 40;
    if (!under) return [0, 0];
    const aside = block.right + 4 - left;
    return left + aside < free.width - 40 ? [aside, 0] : [0, top - (block.top - 40)];
  }

  function uncover() {
    const bar = layout?.bars.find((candidate) => candidate.person.id === selected && !candidate.repeat);
    if (!bar) return;
    const area = size();
    const free = freeArea();
    const left = AXIS + view.x + columnX(bar.column);
    const right = left + COLUMN * view.columns;
    const top = TOP + (bar.top - view.year) * view.zoom;
    // Seulement ce que le panneau couvre : une barre hors champ ailleurs y reste.
    const dx = free.width < area.width && left < area.width && right > free.width ? right - free.width : 0;
    const dy = free.height < area.height && top < area.height && top > free.height - 40 ? top - (free.height - 40) : 0;
    const [ex, ey] = besideDock(left - dx, right - dx, top - dy, (bar.bottom - bar.top) * view.zoom, free);
    if (!dx && !dy && !ex && !ey) return;
    view.x += ex - dx;
    view.year += (dy + ey) / view.zoom;
    touched = true;
    schedule();
  }

  // Tant qu'on n'a pas touché au dessin, il est réajusté quand la zone change de taille.
  const observer = new ResizeObserver(() => {
    if (!layout) return;
    drawnScale = "";
    if (touched) schedule();
    else home();
  });
  observer.observe(container);
  // La boîte des réglages change de hauteur : la place libre avec elle.
  if (controls) observer.observe(controls);

  /** Dessine une disposition (résultat de layoutTimeline). */
  function render(next) {
    clearTimeout(uncovering);
    hideTooltip();
    layout = next;
    touched = false;
    drawnScale = "";
    path = null;
    linkLayer.selectAll("*").remove();
    pathLayer.selectAll("*").remove();
    barLayer.selectAll("*").remove();
    createBars();
    overview.setContent(overviewMarks);
    const count = new Set(layout.bars.map((bar) => bar.person.id)).size;
    svg.attr(
      "aria-label",
      `Frise chronologique : ${count} personne${count > 1 ? "s" : ""}. Flèches pour se déplacer, plus et moins pour zoomer.`,
    );
    home();
    update();
    select(selected);
  }

  function select(personId) {
    if (personId !== selected) {
      clearTimeout(uncovering);
      // Après le délai d'un double-clic : le dessin ne bouge pas sous le pointeur.
      if (personId !== null) uncovering = setTimeout(uncover, 500);
    }
    selected = personId;
    barSelection.select("[data-selection]").classed("hidden", (bar) => bar.person.id !== personId);
    barSelection.attr("aria-pressed", (bar) => String(bar.person.id === personId));
  }

  function focusPerson(personId) {
    barSelection.filter((bar) => bar.person.id === personId && !bar.repeat).node()?.focus();
  }

  return {
    render,
    home: () => {
      touched = true;
      home();
    },
    showPeriod,
    select,
    focusPerson,
    showPath,
    showPerson,
  };
}
