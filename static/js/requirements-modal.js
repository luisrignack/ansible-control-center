(function () {
    var KEY = "acc_hide_requirements";
    var toggle = document.getElementById("hideRequirementsToggle");
    if (localStorage.getItem(KEY) === "1") {
        if (toggle) toggle.checked = true;
        return;
    }
    var modalEl = document.getElementById("requirementsModal");
    if (modalEl && window.bootstrap) {
        var modal = new bootstrap.Modal(modalEl);
        modal.show();
    }
    if (toggle) {
        toggle.addEventListener("change", function () {
            if (toggle.checked) {
                localStorage.setItem(KEY, "1");
            } else {
                localStorage.removeItem(KEY);
            }
        });
    }
})();