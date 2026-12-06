// Accès à l'API JSON (/api/v1/), commun à tous les affichages.
//
// Module partagé : il n'importe aucun affichage (vérifié par
// apps/core/tests/test_js_architecture.py).

/** Erreur de l'API ou du réseau, avec un message en français prêt à afficher. */
export class ApiError extends Error {
  constructor(message, status = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * Lit une réponse JSON de l'API. `params` : paramètres de la requête (les valeurs
 * null, undefined ou vides sont omises). `signal` : pour annuler une requête devenue
 * inutile (AbortController). Lève une ApiError dont le message vient de l'API (champ
 * `detail`, en français) quand elle en donne un.
 */
export async function getJSON(url, params = {}, { signal } = {}) {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") query.set(name, value);
  }
  const full = query.size ? `${url}?${query}` : url;

  let response;
  try {
    response = await fetch(full, { headers: { Accept: "application/json" }, signal });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("Le serveur ne répond pas. Vérifiez qu'il est lancé, puis réessayez.");
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    // Réponse qui n'est pas du JSON : message générique ci-dessous.
  }
  if (!response.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : null;
    throw new ApiError(detail || `Erreur du serveur (${response.status}).`, response.status);
  }
  if (body === null) throw new ApiError("Réponse illisible du serveur.", response.status);
  return body;
}

/** Remplace `{id}` dans un gabarit d'URL fourni par la page : « /personnes/{id}/ ». */
export function urlFor(template, id) {
  return template.replace("{id}", encodeURIComponent(id));
}

/**
 * Envoie une écriture à l'API (PUT, DELETE…) : `body` en JSON s'il est donné, jeton
 * CSRF de la page dans l'en-tête X-CSRFToken. `keepalive` : la requête survit à la
 * fermeture de la page (corps de 64 Kio au plus). Renvoie la réponse JSON (null si elle
 * est vide) ; lève une ApiError en français comme getJSON.
 */
export async function sendJSON(url, { method, body, csrfToken, keepalive = false }) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (csrfToken) headers["X-CSRFToken"] = csrfToken;

  let response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
      keepalive,
    });
  } catch {
    throw new ApiError("Le serveur ne répond pas. Vérifiez qu'il est lancé, puis réessayez.");
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    // Réponse vide ou qui n'est pas du JSON.
  }
  if (!response.ok) {
    const detail = data && typeof data.detail === "string" ? data.detail : null;
    throw new ApiError(detail || `Erreur du serveur (${response.status}).`, response.status);
  }
  return data;
}
