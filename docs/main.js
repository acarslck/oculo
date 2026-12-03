const navToggle = document.querySelector(".nav-toggle");
const navLinks = document.getElementById("nav-links");

if (navToggle && navLinks) {
  navToggle.addEventListener("click", () => {
    const isOpen = navLinks.classList.toggle("open");
    navToggle.setAttribute("aria-expanded", String(isOpen));
  });

  navLinks.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      navLinks.classList.remove("open");
      navToggle.setAttribute("aria-expanded", "false");
    });
  });
}

const hudCard = document.getElementById("hud-preview");
const hudSvg = document.getElementById("hud-svg");
const irisGroup = document.getElementById("hud-iris-group");
const yawEl = document.getElementById("hud-yaw");
const pitchEl = document.getElementById("hud-pitch");
const rollEl = document.getElementById("hud-roll");

const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

if (hudCard && hudSvg && irisGroup && yawEl && pitchEl && rollEl && !prefersReducedMotion) {
  const formatDeg = (val) => `${val > 0 ? "+" : ""}${val.toFixed(1)}°`;

  const resetHud = () => {
    hudSvg.style.transform = "translate3d(0, 0, 0) rotate(0deg)";
    irisGroup.style.transform = "translate3d(0, 0, 0)";
    yawEl.textContent = "+0.0°";
    pitchEl.textContent = "+0.0°";
    rollEl.textContent = "0.0°";
  };

  hudCard.addEventListener("pointermove", (event) => {
    const rect = hudCard.getBoundingClientRect();
    const nx = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    const ny = ((event.clientY - rect.top) / rect.height) * 2 - 1;

    const clampedX = Math.max(-1, Math.min(1, nx));
    const clampedY = Math.max(-1, Math.min(1, ny));

    const yaw = clampedX * 24;
    const pitch = -clampedY * 14;
    const roll = clampedX * 3.5;

    hudSvg.style.transform = `translate3d(${(clampedX * 6).toFixed(1)}px, ${(clampedY * 4).toFixed(1)}px, 0) rotate(${(clampedX * 2.2).toFixed(2)}deg)`;
    irisGroup.style.transform = `translate3d(${(clampedX * 7.5).toFixed(1)}px, ${(clampedY * 4.5).toFixed(1)}px, 0)`;

    yawEl.textContent = formatDeg(yaw);
    pitchEl.textContent = formatDeg(pitch);
    rollEl.textContent = `${roll >= 0 ? "+" : ""}${roll.toFixed(1)}°`;
  });

  hudCard.addEventListener("pointerleave", resetHud);
}
