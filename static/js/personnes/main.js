// Tableau des personnes : place chaque menu de filtres sous son bouton, et n'envoie que
// les filtres remplis, pour une adresse lisible. Sans JavaScript, les menus s'ouvrent au
// centre de la page et les filtres fonctionnent de même.

const form = document.querySelector("[data-people]");
const MARGIN = 8;

function place(menu) {
  const button = form.querySelector(`[popovertarget="${menu.id}"]`);
  const box = button.getBoundingClientRect();
  const width = menu.offsetWidth;
  const left = Math.min(box.left, document.documentElement.clientWidth - width - MARGIN);
  const top = box.bottom + 4;
  Object.assign(menu.style, {
    margin: "0",
    left: `${Math.max(MARGIN, left)}px`,
    top: `${top}px`,
    maxHeight: `${Math.max(160, window.innerHeight - top - MARGIN)}px`,
  });
}

if (form) {
  const menus = [...form.querySelectorAll("[popover]")];
  for (const menu of menus) {
    menu.addEventListener("toggle", (event) => {
      if (event.newState === "open") place(menu);
    });
  }
  const follow = () => {
    for (const menu of menus) if (menu.matches(":popover-open")) place(menu);
  };
  window.addEventListener("resize", follow);
  window.addEventListener("scroll", follow, { capture: true, passive: true });

  // Un champ désactivé n'est pas envoyé ; il est réactivé au retour sur la page.
  form.addEventListener("submit", () => {
    for (const field of form.querySelectorAll("input, select")) field.disabled = !field.value;
  });
  window.addEventListener("pageshow", () => {
    for (const field of form.querySelectorAll("input, select")) field.disabled = false;
  });
}
