(async function () {
    "use strict";
    const status = document.querySelector("#server-status");
    try {
        const response = await fetch("/api/health", { cache: "no-store" });
        if (!response.ok) throw new Error("Health request failed");
        const health = await response.json();
        if (health.status !== "ok") throw new Error("Server unavailable");
        status.textContent = "Server raggiungibile";
        status.dataset.state = "ready";
    } catch {
        status.textContent = "Server non raggiungibile. Ricarica la pagina per riprovare.";
        status.dataset.state = "error";
    }
})();
