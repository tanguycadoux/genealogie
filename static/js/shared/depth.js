// Curseurs de profondeur (générations, degrés) : ils s'arrêtent à la dernière valeur
// connue, et le cran du haut vaut « tout » (null : rien dans l'adresse).

/** Ce qu'on montre vraiment : le réglage (null : tout), sans dépasser ce qui est connu. */
export function shownDepth(setting, known) {
  return setting === null ? known : Math.min(setting, known);
}

/** Le réglage que désigne le curseur : null au bout de sa course. */
export function depthSetting(input) {
  const value = Number(input.value);
  return value >= Number(input.max) ? null : value;
}

/** Écrit la valeur du curseur à côté de lui ; `all` au bout de sa course. */
export function labelDepth(input, output, all) {
  if (output) output.textContent = depthSetting(input) === null ? all : input.value;
}

/**
 * Règle le curseur sur ce qui est connu (`known`) et sur le réglage (null : tout). S'il n'y
 * a pas de choix à faire (rien au-delà du minimum), il est désactivé.
 */
export function showDepthSlider(input, output, { setting, known, all }) {
  const min = Number(input.min);
  // Le maximum d'abord : la valeur s'y borne.
  input.max = Math.max(known, min);
  input.value = setting === null ? input.max : Math.min(setting, Number(input.max));
  input.disabled = known <= min;
  labelDepth(input, output, all);
}

/** La valeur suit le curseur ; `onChange(réglage)` quand on le lâche. */
export function bindDepthSlider(input, output, all, onChange) {
  input?.addEventListener("input", () => labelDepth(input, output, all));
  input?.addEventListener("change", () => onChange(depthSetting(input)));
}
