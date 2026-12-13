// Visible mouse cursor for the recorded demo video. Playwright moves the real mouse, but the recorded page shows no
// cursor, so this script draws an arrow that follows mousemove events and a ring on every click.
// It runs in every page and frame of the recording context (context.addInitScript).
(() => {
  if (window.__demoCursor) return;
  window.__demoCursor = true;

  const install = () => {
    const cursor = document.createElement("div");
    cursor.setAttribute("aria-hidden", "true");
    cursor.style.cssText = [
      "position:fixed", "left:0", "top:0", "width:28px", "height:28px", "z-index:2147483647",
      "pointer-events:none", "transform:translate(-100px,-100px)", "transition:transform 40ms linear",
    ].join(";");
    // An arrow like the system cursor: white with a dark outline, readable on light and dark pages.
    cursor.innerHTML =
      '<svg width="28" height="28" viewBox="0 0 28 28"><path d="M4 2 L4 22 L9.5 17 L13 25 L16.5 23.5 L13 15.8 L20.5 15.8 Z" ' +
      'fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.documentElement.appendChild(cursor);

    let x = -100;
    let y = -100;
    window.addEventListener("mousemove", (event) => {
      // A page that rewrites the whole document removes the cursor, so it is added again when it is missing.
      if (!cursor.isConnected) document.documentElement.appendChild(cursor);
      x = event.clientX;
      y = event.clientY;
      cursor.style.transform = `translate(${x - 4}px, ${y - 2}px)`;
    }, true);

    // A short ring shows where the user clicked.
    window.addEventListener("mousedown", () => {
      const ring = document.createElement("div");
      ring.style.cssText = [
        "position:fixed", `left:${x - 18}px`, `top:${y - 18}px`, "width:36px", "height:36px", "border-radius:50%",
        "border:3px solid rgba(124,58,237,.85)", "background:rgba(124,58,237,.18)", "z-index:2147483646",
        "pointer-events:none", "transform:scale(.4)", "opacity:1", "transition:transform 380ms ease-out, opacity 380ms ease-out",
      ].join(";");
      document.documentElement.appendChild(ring);
      requestAnimationFrame(() => { ring.style.transform = "scale(1.4)"; ring.style.opacity = "0"; });
      setTimeout(() => ring.remove(), 450);
    }, true);
  };

  if (document.documentElement) install();
  else document.addEventListener("DOMContentLoaded", install);
})();
