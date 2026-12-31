// Le chemin de parenté (#66) rapporté à l'arbre dessiné : ce qu'il faut mettre en
// évidence, et ce que cet arbre n'en montre pas.
//
// Aucune dépendance (ni D3, ni DOM) : une fonction pure.

/**
 * `result` : réponse de l'API du lien de parenté (contrat « Kinship ») ; `layout` :
 * disposition de l'arbre (layoutTree). Renvoie :
 * - `persons` : les personnes par où passe le chemin ;
 * - `around` : les parents communs d'où il redescend : le chemin passe par leur union,
 *   pas par eux ;
 * - `unions` : les unions traversées ;
 * - `filiations` : les filiations traversées (« union-enfant ») ;
 * - `missing` : les personnes du chemin absentes de l'arbre (résumés du contrat), dans
 *   l'ordre du chemin ;
 * - `cut` : vrai si un trait du chemin n'est pas dessiné.
 */
export function treePath(result, layout) {
  const persons = new Set();
  const around = new Set();
  for (const step of result.chain) {
    for (const id of step.persons) (step.persons.length > 1 ? around : persons).add(id);
  }
  const unions = new Set(result.unions.map((union) => union.id));
  const filiations = new Set(result.filiations.map((f) => `${f.union}-${f.child}`));

  const shown = new Set(layout.cards.map((card) => card.person.id));
  const known = new Map(result.persons.map((person) => [person.id, person]));
  const missing = [...new Set(result.chain.flatMap((step) => step.persons))]
    .filter((id) => !shown.has(id))
    .map((id) => known.get(id));

  const children = new Set(layout.childLinks.map((link) => `${link.union}-${link.child}`));
  const partners = new Set(layout.partnerLinks.map((link) => `${link.union}-${link.person}`));
  const cut =
    [...filiations].some((key) => !children.has(key)) ||
    result.unions.some(
      (union) =>
        union.partners.every((id) => persons.has(id)) &&
        !union.partners.every((id) => partners.has(`${union.id}-${id}`)),
    );

  return { persons, around, unions, filiations, missing, cut };
}
