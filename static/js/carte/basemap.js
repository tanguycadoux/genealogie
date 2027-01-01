// Le fond commun aux pages de la carte (lieux et migrations) : une carte Leaflet posée
// sur les tuiles d'OpenStreetMap, sans les boutons de zoom de Leaflet : ceux de la vue
// d'ensemble (shared/minimap.js) les remplacent. Son repère est la projection de la carte au
// zoom 0 ; elle ne montre que les lieux et leurs trajets, sans demander de tuiles.

import "../../vendor/leaflet/leaflet.js";
import { createMinimap } from "../shared/minimap.js";
import { capPadding } from "../shared/minimap-geometry.js";

const L = globalThis.L;

// Vue sans aucun lieu : la France métropolitaine.
export const DEFAULT_CENTER = [46.6, 2.4];
export const DEFAULT_ZOOM = 5;
// Zoom au plus à l'ouverture (un seul lieu, ou des lieux très proches).
export const FIT_MAX_ZOOM = 11;

/** Repère de la vue d'ensemble d'un point [latitude, longitude]. */
export function mapPoint(map, latlng) {
  const { x, y } = map.project(latlng, 0);
  return { x, y };
}

/**
 * La vue d'ensemble de la carte. `minimap` : sa boîte ; `onFit()` : « Tout voir ».
 * Renvoie { setContent, padding } ; `padding(marges)` : les marges d'un cadrage, élargies
 * pour que les lieux ne passent pas sous le bloc.
 */
export function createOverview(map, { minimap, onFit }) {
  const container = map.getContainer();
  const overview = createMinimap(minimap, {
    container,
    viewport() {
      const bounds = map.getBounds();
      const { x, y } = mapPoint(map, bounds.getNorthWest());
      const end = mapPoint(map, bounds.getSouthEast());
      return { x, y, width: end.x - x, height: end.y - y };
    },
    centerOn: (x, y) => map.setView(map.unproject([x, y], 0), map.getZoom(), { animate: false }),
    zoomIn: () => map.zoomIn(),
    zoomOut: () => map.zoomOut(),
    fit: () => onFit(),
    // Un seul lieu : environ 150 km autour.
    minSpan: 1,
  });
  map.on("move zoom resize", () => overview.update());

  function padding({ paddingTopLeft, paddingBottomRight }) {
    const [right] = paddingBottomRight;
    let [left, top] = paddingTopLeft;
    let [, bottom] = paddingBottomRight;
    const box = overview.rect();
    if (box) {
      const area = container.getBoundingClientRect();
      // Grand écran : à côté du bloc ; petit écran, trop étroit : au-dessus.
      if (area.width >= 640) left = Math.max(left, box.right - area.left + 8);
      else bottom = Math.max(bottom, area.bottom - box.top + 8);
    }
    // Petite carte, panneau ouvert : les marges laissent toujours de la place aux lieux.
    const size = { width: container.clientWidth, height: container.clientHeight };
    return capPadding(size, { paddingTopLeft: [left, top], paddingBottomRight: [right, bottom] });
  }

  return { setContent: overview.setContent, padding };
}

/**
 * Crée la carte dans `container`. `tiles` : gabarit de l'URL des tuiles. Rappels :
 * `onBackground()`, `onTilesError()` (fond indisponible, hors ligne par exemple).
 */
export function createBasemap(container, { tiles, onBackground, onTilesError }) {
  const map = L.map(container, {
    center: DEFAULT_CENTER,
    zoom: DEFAULT_ZOOM,
    zoomControl: false,
  });
  const layer = L.tileLayer(tiles, {
    maxZoom: 19,
    attribution:
      '© les contributeurs d\'<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    // Les règles d'usage des tuiles demandent un « Referer » ; Django n'en envoie pas à
    // un autre site par défaut. Seule l'origine (http://127.0.0.1:8000/) est envoyée,
    // pas l'adresse de la page, qui désigne une personne.
    referrerPolicy: "strict-origin-when-cross-origin",
  }).addTo(map);
  layer.once("tileerror", () => onTilesError());
  map.on("click", () => onBackground());
  // La carte prend la hauteur que lui laisse le texte au-dessus, qui change : Leaflet ne
  // suit seul que la taille de la fenêtre.
  new ResizeObserver(() => map.invalidateSize()).observe(container);
  return map;
}
