// Dessin de la carte avec Leaflet : fond OpenStreetMap, un marqueur par lieu (avec son
// nombre d'événements), les marqueurs proches réunis en un groupe qui porte leur total.
// Les marqueurs sont des éléments HTML aux couleurs du thème (ni images ni styles de
// Leaflet pour eux).

import { ROOMY } from "../shared/box.js";
import "../../vendor/leaflet/leaflet.js";
import "../../vendor/leaflet.markercluster/leaflet.markercluster.js";
import { createBasemap, createOverview, DEFAULT_CENTER, DEFAULT_ZOOM, FIT_MAX_ZOOM, mapPoint } from "./basemap.js";

const L = globalThis.L;

const MARKER_CLASS =
  "flex size-full items-center justify-center rounded-full border-2 text-sm font-medium shadow-md";
const PLACE_CLASS = "border-on-primary bg-primary text-on-primary";
// Position approchée (lieu englobant) : marqueur clair à bord en tirets.
const APPROXIMATE_CLASS = "border-dashed border-primary bg-primary-container text-on-primary-container";
const CLUSTER_CLASS = "border-primary bg-surface text-primary ring-4 ring-primary/30";
const SELECTED_CLASS = ["outline-3", "outline-offset-2", "outline-on-surface"];

function icon(text, classes, size) {
  const element = document.createElement("span");
  element.className = `${MARKER_CLASS} ${classes}`;
  element.textContent = text;
  return L.divIcon({ html: element, className: "rounded-full", iconSize: [size, size] });
}

/** « Brest : 3 événements » (nom lu par les lecteurs d'écran et info-bulle). */
function label(place, count) {
  return `${place.name} : ${count} événement${count > 1 ? "s" : ""}`;
}

/**
 * Crée la carte dans `container`. `tiles` : gabarit de l'URL des tuiles. Rappels :
 * `onSelect(placeId)`, `onBackground()`, `onTilesError()` (fond indisponible, hors ligne
 * par exemple : les marqueurs restent).
 */
export function createView(container, { tiles, minimap, onSelect, onBackground, onTilesError }) {
  const map = createBasemap(container, { tiles, onBackground, onTilesError });
  const overview = createOverview(map, { minimap, onFit: () => fit(onFitPanel) });
  /** Marges des cadrages, pour que les lieux ne passent pas sous les commandes. */
  const padding = () => ({
    // La boîte, à gauche, quand elle reste ouverte ; repliée, seul son bouton est en haut.
    paddingTopLeft: window.matchMedia(ROOMY).matches ? [360, 40] : [40, 64],
    paddingBottomRight: [40, 64],
  });
  const cluster = L.markerClusterGroup({
    maxClusterRadius: 48,
    showCoverageOnHover: false,
    iconCreateFunction(group) {
      const total = group.getAllChildMarkers().reduce((sum, m) => sum + m.options.count, 0);
      return icon(String(total), CLUSTER_CLASS, 44);
    },
  }).addTo(map);

  let markers = new Map();
  let selected = null;
  // Le panneau à côté duquel « Tout voir » cadre (celui du dernier dessin).
  let onFitPanel = null;

  function highlight() {
    for (const [id, marker] of markers) {
      const element = marker.getElement()?.firstElementChild;
      element?.classList.toggle(SELECTED_CLASS[0], id === selected);
      element?.classList.toggle(SELECTED_CLASS[1], id === selected);
      element?.classList.toggle(SELECTED_CLASS[2], id === selected);
    }
  }
  // Les marqueurs sont recréés par le regroupement : la sélection est réappliquée.
  cluster.on("animationend", highlight);
  map.on("zoomend moveend", highlight);

  /** La marge, élargie de ce que `panel` (à droite ou en bas) couvre de la carte. */
  function paddingBeside(panel) {
    const { paddingTopLeft, paddingBottomRight } = padding();
    let [right, bottom] = paddingBottomRight;
    if (panel && !panel.hidden) {
      const area = container.getBoundingClientRect();
      const cover = panel.getBoundingClientRect();
      if (cover.width < area.width / 2) right = Math.max(right, area.right - cover.left + 40);
      else bottom = Math.max(bottom, area.bottom - cover.top + 40);
    }
    return overview.padding({ paddingTopLeft, paddingBottomRight: [right, bottom] });
  }

  /** Cadre la carte sur les marqueurs `list`, à côté de `panel` s'il est ouvert. */
  function frame(list, panel) {
    const bounds = L.latLngBounds(list.map((m) => m.getLatLng()));
    map.fitBounds(bounds, { ...paddingBeside(panel), maxZoom: FIT_MAX_ZOOM });
  }

  /**
   * Remplace les marqueurs et cadre la carte sur eux, à côté de `panel` s'il est ouvert.
   * `places` : voir places.js.
   */
  function render(places, panel) {
    cluster.clearLayers();
    markers = new Map();
    for (const { place, events } of places) {
      const approximate = events.every((event) => event.approximate);
      const marker = L.marker([place.latitude, place.longitude], {
        icon: icon(String(events.length), approximate ? APPROXIMATE_CLASS : PLACE_CLASS, 34),
        alt: label(place, events.length),
        count: events.length,
      });
      // Un élément, pas une chaîne : le nom d'un lieu n'est jamais lu comme du HTML.
      const tooltip = document.createElement("span");
      tooltip.textContent = label(place, events.length);
      marker.bindTooltip(tooltip, { direction: "top", offset: [0, -16] });
      marker.on("click", () => onSelect(place.id));
      // Au clavier : Leaflet ne fait pas un clic d'« Entrée » sur un marqueur.
      marker.on("keydown", ({ originalEvent }) => {
        if (originalEvent.key === "Enter") onSelect(place.id);
      });
      marker.on("add", () => {
        marker.getElement()?.setAttribute("aria-label", label(place, events.length));
        highlight();
      });
      markers.set(place.id, marker);
    }
    cluster.addLayers([...markers.values()]);
    onFitPanel = panel;
    overview.setContent(
      [...markers.values()].map((marker) => ({ ...mapPoint(map, marker.getLatLng()), color: "--color-primary", min: 5 })),
    );
    fit(panel);
  }

  function fit(panel) {
    map.invalidateSize();
    if (markers.size) {
      frame([...markers.values()], panel);
    } else {
      map.setView(DEFAULT_CENTER, DEFAULT_ZOOM);
    }
  }

  /** Met en évidence le lieu `placeId` (null : aucun). */
  function select(placeId) {
    selected = placeId;
    highlight();
  }

  /** Rend visible le marqueur du lieu (zoome hors de son groupe au besoin). */
  function reveal(placeId) {
    const marker = markers.get(placeId);
    if (marker) cluster.zoomToShowLayer(marker, highlight);
  }

  /**
   * Après l'ouverture du panneau `panel`, posé sur la carte à droite ou en bas : le lieu
   * reste visible, à côté de lui.
   */
  function keepVisible(placeId, panel) {
    const marker = markers.get(placeId);
    if (!marker || !panel) return;
    map.panInside(marker.getLatLng(), paddingBeside(panel));
  }

  /** Cadre la carte sur les lieux `placeIds` (ceux d'une personne). */
  function focusPlaces(placeIds, panel) {
    const list = placeIds.map((id) => markers.get(id)).filter(Boolean);
    if (list.length) frame(list, panel);
  }

  return { render, select, reveal, keepVisible, focusPlaces };
}
