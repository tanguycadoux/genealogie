// Dessin des migrations avec Leaflet : un marqueur par lieu (avec son nombre de
// personnes, jamais regroupé, pour que les trajets y aboutissent) et une flèche courbe
// par couple de lieux, de l'ancien vers le nouveau.

import "../../vendor/leaflet/leaflet.js";
import { createBasemap, DEFAULT_CENTER, DEFAULT_ZOOM, FIT_MAX_ZOOM } from "./basemap.js";

const L = globalThis.L;

const MARKER_CLASS =
  "flex size-full items-center justify-center rounded-full border-2 text-sm font-medium shadow-md";
const PLACE_CLASS = "border-on-primary bg-primary text-on-primary";
// Lieu quitté : plus personne l'année montrée.
const EMPTY_CLASS = "border-primary bg-surface";
const SELECTED_CLASS = ["outline-3", "outline-offset-2", "outline-on-surface"];
/** Noms montrés au plus dans l'info-bulle d'un trajet. */
const TOOLTIP_LINES = 8;
/** Courbure d'un trajet : écart de son milieu, en part de sa longueur. */
const CURVE = 0.15;
/** Celle d'un lien parents → enfants, plus forte : il ne recouvre pas un trajet. */
const BIRTH_CURVE = 0.3;
// En toutes lettres : Tailwind ne génère que les classes qu'il lit.
const ARROW_CLASSES = { primary: "text-primary", tertiary: "text-tertiary", filiation: "text-filiation" };
const PARENTS = { M: "père", F: "mère" };

function plural(count, word) {
  return `${count} ${word}${count > 1 ? "s" : ""}`;
}

function label(place, people) {
  return `${place.name} : ${plural(people, "personne")}`;
}

/** Couleur d'un trajet : la personne choisie, le récent, l'ancien. */
function tone(move, year) {
  if (move.root) return { color: "tertiary", opacity: 1 };
  if (year === null) return { color: "primary", opacity: 0.7 };
  return move.recent ? { color: "primary", opacity: 0.95 } : { color: "primary", opacity: 0.25 };
}

