(function () {
  "use strict";

  // 1. Accessible mobile hamburger navigation
  var navToggle = document.getElementById("nav-toggle-btn");
  var primaryNav = document.getElementById("primary-navigation");
  if (navToggle && primaryNav) {
    navToggle.addEventListener("click", function () {
      var expanded = navToggle.getAttribute("aria-expanded") === "true";
      navToggle.setAttribute("aria-expanded", String(!expanded));
      primaryNav.classList.toggle("open", !expanded);
    });
  }

  // 2. Debounced client-side filtering for loaded medicine rows
  var searchInput = document.getElementById("search-input");
  var facilityFilter = document.getElementById("facility-filter");
  var clearBtn = document.getElementById("clear-filters-btn");
  var statusPills = document.querySelectorAll("[data-status-filter]");
  var tableRows = document.querySelectorAll("#medicine-table tbody tr.med-row");
  var visibleCountEl = document.getElementById("visible-row-count");
  var activeStatus = "ALL";

  statusPills.forEach(function (pill) {
    if (pill.classList.contains("active")) {
      activeStatus = pill.getAttribute("data-status-filter") || "ALL";
    }
  });

  function applyClientFilter() {
    if (!tableRows.length) {
      return;
    }
    var query = searchInput ? searchInput.value.trim().toLowerCase() : "";
    var facVal = facilityFilter ? facilityFilter.value : "all";
    var visible = 0;

    tableRows.forEach(function (row) {
      var rowName = row.getAttribute("data-name") || "";
      var rowFacName = row.getAttribute("data-facility-name") || "";
      var rowFacId = row.getAttribute("data-facility-id") || "";
      var rowStatus = row.getAttribute("data-status") || "";

      var matchesText = !query || rowName.indexOf(query) !== -1 || rowFacName.indexOf(query) !== -1;
      var matchesFacility = facVal === "all" || rowFacId === facVal;
      var matchesStatus = activeStatus === "ALL" || rowStatus === activeStatus;

      var show = matchesText && matchesFacility && matchesStatus;
      row.classList.toggle("hidden", !show);
      if (show) {
        visible += 1;
      }
    });

    if (visibleCountEl) {
      visibleCountEl.textContent = "Showing " + visible + " item(s)";
    }
  }

  var debounceTimer = null;
  if (searchInput) {
    searchInput.addEventListener("input", function () {
      window.clearTimeout(debounceTimer);
      debounceTimer = window.setTimeout(applyClientFilter, 160);
    });
  }

  if (facilityFilter) {
    facilityFilter.addEventListener("change", applyClientFilter);
  }

  statusPills.forEach(function (pill) {
    pill.addEventListener("click", function () {
      activeStatus = pill.getAttribute("data-status-filter") || "ALL";
      statusPills.forEach(function (p) {
        p.classList.toggle("active", p === pill);
      });
      applyClientFilter();
    });
  });

  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      if (searchInput) {
        searchInput.value = "";
      }
      if (facilityFilter) {
        facilityFilter.value = "all";
      }
      activeStatus = "ALL";
      statusPills.forEach(function (p) {
        p.classList.toggle("active", p.getAttribute("data-status-filter") === "ALL");
      });
      applyClientFilter();
    });
  }

  // 3. Live Days Left preview on Add Medicine form
  var stockInput = document.getElementById("add-stock");
  var dailyInput = document.getElementById("add-daily-use");
  var previewBox = document.getElementById("days-left-preview");

  function updateDaysPreview() {
    if (!stockInput || !dailyInput || !previewBox) {
      return;
    }
    var stock = parseFloat(stockInput.value);
    var daily = parseFloat(dailyInput.value);

    if (Number.isNaN(stock) || Number.isNaN(daily)) {
      previewBox.textContent = "Enter stock and daily use";
      previewBox.className = "preview-box";
      return;
    }
    if (stock <= 0) {
      previewBox.textContent = "0 days (RED - Danger: Out of stock)";
      previewBox.className = "preview-box preview-red";
      return;
    }
    if (daily <= 0) {
      previewBox.textContent = "999 days (GREEN - Safe: 0 daily use)";
      previewBox.className = "preview-box preview-green";
      return;
    }
    var days = Math.round((stock / daily) * 10) / 10;
    if (days < 7) {
      previewBox.textContent = days + " days (RED - Danger: < 7 days)";
      previewBox.className = "preview-box preview-red";
    } else if (days <= 14) {
      previewBox.textContent = days + " days (YELLOW - Warning: 7 to 14 days)";
      previewBox.className = "preview-box preview-yellow";
    } else {
      previewBox.textContent = days + " days (GREEN - Safe)";
      previewBox.className = "preview-box preview-green";
    }
  }

  if (stockInput && dailyInput) {
    stockInput.addEventListener("input", updateDaysPreview);
    dailyInput.addEventListener("input", updateDaysPreview);
  }

  // 4. Accessible Restock Modal
  var restockModal = document.getElementById("restock-modal");
  var restockForm = document.getElementById("restock-form");
  var restockDesc = document.getElementById("restock-modal-desc");
  var restockAmount = document.getElementById("restock-amount-input");
  var restockCancel = document.getElementById("restock-cancel-btn");
  var lastFocusedButton = null;

  function closeRestockModal() {
    if (!restockModal) {
      return;
    }
    restockModal.classList.add("hidden");
    if (lastFocusedButton) {
      lastFocusedButton.focus();
      lastFocusedButton = null;
    }
  }

  document.querySelectorAll(".open-restock-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (!restockModal || !restockForm || !restockAmount) {
        return;
      }
      lastFocusedButton = btn;
      var medId = btn.getAttribute("data-med-id");
      var medName = btn.getAttribute("data-med-name") || "Medicine";
      var facName = btn.getAttribute("data-facility-name") || "";
      restockForm.setAttribute("action", "/medicines/" + medId + "/restock");
      if (restockDesc) {
        restockDesc.textContent = "Add units to " + medName + (facName ? " (" + facName + ")" : "");
      }
      restockAmount.value = "50";
      restockModal.classList.remove("hidden");
      restockAmount.focus();
    });
  });

  document.querySelectorAll(".quick-restock-amt").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (restockAmount) {
        restockAmount.value = btn.getAttribute("data-amount") || "50";
      }
    });
  });

  if (restockCancel) {
    restockCancel.addEventListener("click", closeRestockModal);
  }

  if (restockModal) {
    restockModal.addEventListener("click", function (event) {
      if (event.target === restockModal) {
        closeRestockModal();
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !restockModal.classList.contains("hidden")) {
        closeRestockModal();
      }
    });
  }
})();
