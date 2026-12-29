// Menus déroulants de l'en-tête (<details data-menu>) : ils s'ouvrent seuls ; ce module
// les ferme par un clic ailleurs, par Échap, ou quand le focus en sort.
//
// Module partagé : il n'importe aucun affichage.

for (const menu of document.querySelectorAll("details[data-menu]")) {
  const close = () => menu.removeAttribute("open");
  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target)) close();
  });
  menu.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !menu.open) return;
    event.stopPropagation();
    close();
    menu.querySelector("summary")?.focus();
  });
  menu.addEventListener("focusout", (event) => {
    if (event.relatedTarget && !menu.contains(event.relatedTarget)) close();
  });
}
