// Mise en forme des personnes et des unions du contrat JSON (PersonSummary, Union,
// EventSummary), commune à tous les affichages. Les dates arrivent déjà en français
// (`date.text`, « vers 1850 », « 1er mars 1901 ») : on ne fait que les assembler.
//
// Module partagé : il n'importe aucun affichage.

// Intitulés des événements principaux d'un résumé de personne : `birth` peut être un
// baptême, `death` une inhumation (voir `kind`).
const EVENT_LABELS = {
  birth: "Naissance",
  baptism: "Baptême",
  death: "Décès",
  burial: "Inhumation",
  marriage: "Mariage",
  occupation: "Profession",
  marriage_banns: "Publication des bans",
  marriage_contract: "Contrat de mariage",
  divorce: "Divorce",
  residence: "Résidence",
};

const UNION_LABELS = {
  marriage: "Mariage",
  civil_partnership: "Union civile",
  cohabitation: "Union libre",
};

const SEX_LABELS = {
  M: "Homme",
  F: "Femme",
  X: "Autre",
  U: "Sexe inconnu",
};

const FILIATION_LABELS = {
  biological: "biologique",
  adopted: "adoptive",
  foster: "d'accueil",
  other: "autre",
  unknown: "de nature inconnue",
};

/** Dates de vie : « 1er mars 1850 – vers 1920 », « 1850 – », « – 1920 » ; vide si aucune. */
export function lifeDates(person) {
  const born = person.birth?.date?.text ?? "";
  const died = person.death?.date?.text ?? "";
  if (!born && !died) return "";
  return `${born} – ${died}`.trim();
}

/** Intitulé d'un type d'événement : « Naissance », « Résidence » ; « Événement » si autre. */
export function eventLabel(kind) {
  return EVENT_LABELS[kind] ?? "Événement";
}

/**
 * Une ligne pour un événement (résumé) : « Naissance : 1er mars 1850, Brest » ;
 * null si l'événement est absent. Sans date ni lieu : « Naissance : date inconnue ».
 */
export function eventLine(event) {
  if (!event) return null;
  const label = eventLabel(event.kind);
  const parts = [event.date?.text, event.place?.name].filter(Boolean);
  return `${label} : ${parts.length ? parts.join(", ") : "date inconnue"}`;
}

/** Lignes de description d'une personne : nom, puis naissance et décès connus. */
export function personLines(person) {
  return [person.display_name, eventLine(person.birth), eventLine(person.death)].filter(Boolean);
}

/** Intitulé d'une union : « Mariage », « Union libre »… ; « Union » si autre ou inconnue. */
export function unionLabel(union) {
  return UNION_LABELS[union.kind] ?? "Union";
}

/** Lignes de description d'une union : intitulé, puis date et lieu du mariage s'il est connu. */
export function unionLines(union) {
  return [unionLabel(union), eventLine(union.marriage)].filter(Boolean);
}

/** Nature d'une filiation, en minuscules : « adoptive », « d'accueil »… */
export function filiationLabel(kind) {
  return FILIATION_LABELS[kind] ?? FILIATION_LABELS.unknown;
}

/** Sexe, en toutes lettres : « Homme », « Femme », « Autre », « Sexe inconnu ». */
export function sexLabel(sex) {
  return SEX_LABELS[sex] ?? SEX_LABELS.U;
}

// Qualificatifs abrégés d'une année de vie : « v. 1850 », « av. 1900 », « ap. 1820 ».
const SHORT_QUALIFIERS = {
  about: "v. ",
  estimated: "v. ",
  calculated: "v. ",
  between: "v. ",
  before: "av. ",
  to: "av. ",
  after: "ap. ",
  from: "ap. ",
};

/**
 * Année d'une date, en bref : « 1850 », « v. 1850 », « av. 1900 » ; « ? » pour une date
 * non interprétée ; vide si la date est absente.
 */
export function shortDate(date) {
  if (!date) return "";
  const year = date.interpreted ? date.text.match(/\d{3,4}/)?.[0] : null;
  if (!year) return "?";
  return `${SHORT_QUALIFIERS[date.qualifier] ?? ""}${year}`;
}

/** Années de vie, en bref : « 1850 – 1920 », « v. 1850 – », « – 1920 » ; vide si aucune. */
export function lifeYears(person) {
  const born = shortDate(person.birth?.date);
  const died = shortDate(person.death?.date) || (person.death ? "?" : "");
  if (!born && !died) return "";
  return `${born} – ${died}`.trim();
}

// Nature d'un lien de fratrie (contrat : `sibling` d'une personne de l'arbre), accordée
// au sexe : (masculin, féminin, autre ou inconnu), comme sur la fiche.
const SIBLING_LABELS = {
  full: ["Frère", "Sœur", "Frère ou sœur"],
  half: ["Demi-frère", "Demi-sœur", "Demi-frère ou demi-sœur"],
  adoptive: ["Frère adoptif", "Sœur adoptive", "Frère ou sœur adoptif"],
  uncertain: ["Frère (lien incertain)", "Sœur (lien incertain)", "Frère ou sœur (lien incertain)"],
};

/** « Demi-sœur », « Frère adoptif »… ; null si `kind` est vide ou inconnu. */
export function siblingLabel(kind, sex) {
  const labels = SIBLING_LABELS[kind];
  if (!labels) return null;
  return sex === "M" ? labels[0] : sex === "F" ? labels[1] : labels[2];
}
