"use strict";

// Batch form: ask the server's discount engine for today's price.
const batchForm = document.querySelector("[data-batch-form]");
if (batchForm) {
  const output = document.querySelector("[data-preview-text]");
  let latest = 0;
  const refresh = async () => {
    const date = batchForm.elements.expiry_date.value;
    const price = batchForm.elements.original_price.value;
    if (!date || !price) return;
    const request = ++latest;
    const query = new URLSearchParams({ expiry_date: date, original_price: price });
    try {
      const response = await fetch(`${batchForm.dataset.previewUrl}?${query}`);
      const result = await response.json();
      if (request !== latest) return; // a newer answer is on its way
      if (!result.ok) {
        output.textContent = "Enter a valid date and price.";
      } else if (result.expired) {
        output.textContent = "This date has been reached, so the batch cannot be sold.";
      } else {
        const strong = document.createElement("strong");
        strong.textContent = `₹${result.final_price}`;
        const days = `${result.days_left} day${result.days_left === 1 ? "" : "s"} left`;
        const blocked = result.days_left < Number(batchForm.dataset.minDays);
        output.replaceChildren(strong, blocked
          ? `${days}. Below this product's safety margin, so it will not go on sale.`
          : `${days}, so ${result.percent}% off ₹${result.original_price}. The price drops by itself as the date gets closer.`);
      }
    } catch {
      output.textContent = "The price preview is unavailable. You can still save.";
    }
  };
  batchForm.addEventListener("input", refresh);
  refresh();
}

// Chart tooltips.
const tip = document.createElement("div");
tip.className = "tip";
tip.hidden = true;
document.body.append(tip);
document.querySelectorAll("[data-tip]").forEach((mark) => {
  mark.addEventListener("pointermove", (event) => {
    tip.textContent = mark.dataset.tip;
    tip.hidden = false;
    const left = Math.min(event.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    tip.style.left = `${left}px`;
    tip.style.top = `${event.clientY - 38}px`;
  });
  mark.addEventListener("pointerleave", () => { tip.hidden = true; });
});
