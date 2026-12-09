(function () {
  "use strict";

  /* ---- confirmation dialog: any link with data-confirm-title opens it ---- */
  var dialog = document.getElementById("confirm-dialog");
  if (dialog && typeof dialog.showModal === "function") {
    var form = dialog.querySelector("form");
    var title = dialog.querySelector("[data-dialog-title]");
    var message = dialog.querySelector("[data-dialog-message]");
    var ok = dialog.querySelector("[data-dialog-ok]");
    var cancelBtn = dialog.querySelector("[data-dialog-cancel]");
    document.addEventListener("click", function (e) {
      var link = e.target.closest("[data-confirm-title]");
      if (!link) { return; }
      e.preventDefault();
      title.textContent = link.dataset.confirmTitle;
      message.textContent = link.dataset.confirmMessage || "";
      ok.textContent = link.dataset.confirmLabel || "Confirm";
      cancelBtn.textContent = link.dataset.confirmCancelLabel || "Cancel";
      ok.className = "st-btn " + (link.dataset.confirmClass || "st-btn--primary");
      form.action = link.getAttribute("href");
      dialog.showModal();
    });
    dialog.querySelector("[data-dialog-cancel]").addEventListener("click", function () {
      dialog.close();
    });
  }

  /* ---- selects/inputs that submit their GET form when changed ---- */
  document.querySelectorAll("[data-auto-submit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  /* ---- product image: choose file + preview ---- */
  var pick = document.querySelector("[data-file-target]");
  if (pick) {
    var input = document.getElementById(pick.dataset.fileTarget);
    var box = document.getElementById("image-box");
    pick.addEventListener("click", function () { input.click(); });
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (!file) { return; }
      var reader = new FileReader();
      reader.onload = function (ev) { box.innerHTML = '<img alt="Product image" src="' + ev.target.result + '">'; };
      reader.readAsDataURL(file);
    });
  }

  /* ---- purchase order rows ---- */
  var table = document.getElementById("po-items");
  if (table) {
    var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr.item-row"));
    var totalEl = document.getElementById("po-total");

    var field = function (row, suffix) { return row.querySelector('[name$="-' + suffix + '"]'); };

    var refreshRow = function (row) {
      var select = field(row, "product");
      var option = select.options[select.selectedIndex];
      row.querySelector(".js-stock").textContent = option && option.dataset.stock !== undefined ? option.dataset.stock : "";
      row.querySelector(".js-low").textContent = option && option.dataset.low !== undefined ? option.dataset.low : "";
    };

    var refreshTotal = function () {
      var total = 0;
      rows.forEach(function (row) {
        if (row.classList.contains("is-hidden")) { return; }
        var qty = parseFloat(field(row, "quantity").value);
        var cost = parseFloat(field(row, "unit_cost").value);
        if (!isNaN(qty) && !isNaN(cost)) { total += qty * cost; }
      });
      totalEl.textContent = "Total: RM " + total.toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    };

    rows.forEach(function (row) {
      refreshRow(row);
      field(row, "product").addEventListener("change", function () { refreshRow(row); });
      field(row, "quantity").addEventListener("input", refreshTotal);
      field(row, "unit_cost").addEventListener("input", refreshTotal);
      row.querySelector(".js-remove").addEventListener("click", function () {
        field(row, "product").value = "";
        field(row, "quantity").value = "";
        field(row, "unit_cost").value = "";
        row.classList.add("is-hidden");
        refreshRow(row);
        refreshTotal();
      });
    });

    var addBtn = document.getElementById("add-item");
    if (addBtn) {
      addBtn.addEventListener("click", function () {
        var next = rows.filter(function (r) { return r.classList.contains("is-hidden"); })[0];
        if (next) { next.classList.remove("is-hidden"); }
        if (!rows.some(function (r) { return r.classList.contains("is-hidden"); })) { addBtn.style.display = "none"; }
      });
    }
    refreshTotal();
  }
})();
