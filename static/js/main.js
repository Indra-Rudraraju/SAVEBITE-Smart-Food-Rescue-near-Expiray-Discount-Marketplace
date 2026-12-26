"use strict";

// Toasts -------------------------------------------------------------------
const toasts = document.querySelector("[data-toasts]");

function armToast(toast) {
  toast.querySelector("button").addEventListener("click", () => toast.remove());
  // Errors stay until dismissed, so there is time to read them.
  if (!toast.classList.contains("toast-error")) setTimeout(() => toast.remove(), 6000);
}

function showToast(message, kind = "info") {
  const toast = document.createElement("div");
  toast.className = `toast toast-${kind}`;
  toast.append(message);
  const close = document.createElement("button");
  close.type = "button";
  close.setAttribute("aria-label", "Dismiss");
  close.textContent = "×";
  toast.append(close);
  toasts.append(toast);
  armToast(toast);
}
toasts.querySelectorAll(".toast").forEach(armToast);

// Send a form with fetch. Used by cart.js and the wishlist hearts.
async function postForm(form) {
  const response = await fetch(form.action, {
    method: "POST",
    body: new FormData(form),
    headers: { "X-Requested-With": "fetch" },
  });
  if (response.redirected) { // signed out: go through the login page
    window.location.assign(response.url);
    return null;
  }
  const isJson = (response.headers.get("Content-Type") || "").includes("json");
  return isJson ? response.json() : { ok: false, message: "That did not work. Please try again." };
}

// Navigation ---------------------------------------------------------------
const menuButton = document.querySelector(".menu-button");
const nav = document.getElementById("site-nav");
menuButton.addEventListener("click", () => {
  const open = nav.classList.toggle("open");
  menuButton.setAttribute("aria-expanded", String(open));
});

const filters = document.querySelector("[data-filters]");
if (filters && window.matchMedia("(max-width: 860px)").matches) filters.open = false;

// Confirmation dialog and busy buttons --------------------------------------
const dialog = document.querySelector("[data-confirm-dialog]");
let pendingForm = null;
dialog.querySelector("[data-no]").addEventListener("click", () => dialog.close());
dialog.querySelector("[data-yes]").addEventListener("click", () => {
  const form = pendingForm;
  dialog.close();
  form.dataset.confirmed = "yes";
  form.requestSubmit();
});

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.dataset.confirm && form.dataset.confirmed !== "yes") {
    event.preventDefault();
    pendingForm = form;
    dialog.querySelector("p").textContent = form.dataset.confirm;
    dialog.showModal();
    return;
  }
  if (event.defaultPrevented) return;
  if (form.dataset.sending === "yes") { // ignore a second click
    event.preventDefault();
    return;
  }
  form.dataset.sending = "yes";
  const button = event.submitter || form.querySelector("button:not([type=button])");
  if (button) button.setAttribute("aria-busy", "true");
});

// Coming back with the browser's Back button: make forms usable again.
window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[data-sending]").forEach((form) => delete form.dataset.sending);
  document.querySelectorAll("[aria-busy]").forEach((el) => el.removeAttribute("aria-busy"));
});

// Wishlist hearts ----------------------------------------------------------
document.querySelectorAll("[data-wishlist]").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const result = await postForm(form);
      if (!result) return;
      if (result.ok) button.setAttribute("aria-pressed", String(result.saved));
      showToast(result.message, result.ok ? "success" : "error");
    } catch {
      showToast("No connection. Please try again.", "error");
    } finally {
      button.disabled = false;
    }
  });
});

// Location -----------------------------------------------------------------
function locate(button, onFound) {
  if (!button) return;
  button.addEventListener("click", () => {
    if (!navigator.geolocation) {
      showToast("This browser cannot share your location.", "error");
      return;
    }
    button.setAttribute("aria-busy", "true");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => { button.removeAttribute("aria-busy"); onFound(coords); },
      () => {
        button.removeAttribute("aria-busy");
        showToast("We could not get your location. Allow it in your browser, or filter by city.", "error");
      },
      { timeout: 10000 },
    );
  });
}

locate(document.querySelector("[data-near-me]"), (coords) => {
  const url = new URL(window.location.href);
  // About 100 m of precision is plenty for sorting shops.
  url.searchParams.set("lat", coords.latitude.toFixed(3));
  url.searchParams.set("lng", coords.longitude.toFixed(3));
  window.location.assign(url);
});
locate(document.querySelector("[data-fill-location]"), (coords) => {
  document.getElementById("latitude").value = coords.latitude.toFixed(6);
  document.getElementById("longitude").value = coords.longitude.toFixed(6);
});
