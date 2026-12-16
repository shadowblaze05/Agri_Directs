(() => {
    const tabIdPattern = /^agri-tab-[A-Za-z0-9_-]{16,128}$/;
    let tabId = window.name && tabIdPattern.test(window.name)
        ? window.name
        : `agri-tab-${window.crypto && window.crypto.randomUUID
            ? window.crypto.randomUUID().replace(/-/g, "")
            : `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`}`;
    window.name = tabId;

    function withTabId(value) {
        try {
            const destination = new URL(value, window.location.href);
            if (destination.origin !== window.location.origin) return value;
            destination.searchParams.set("__tab_id", tabId);
            return destination.toString();
        } catch {
            return value;
        }
    }

    if (isSameOrigin(window.location.href)) {
        const currentUrl = new URL(window.location.href);
        if (currentUrl.searchParams.get("__tab_id") !== tabId) {
            currentUrl.searchParams.set("__tab_id", tabId);
            window.history.replaceState(window.history.state, "", currentUrl);
        }
    }

    function isSameOrigin(value) {
        try {
            return new URL(value, window.location.href).origin === window.location.origin;
        } catch {
            return false;
        }
    }

    const overlay = document.getElementById("global-loading");
    const message = document.getElementById("global-loading-message");
    const networkStatus = document.getElementById("network-status");
    if (!overlay || !message || !networkStatus) return;

    const slowDelay = 350;
    const longDelay = 8000;
    let activeOperations = 0;
    let showTimer;
    let longTimer;

    function showLoading(text) {
        message.textContent = navigator.onLine
            ? text
            : "You are offline. Waiting for your connection...";
        overlay.hidden = false;
        clearTimeout(longTimer);
        longTimer = setTimeout(() => {
            if (activeOperations > 0) {
                message.textContent = navigator.onLine
                    ? "This is taking longer than usual..."
                    : "You are offline. Waiting for your connection...";
            }
        }, longDelay);
    }

    function beginOperation(text = "Loading...") {
        activeOperations += 1;
        if (activeOperations === 1) {
            clearTimeout(showTimer);
            showTimer = setTimeout(() => showLoading(text), slowDelay);
        }
        let finished = false;
        return () => {
            if (finished) return;
            finished = true;
            activeOperations = Math.max(0, activeOperations - 1);
            if (activeOperations === 0) {
                clearTimeout(showTimer);
                clearTimeout(longTimer);
                overlay.hidden = true;
            }
        };
    }

    document.addEventListener("click", (event) => {
        if (
            event.defaultPrevented ||
            event.button !== 0 ||
            event.metaKey ||
            event.ctrlKey ||
            event.shiftKey ||
            event.altKey
        ) return;

        const link = event.target.closest("a[href]");
        if (
            !link ||
            link.target && link.target !== "_self" ||
            link.hasAttribute("download") ||
            !isSameOrigin(link.href)
        ) return;

        const destination = new URL(link.href, window.location.href);
        destination.searchParams.set("__tab_id", tabId);
        link.href = destination.toString();
        if (
            destination.pathname === window.location.pathname &&
            destination.search === window.location.search &&
            destination.hash
        ) return;
        beginOperation("Loading page...");
    });

    document.addEventListener("submit", (event) => {
        if (event.defaultPrevented) return;
        const form = event.target;
        const formAction = form instanceof HTMLFormElement
            ? form.getAttribute("action") || window.location.href
            : null;
        if (
            !(form instanceof HTMLFormElement) ||
            form.target && form.target !== "_self" ||
            !isSameOrigin(formAction)
        ) return;
        let hiddenInput = form.querySelector('input[name="_tab_id"]');
        if (!hiddenInput) {
            hiddenInput = document.createElement("input");
            hiddenInput.type = "hidden";
            hiddenInput.name = "_tab_id";
            form.appendChild(hiddenInput);
        }
        hiddenInput.value = tabId;
        const action = new URL(formAction, window.location.href);
        action.searchParams.set("__tab_id", tabId);
        form.setAttribute("action", action.toString());
        beginOperation("Submitting...");
    });

    if (window.fetch) {
        const originalFetch = window.fetch.bind(window);
        window.fetch = (...args) => {
            const input = args[0];
            const url = input instanceof Request ? input.url : input;
            if (!isSameOrigin(url)) return originalFetch(...args);
            const tabUrl = withTabId(url);
            let request;
            if (input instanceof Request) {
                const headers = new Headers(input.headers);
                headers.set("X-Agri-Tab-ID", tabId);
                request = new Request(input, { headers });
            } else {
                const options = { ...(args[1] || {}) };
                const headers = new Headers(options.headers || {});
                headers.set("X-Agri-Tab-ID", tabId);
                options.headers = headers;
                request = [tabUrl, options];
            }
            const finish = beginOperation("Loading...");
            return originalFetch(...(Array.isArray(request) ? request : [request])).finally(finish);
        };
    }

    const xhrOrigins = new WeakMap();
    const originalXhrOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url, ...args) {
        xhrOrigins.set(this, isSameOrigin(url));
        const destination = xhrOrigins.get(this) ? withTabId(url) : url;
        return originalXhrOpen.call(this, method, destination, ...args);
    };

    const originalXhrSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function (...args) {
        if (xhrOrigins.get(this) === false) {
            return originalXhrSend.apply(this, args);
        }
        this.setRequestHeader("X-Agri-Tab-ID", tabId);
        const finish = beginOperation("Loading...");
        this.addEventListener("loadend", finish, { once: true });
        try {
            return originalXhrSend.apply(this, args);
        } catch (error) {
            finish();
            throw error;
        }
    };

    function updateNetworkStatus() {
        networkStatus.hidden = navigator.onLine;
        if (!navigator.onLine && activeOperations > 0) {
            message.textContent = "You are offline. Waiting for your connection...";
            overlay.hidden = false;
        }
    }

    window.addEventListener("online", updateNetworkStatus);
    window.addEventListener("offline", updateNetworkStatus);
    window.addEventListener("pageshow", () => {
        activeOperations = 0;
        clearTimeout(showTimer);
        clearTimeout(longTimer);
        overlay.hidden = true;
        updateNetworkStatus();
    });
    updateNetworkStatus();
})();
