(function () {
    // Limpiar claves antiguas para forzar la reaparición del aviso tras
    // actualizaciones que cambian la versión del mensaje.
    try {
        localStorage.removeItem("acc_hide_requirements");
        localStorage.removeItem("acc_hide_requirements_v2");
    } catch (e) {}
    var KEY = "acc_hide_requirements_v3";
    // El aviso solo se muestra una vez por sesión de navegador (al acceder
    // al sistema), no en cada navegación de menú.
    var SESSION_KEY = "acc_requirements_shown_v3";
    var toggle = document.getElementById("hideRequirementsToggle");
    if (localStorage.getItem(KEY) === "1") {
        if (toggle) toggle.checked = true;
        return;
    }
    try {
        if (sessionStorage.getItem(SESSION_KEY) === "1") {
            return;
        }
    } catch (e) {}
    var modalEl = document.getElementById("requirementsModal");
    if (modalEl && window.bootstrap) {
        var modal = new bootstrap.Modal(modalEl);
        modal.show();
    }
    try {
        sessionStorage.setItem(SESSION_KEY, "1");
    } catch (e) {}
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