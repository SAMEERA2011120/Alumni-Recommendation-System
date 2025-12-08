// Scroll smoothly to app section when user clicks "Enter Portal"
document.addEventListener("DOMContentLoaded", () => {
  const btn = document.getElementById("enterPortalBtn");
  const target = document.getElementById("app-section");

  if (btn && target) {
    btn.addEventListener("click", () => {
      target.scrollIntoView({ behavior: "smooth" });
    });
  }
});
