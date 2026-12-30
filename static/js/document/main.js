// Visionneuse d'une image de document : zoom par les boutons, Ctrl + molette (ou pincement
// du pavé tactile), deux doigts sur un écran tactile, et déplacement en glissant.
//
// L'image est agrandie par sa largeur : le déplacement est le défilement ordinaire du
// cadre, qui fonctionne aussi au clavier (flèches).

const MIN_ZOOM = 1; // ajustée à la largeur du cadre
const MAX_ZOOM = 8;
const STEP = 1.4; // un appui sur « Zoomer » ou « Dézoomer »

const viewer = document.querySelector("[data-viewer]");
const stage = viewer?.querySelector('[data-role="stage"]');
const image = viewer?.querySelector('[data-role="image"]');
const controls = viewer?.querySelector('[data-role="zoom"]');

if (stage && image && controls) {
  let zoom = MIN_ZOOM;
  const [zoomIn, zoomOut, fit] = controls.querySelectorAll("button");

  // Zoome en gardant sous (x, y), en coordonnées de la fenêtre, le même point de l'image.
  const setZoom = (value, x, y) => {
    const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, value));
    const box = stage.getBoundingClientRect();
    const left = (x ?? box.left + box.width / 2) - box.left;
    const top = (y ?? box.top + box.height / 2) - box.top;
    const ratio = next / zoom;
    const scroll = [(stage.scrollLeft + left) * ratio - left, (stage.scrollTop + top) * ratio - top];
    zoom = next;
    image.style.width = `${zoom * 100}%`;
    [stage.scrollLeft, stage.scrollTop] = scroll;
    zoomOut.disabled = zoom === MIN_ZOOM;
    zoomIn.disabled = zoom === MAX_ZOOM;
    stage.style.cursor = zoom > MIN_ZOOM ? "grab" : "";
  };

  zoomIn.addEventListener("click", () => setZoom(zoom * STEP));
  zoomOut.addEventListener("click", () => setZoom(zoom / STEP));
  fit.addEventListener("click", () => setZoom(MIN_ZOOM));

  // La molette seule fait défiler ; avec Ctrl (ce qu'envoie aussi le pincement d'un pavé
  // tactile), elle zoome.
  stage.addEventListener(
    "wheel",
    (event) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      setZoom(zoom * Math.exp(-event.deltaY / 200), event.clientX, event.clientY);
    },
    { passive: false },
  );

  // Glisser à la souris. Au doigt, le cadre défile déjà tout seul.
  image.draggable = false;
  stage.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse" || event.button !== 0) return;
    const move = (e) => {
      stage.scrollLeft -= e.movementX;
      stage.scrollTop -= e.movementY;
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
  });

  // Pincement à deux doigts.
  let distance = null;
  stage.style.touchAction = "pan-x pan-y";
  stage.addEventListener(
    "touchmove",
    (event) => {
      if (event.touches.length !== 2) return;
      event.preventDefault();
      const [a, b] = event.touches;
      const next = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
      if (distance) {
        setZoom((zoom * next) / distance, (a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2);
      }
      distance = next;
    },
    { passive: false },
  );
  stage.addEventListener("touchend", () => (distance = null));

  setZoom(MIN_ZOOM);
  controls.hidden = false;
}