/** Voir basemap.js. `onSelect(placeId)` : clic (ou Entrée) sur un lieu. */
export function createView(container, { tiles, onSelect, onBackground, onTilesError }) {
  const map = createBasemap(container, { tiles, onBackground, onTilesError });
  const lines = L.layerGroup().addTo(map);
  const markers = new Map();
  const markerLayer = L.layerGroup().addTo(map);
  let selected = null;
  let bounds = null;

  const padding = () => ({
    paddingTopLeft: container.clientWidth >= 640 ? [420, 40] : [40, 64],
    paddingBottomRight: [40, 130],
  });

  function highlight() {
    for (const [id, marker] of markers) {
      const element = marker.getElement()?.firstElementChild;
      for (const name of SELECTED_CLASS) element?.classList.toggle(name, id === selected);
    }
  }

  const position = (place) => [place.latitude, place.longitude];

  function tooltip(move, lineOf) {
    const box = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `${move.from.name} → ${move.to.name}`;
    box.append(title);
    const sorted = [...move.list].sort((a, b) => (a.year ?? Infinity) - (b.year ?? Infinity));
    for (const item of sorted.slice(0, TOOLTIP_LINES)) {
      const line = document.createElement("div");
      line.textContent = `${item.year ?? "date inconnue"} · ${lineOf(item)}`;
      box.append(line);
    }
    if (sorted.length > TOOLTIP_LINES) {
      const more = document.createElement("div");
      more.textContent = `et ${plural(sorted.length - TOOLTIP_LINES, "autre")}`;
      box.append(more);
    }
    return box;
  }

  /** Courbe de Bézier du trajet, et la direction en son milieu (projection de la carte). */
  function curve(move, bend = CURVE) {
    const a = map.project(position(move.from), 0);
    const b = map.project(position(move.to), 0);
    const d = b.subtract(a);
    // Toujours du même côté du sens de marche : l'aller et le retour se séparent.
    const control = a.add(b).divideBy(2).add(L.point(-d.y, d.x).multiplyBy(2 * bend));
    const at = (t) =>
      a
        .multiplyBy((1 - t) ** 2)
        .add(control.multiplyBy(2 * t * (1 - t)))
        .add(b.multiplyBy(t ** 2));
    const points = Array.from({ length: 25 }, (_, i) => map.unproject(at(i / 24), 0));
    return { points, middle: map.unproject(at(0.5), 0), angle: Math.atan2(d.y, d.x) };
  }

  function arrow(middle, angle, { color, opacity }) {
    const element = document.createElement("span");
    element.className = `material-symbols-rounded block select-none text-2xl/none ${ARROW_CLASSES[color]}`;
    element.textContent = "arrow_right";
    element.style.transform = `rotate(${angle}rad) scale(1.4)`;
    element.style.opacity = opacity;
    element.setAttribute("aria-hidden", "true");
    const icon = L.divIcon({ html: element, className: "", iconSize: [24, 24] });
    return L.marker(middle, { icon, interactive: false, keyboard: false, zIndexOffset: -1000 });
  }

  /** Lien parents → enfants : en tirets, d'une autre couleur que les trajets. */
  function drawBirth(link, year) {
    const { points, middle, angle } = curve(link, BIRTH_CURVE);
    const opacity = year === null || link.recent || link.root ? 0.9 : 0.25;
    L.polyline(points, { className: "stroke-filiation", opacity, weight: 2, dashArray: "6 6" })
      .bindTooltip(
        tooltip(link, ({ child, parent }) => {
          const role = PARENTS[parent.sex] ?? "parent";
          return `naissance de ${child.display_name} (${role} : ${parent.display_name})`;
        }),
        { sticky: true },
      )
      .on("click", (event) => L.DomEvent.stopPropagation(event))
      .addTo(lines);
    arrow(middle, angle, { color: "filiation", opacity }).addTo(lines);
  }

  /** Dessine `{ places, moves, births }` (voir journeys.js) pour l'année `year` (ou null). */
  function render({ places, moves, births }, year) {
    lines.clearLayers();
    markerLayer.clearLayers();
    markers.clear();
    for (const link of births) drawBirth(link, year);
    // Les trajets mis en évidence sont dessinés en dernier, au-dessus.
    const rank = (move) => (move.root ? 2 : move.recent ? 1 : 0);
    for (const move of [...moves].sort((a, b) => rank(a) - rank(b))) {
      const { points, middle, angle } = curve(move);
      const style = tone(move, year);
      L.polyline(points, {
        className: style.color === "tertiary" ? "stroke-tertiary" : "stroke-primary",
        opacity: style.opacity,
        weight: Math.min(2 + Math.log2(move.list.length) * 2, 10),
      })
        .bindTooltip(tooltip(move, ({ person }) => person.display_name), { sticky: true })
        // Un clic sur un trajet montre son info-bulle, sans fermer le panneau.
        .on("click", (event) => L.DomEvent.stopPropagation(event))
        .addTo(lines);
      arrow(middle, angle, style).addTo(lines);
    }
    for (const { place, people } of places) {
      const element = document.createElement("span");
      element.className = `${MARKER_CLASS} ${people ? PLACE_CLASS : EMPTY_CLASS}`;
      element.textContent = people || "";
      const size = people ? 34 : 14;
      const marker = L.marker(position(place), {
        icon: L.divIcon({ html: element, className: "rounded-full", iconSize: [size, size] }),
        alt: label(place, people),
        zIndexOffset: people,
      });
      const name = document.createElement("span");
      name.textContent = label(place, people);
      marker.bindTooltip(name, { direction: "top", offset: [0, -size / 2] });
      marker.on("click", () => onSelect(place.id));
      marker.on("keydown", ({ originalEvent }) => {
        if (originalEvent.key === "Enter") onSelect(place.id);
      });
      marker.on("add", () => marker.getElement()?.setAttribute("aria-label", label(place, people)));
      markers.set(place.id, marker);
      marker.addTo(markerLayer);
    }
    highlight();
  }

  /** Retient les lieux à cadrer (ceux de toute la période), et cadre la carte sur eux. */
  function frame(places) {
    bounds = places.length ? L.latLngBounds(places.map(({ place }) => position(place))) : null;
    fit();
  }

  function fit() {
    map.invalidateSize();
    if (bounds) map.fitBounds(bounds, { ...padding(), maxZoom: FIT_MAX_ZOOM });
    else map.setView(DEFAULT_CENTER, DEFAULT_ZOOM);
  }

  function select(placeId) {
    selected = placeId;
    highlight();
  }

  return {
    render,
    frame,
    fit,
    select,
    zoomIn: () => map.zoomIn(),
    zoomOut: () => map.zoomOut(),
  };
}
