(function () {
    var btn = document.getElementById("reactivateRequirementsBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {
        try {
            localStorage.removeItem("acc_hide_requirements");
            localStorage.removeItem("acc_hide_requirements_v2");
            localStorage.removeItem("acc_hide_requirements_v3");
            sessionStorage.removeItem("acc_requirements_shown_v3");
        } catch (e) {}
        window.location.reload();
    });
})();