// Ce que les affichages dessinent pareil : couleurs et symbole selon le sexe, traits des
// filiations, mise en évidence d'un chemin de parenté.
//
// Les couleurs viennent du thème (bloc @theme de static/src/app.css) par les classes
// Tailwind qui en découlent : aucune couleur en dur ici. Tailwind lit ce fichier (@source
// dans app.css) : les classes doivent y être écrites en entier.

// D3 v7, copie locale (static/vendor/d3/, voir le README) : le bundle UMD définit
// `globalThis.d3` quand on l'importe.
import "../../vendor/d3/d3.min.js";

const d3 = globalThis.d3;

// Par sexe (U : inconnu ou autre). Le symbole seul suffit à les distinguer, sans couleur.
// `card` : surface claire et son bord ; `fill`, `stroke`, `stop` : couleur pleine d'une
// surface, d'un trait, d'un dégradé ; `color` : son nom dans le thème, pour le canvas de la
// vue d'ensemble.
export const SEX_STYLES = {
  M: {
    symbol: d3.symbolSquare,
    card: "fill-male-container stroke-male",
    fill: "fill-male",
    stroke: "stroke-male",
    stop: "[stop-color:var(--color-male)]",
    color: "--color-male",
  },
  F: {
    symbol: d3.symbolCircle,
    card: "fill-female-container stroke-female",
    fill: "fill-female",
    stroke: "stroke-female",
    stop: "[stop-color:var(--color-female)]",
    color: "--color-female",
  },
  U: {
    symbol: d3.symbolDiamond,
    card: "fill-surface-container-high stroke-outline",
    fill: "fill-outline",
    stroke: "stroke-outline",
    stop: "[stop-color:var(--color-outline)]",
    color: "--color-outline",
  },
};

/** Clé de SEX_STYLES d'une personne. */
export function sexKey(person) {
  return person.sex in SEX_STYLES ? person.sex : "U";
}

export function sexStyle(person) {
  return SEX_STYLES[sexKey(person)];
}

/** Nom de la couleur pleine d'une personne dans le thème (« --color-male »…). */
export function sexColor(person) {
  return sexStyle(person).color;
}

/**
 * Pointillés du trait d'une filiation (stroke-dasharray) selon sa nature : plein
 * (biologique), tirets (adoptive, d'accueil, autre), points (inconnue : lien incertain).
 */
export function filiationDash(kind) {
  if (kind === "biological") return null;
  return kind === "unknown" ? "2 3" : "6 4";
}

// Chemin de parenté : ses traits en couleur, le reste atténué.
export const ON_PATH = "stroke-primary!";
export const DIMMED = "opacity-15";
