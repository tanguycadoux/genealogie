// Enregistrement de la disposition du graphe en réseau (PUT et DELETE sur
// /api/v1/reseau/positions) : un seul plan pour tous les réseaux.
//
// Les positions à écrire s'accumulent et partent ensemble, une requête par lot, un
// moment après la dernière demande (pas une requête par personne ni par image). Les
// écritures passent l'une après l'autre, dans l'ordre : un effacement ne croise jamais
// un enregistrement plus ancien. Un échec n'arrête pas le graphe : les positions
// restent en attente pour la prochaine fois, et `onError` reçoit un message en français.

import { sendJSON, urlFor } from "../shared/api.js";

/** Délai entre la dernière demande et l'envoi (millisecondes). */
const DELAY = 800;
/** Positions au plus par requête (limite de l'API, MAX_POSITIONS). */
const BATCH = 5000;
/** Écart (unités du dessin) en deçà duquel une position calculée n'a pas « bougé ». */
const TOLERANCE = 0.5;

/** Coordonnée arrondie au dixième : assez précis, plus court. */
const round = (value) => Math.round(value * 10) / 10;

/**
 * Crée l'enregistreur. `config` : { positions (URL), positionUrl (gabarit), csrf } ;
 * `isBusy()` : vrai pendant un glisser (l'envoi attend) ; `onError(message)`,
 * `onSaved()` : pour l'état affiché.
 */
export function createSaver(config, { isBusy = () => false, onError, onSaved }) {
  const pending = new Map(); // personne → { person, x, y, pinned }
  let timer = null;
  let chain = Promise.resolve();

  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(flush, DELAY);
  }

  /**
   * Enchaîne une écriture après les précédentes ; les erreurs vont à onError. Renvoie
   * la promesse de cette écriture (rejetée si elle échoue).
   */
  function enqueue(task) {
    const run = chain.then(task);
    chain = run.then(
      () => onSaved?.(),
      (error) => onError?.(`La disposition n'a pas pu être enregistrée : ${error.message}`),
    );
    return run;
  }

  /** Envoie ce qui attend (sauf pendant un glisser). `keepalive` : la page se ferme. */
  function flush({ keepalive = false } = {}) {
    clearTimeout(timer);
    if (!pending.size) return;
    if (isBusy() && !keepalive) {
      schedule();
      return;
    }
    const items = [...pending.values()];
    pending.clear();
    // L'échec est déjà signalé par onError.
    enqueue(async () => {
      for (let start = 0; start < items.length; start += BATCH) {
        const batch = items.slice(start, start + BATCH);
        try {
          await sendJSON(config.positions, {
            method: "PUT",
            body: { positions: batch },
            csrfToken: config.csrf,
            keepalive,
          });
        } catch (error) {
          // Ce qui n'est pas parti attend la prochaine fois (sauf si une demande plus
          // récente l'a remplacé entre-temps).
          for (const item of items.slice(start)) {
            if (!pending.has(item.person)) pending.set(item.person, item);
          }
          throw error;
        }
      }
    }).catch(() => {});
  }

  /** Une personne posée à la main : sa position épinglée. */
  function pin(node) {
    const item = { person: node.person.id, x: round(node.x), y: round(node.y), pinned: true };
    pending.set(item.person, item);
    node.saved = { x: item.x, y: item.y };
    schedule();
  }

  /**
   * La simulation est au repos : les positions calculées des personnes libres qui ont
   * bougé depuis leur dernier enregistrement (les épinglées ne changent pas d'elles-mêmes).
   */
  function settle(nodes) {
    let changed = false;
    for (const node of nodes) {
      if (node.type !== "person" || node.pinned || !Number.isFinite(node.x)) continue;
      const saved = node.saved;
      if (saved && Math.abs(saved.x - node.x) < TOLERANCE && Math.abs(saved.y - node.y) < TOLERANCE) {
        continue;
      }
      const item = { person: node.person.id, x: round(node.x), y: round(node.y), pinned: false };
      pending.set(item.person, item);
      node.saved = { x: item.x, y: item.y };
      changed = true;
    }
    if (changed) schedule();
  }

  /** Oublie la position d'une personne (DELETE) : elle n'est plus épinglée. Promesse
   * rejetée si l'effacement échoue. */
  function release(personId) {
    pending.delete(personId);
    return enqueue(() =>
      sendJSON(urlFor(config.positionUrl, personId), { method: "DELETE", csrfToken: config.csrf }),
    );
  }

  /** Efface toute la disposition (DELETE), après les écritures en cours. Promesse
   * rejetée si l'effacement échoue : ne pas redessiner comme s'il avait réussi. */
  function reset() {
    clearTimeout(timer);
    pending.clear();
    return enqueue(() => sendJSON(config.positions, { method: "DELETE", csrfToken: config.csrf }));
  }

  return { pin, settle, release, reset, flush };
}
