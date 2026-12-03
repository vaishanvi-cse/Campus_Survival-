/* =========================
   WAIT FOR HTML TO LOAD
========================= */

document.addEventListener("DOMContentLoaded", function () {

    /* =========================
       BACKEND CONNECTION (Flask API)
    ========================= */

    /*
       - Opened through Flask  (http://127.0.0.1:5000)  -> same origin, use "".
       - Opened any other way (Live Server :5500, file://) -> call Flask directly.
       To deploy, change this to your server URL, e.g. "https://myapp.example.com".
    */
    const API_BASE =
        window.location.port === "5000" ? "" : "http://127.0.0.1:5000";


    /* Anonymous id so the checklist can be saved per browser (no login) */
    function getClientId() {
        try {
            let id = localStorage.getItem("clientId");
            if (!id) {
                id = (window.crypto && crypto.randomUUID)
                    ? crypto.randomUUID()
                    : "c" + Date.now() + Math.random().toString(36).slice(2);
                localStorage.setItem("clientId", id);
            }
            return id;
        } catch (e) {
            return "session" + Math.random().toString(36).slice(2, 12);
        }
    }

    const CLIENT_ID = getClientId();


    /* One helper for every request. Returns parsed JSON or throws Error(message). */
    async function api(path, options) {

        options = options || {};
        options.headers = Object.assign(
            { "X-Client-Id": CLIENT_ID },
            options.headers || {}
        );

        let response;

        try {
            response = await fetch(API_BASE + path, options);
        } catch (networkError) {
            throw new Error(
                "Cannot reach the server. Is the Flask backend running?"
            );
        }

        let data = null;

        try {
            data = await response.json();
        } catch (e) { /* non-JSON response */ }

        if (!response.ok || (data && data.ok === false)) {
            throw new Error(
                (data && data.error) ||
                "Request failed (" + response.status + ")"
            );
        }

        return data;
    }


    /* Safe text -> HTML (prevents users injecting HTML/script) */
    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text;
        return div.innerHTML;
    }

    function formatDate(isoDate) {
        const d = new Date(isoDate + "T00:00:00");
        if (isNaN(d)) { return isoDate; }
        return d.toLocaleDateString("en-GB", {
            day: "numeric", month: "long", year: "numeric"
        });
    }


    /* =========================
       ANNOUNCEMENTS (from database)
    ========================= */

    async function loadAnnouncements() {

        const list = document.getElementById("announcementList");

        try {

            const data = await api("/api/announcements");

            if (!data.announcements.length) { return; }

            list.innerHTML = data.announcements.map(function (a) {
                return (
                    '<div class="announcement">' +
                    "<h3>" + escapeHtml(a.title) + "</h3>" +
                    '<p class="announcement-date">Posted: ' +
                    escapeHtml(formatDate(a.posted_on)) + "</p>" +
                    "<p>" + escapeHtml(a.body) + "</p>" +
                    "</div>"
                );
            }).join("");

        } catch (error) {
            /* keep the static announcements already in the HTML */
            console.warn("Announcements:", error.message);
        }
    }

    loadAnnouncements();


    /* =========================
       DARK / LIGHT THEME
    ========================= */

    const themeButton = document.getElementById("themeButton");

    themeButton.addEventListener("click", function () {

        document.body.classList.toggle("dark-theme");

        if (document.body.classList.contains("dark-theme")) {

            themeButton.innerHTML = "Light Theme";

        } else {

            themeButton.innerHTML = "Dark Theme";

        }

    });


    /* =========================
       SEARCH
    ========================= */

    function searchGuide() {

        const searchText = document
            .getElementById("searchBar")
            .value
            .toLowerCase()
            .trim();

        const sections = document.querySelectorAll("main section");

        sections.forEach(function(section) {

            const sectionText = section.innerText.toLowerCase();

            if (
                searchText === "" ||
                sectionText.includes(searchText)
            ) {

                section.style.display = "block";

            } else {

                section.style.display = "none";

            }

        });
    }


    document
        .getElementById("searchBar")
        .addEventListener("keyup", searchGuide);


    /* =========================
       CHECKLIST
    ========================= */

    const checkboxes = document.querySelectorAll(
        '#checklist input[type="checkbox"]'
    );


    function updateProgress() {

        let completed = 0;

        checkboxes.forEach(function(checkbox) {

            const label = document.querySelector(
                'label[for="' + checkbox.id + '"]'
            );

            localStorage.setItem(
                "checklist_" + checkbox.id,
                checkbox.checked
            );

            if (checkbox.checked) {

                completed++;

                label.classList.add("completed");

            } else {

                label.classList.remove("completed");

            }

        });

        const percentage = Math.round(
            (completed / checkboxes.length) * 100
        );

        document.getElementById("progress").innerText =
            percentage + "%";
    }


    /* Save checklist to the server (debounced so rapid clicks = one request) */
    let syncTimer = null;

    function syncChecklist() {

        clearTimeout(syncTimer);

        syncTimer = setTimeout(function () {

            const items = {};

            checkboxes.forEach(function (checkbox) {
                items[checkbox.id] = checkbox.checked;
            });

            api("/api/checklist", {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ items: items })
            }).catch(function (error) {
                console.warn("Checklist not synced:", error.message);
            });

        }, 400);
    }


    checkboxes.forEach(function(checkbox) {

        checkbox.addEventListener(
            "change",
            function () {
                updateProgress();
                syncChecklist();
            }
        );

    });


    function resetChecklist() {

        checkboxes.forEach(function(checkbox) {

            checkbox.checked = false;

            localStorage.removeItem(
                "checklist_" + checkbox.id
            );

        });

        updateProgress();

        clearTimeout(syncTimer);

        api("/api/checklist", { method: "DELETE" }).catch(function (error) {
            console.warn("Checklist reset not synced:", error.message);
        });
    }


    document
        .getElementById("resetChecklistButton")
        .addEventListener("click", resetChecklist);


    /* LOAD SAVED CHECKLIST */

    checkboxes.forEach(function(checkbox) {

        const savedState = localStorage.getItem(
            "checklist_" + checkbox.id
        );

        if (savedState === "true") {

            checkbox.checked = true;

        } else {

            checkbox.checked = false;

        }

    });

    updateProgress();


    /* Load progress saved on the server (e.g. from another device/browser) */
    api("/api/checklist")
        .then(function (data) {

            checkboxes.forEach(function (checkbox) {

                if (data.items[checkbox.id] === true) {
                    checkbox.checked = true;
                }

            });

            updateProgress();

        })
        .catch(function (error) {
            console.warn("Checklist not loaded:", error.message);
        });


    /* =========================
       OPEN / CLOSED STATUS
    ========================= */

    function updateStatus(
        elementId,
        openingHour,
        openingMinute,
        closingHour,
        closingMinute
    ) {

        const element = document.getElementById(elementId);

        const now = new Date();

        const currentMinutes =
            now.getHours() * 60 +
            now.getMinutes();

        const openingTime =
            openingHour * 60 +
            openingMinute;

        const closingTime =
            closingHour * 60 +
            closingMinute;

        if (
            currentMinutes >= openingTime &&
            currentMinutes < closingTime
        ) {

            element.innerText = "● Open";
            element.className = "status open";

        } else {

            element.innerText = "● Closed";
            element.className = "status closed";

        }
    }


    function showStatus(elementId, isOpen) {

        const element = document.getElementById(elementId);

        element.innerText = isOpen ? "● Open" : "● Closed";
        element.className = isOpen ? "status open" : "status closed";
    }


    async function updateAllStatus() {

        /* Preferred: the server decides (one set of hours, campus time zone) */

        try {

            const data = await api("/api/status");

            Object.keys(data.status).forEach(function (elementId) {
                showStatus(elementId, data.status[elementId].open);
            });

            return;

        } catch (error) {
            console.warn("Status (using browser clock):", error.message);
        }


        /* Fallback if the server is unreachable: use the visitor's clock */

        /* Canteen: 8:00 AM - 6:00 PM */

        updateStatus(
            "canteenStatus",
            8,
            0,
            18,
            0
        );


        /* Library: 7:00 AM - 11:00 PM */

        updateStatus(
            "libraryStatus",
            7,
            0,
            23,
            0
        );


        /* Administrative Office: 10:00 AM - 5:00 PM */

        updateStatus(
            "adminStatus",
            10,
            0,
            17,
            0
        );


        /* Department Office: 10:00 AM - 6:00 PM */

        updateStatus(
            "departmentStatus",
            10,
            0,
            18,
            0
        );
    }


    updateAllStatus();


    setInterval(
        updateAllStatus,
        60000
    );


    /* =========================
       PHOTO PREVIEW
    ========================= */

    const photoInput = document.getElementById("photo");

    const photoPreview =
        document.getElementById("photoPreview");


    photoInput.addEventListener(
        "change",
        function() {

            const file = this.files[0];

            if (file) {

                const reader = new FileReader();

                reader.onload = function(event) {

                    photoPreview.src =
                        event.target.result;

                    photoPreview.style.display =
                        "block";

                };

                reader.readAsDataURL(file);

            } else {

                photoPreview.src = "";

                photoPreview.style.display =
                    "none";

            }

        }
    );


    /* =========================
       LOST AND FOUND FORM
    ========================= */

    const lostFoundForm = document.getElementById("lostFoundForm");
    const formMessage = document.getElementById("formMessage");
    const submitBtn = document.getElementById("submitBtn");


    function showFormMessage(text, isError) {

        formMessage.style.display = "block";
        formMessage.textContent = text;          /* textContent = no HTML injection */

        formMessage.style.backgroundColor = isError ? "#f8d7da" : "#dff0d8";
        formMessage.style.color = isError ? "#842029" : "#245b20";
    }


    lostFoundForm.addEventListener(
        "submit",
        async function(event) {

            event.preventDefault();

            /* Field ids -> API field names (studentName, studentClass,
               foundItem, description, phone) + the "photo" file */
            const formData = new FormData();

            [
                "studentName",
                "studentClass",
                "foundItem",
                "description",
                "phone"
            ].forEach(function (id) {
                formData.append(
                    id,
                    document.getElementById(id).value.trim()
                );
            });

            if (photoInput.files[0]) {
                formData.append("photo", photoInput.files[0]);
            }

            submitBtn.disabled = true;
            submitBtn.textContent = "Submitting...";

            try {

                /* Do NOT set Content-Type: the browser adds the multipart boundary */
                const data = await api("/api/lost-found", {
                    method: "POST",
                    body: formData
                });

                showFormMessage(data.message, false);

                lostFoundForm.reset();

                photoPreview.src = "";
                photoPreview.style.display = "none";

            } catch (error) {

                showFormMessage(error.message, true);

            } finally {

                submitBtn.disabled = false;
                submitBtn.textContent = "Submit Form";

            }

        }
    );


    /* =========================
       BACK TO TOP
    ========================= */

    const topButton =
        document.getElementById("topButton");


    window.addEventListener(
        "scroll",
        function() {

            if (window.scrollY > 300) {

                topButton.style.display =
                    "block";

            } else {

                topButton.style.display =
                    "none";

            }

        }
    );


    function goToTop() {

        window.scrollTo({

            top: 0,

            behavior: "smooth"

        });

    }


    topButton.addEventListener(
        "click",
        goToTop
    );


    /* =========================
       WELCOME MESSAGE
    ========================= */

    console.log(
        "Welcome to Campus Survival Guide!"
    );


});

