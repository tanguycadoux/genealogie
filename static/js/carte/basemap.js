// Le fond commun aux pages de la carte (lieux et migrations) : une carte Leaflet posée
// sur les tuiles d'OpenStreetMap, sans les boutons de zoom de Leaflet (chaque page a les
// siens, dans sa boîte de commandes).

import "../../vendor/leaflet/leaflet.js";

const L = globalThis.L;

// Vue sans aucun lieu : la France métropolitaine.
export const DEFAULT_CENTER = [46.6, 2.4];
export const DEFAULT_ZOOM = 5;
// Zoom au plus à l'ouverture (un seul lieu, ou des lieux très proches).
export const FIT_MAX_ZOOM = 11;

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
