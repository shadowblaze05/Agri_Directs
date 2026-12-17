(function () {
    function addPasswordToggle(input) {
        if (
            input.dataset.passwordToggleReady === "true" ||
            input.closest(".password-field")
        ) {
            return;
        }

        input.dataset.passwordToggleReady = "true";

        const wrapper = document.createElement("div");
        wrapper.className = "password-field";
        input.parentNode.insertBefore(wrapper, input);
        wrapper.appendChild(input);

        const button = document.createElement("button");
        button.type = "button";
        button.className = "password-toggle-button";
        button.setAttribute("aria-label", "Show password");
        button.setAttribute("title", "Show password");
        button.innerHTML = '<i class="fas fa-eye" aria-hidden="true"></i>';

        button.addEventListener("click", function () {
            const showPassword = input.type === "password";
            input.type = showPassword ? "text" : "password";
            button.setAttribute(
                "aria-label",
                showPassword ? "Hide password" : "Show password"
            );
            button.setAttribute(
                "title",
                showPassword ? "Hide password" : "Show password"
            );
            button.innerHTML = showPassword
                ? '<i class="fas fa-eye-slash" aria-hidden="true"></i>'
                : '<i class="fas fa-eye" aria-hidden="true"></i>';
            input.focus();
        });

        wrapper.appendChild(button);
    }

    function initializePasswordToggles(root) {
        const scope = root && root.querySelectorAll
            ? root
            : document;
        scope.querySelectorAll('input[type="password"]').forEach(addPasswordToggle);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () {
            initializePasswordToggles(document);
        });
    } else {
        initializePasswordToggles(document);
    }

    if ("MutationObserver" in window) {
        const observer = new MutationObserver(function (mutations) {
            mutations.forEach(function (mutation) {
                mutation.addedNodes.forEach(function (node) {
                    if (node.nodeType !== Node.ELEMENT_NODE) {
                        return;
                    }
                    if (node.matches && node.matches('input[type="password"]')) {
                        addPasswordToggle(node);
                    }
                    initializePasswordToggles(node);
                });
            });
        });
        observer.observe(document.documentElement, {
            childList: true,
            subtree: true,
        });
    }
})();
