"use strict";
// Every price shown here is for display. The server recalculates all of them.

const formatMoney = (value) =>
  "₹" + value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

document.querySelectorAll("[data-add-to-cart]").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    try {
      const result = await postForm(form);
      if (!result) return;
      if (result.ok) {
        const count = document.querySelector("[data-cart-count]");
        if (count) {
          count.textContent = result.count;
          count.hidden = result.count === 0;
        }
      }
      showToast(result.message, result.ok ? "success" : "error");
    } catch {
      showToast("No connection. Please try again.", "error");
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  });
});

// Product page: the quantity limit follows the chosen batch.
document.querySelectorAll("input[name=batch_id][data-max]").forEach((radio) => {
  radio.addEventListener("change", () => {
    const quantity = document.getElementById("quantity");
    if (!quantity) return;
    quantity.max = radio.dataset.max;
    if (Number(quantity.value) > Number(radio.dataset.max)) quantity.value = radio.dataset.max;
  });
});

// Cart: save a new quantity as soon as it changes.
document.querySelectorAll("[data-cart-update]").forEach((form) => {
  form.querySelector("input[name=quantity]").addEventListener("change", () => {
    if (form.reportValidity()) form.requestSubmit();
  });
});

const checkout = document.querySelector("[data-checkout]");
if (checkout) {
  const refresh = () => {
    const chosen = [...checkout.querySelectorAll("[name^=fulfilment_]:checked")];
    const delivering = chosen.some((input) => input.value === "delivery");
    const fee = chosen.reduce((sum, input) => sum + Number(input.dataset.fee), 0);
    const cash = checkout.querySelector("[name=payment_method][value=cash_on_pickup]");
    const sandbox = checkout.querySelector("[name=payment_method][value=sandbox]");

    cash.disabled = delivering;
    if (delivering) sandbox.checked = true;
    checkout.querySelector("[data-delivery]").hidden = !delivering;
    checkout.querySelector("#delivery_address").required = delivering;
    checkout.querySelector("[data-sandbox]").hidden = !sandbox.checked;
    checkout.querySelector("[data-fee-total]").textContent = formatMoney(fee);
    checkout.querySelector("[data-grand-total]").textContent =
      formatMoney(Number(checkout.dataset.subtotal) + fee);
  };
  checkout.addEventListener("change", refresh);
  refresh();
}
