/* FindIt shared frontend auth, API, notifications, and toast helpers */
window.FindIt = (() => {
  let firebaseApp = null;
  let firebaseAuth = null;
  let currentUser = null;
  let publicConfig = null;
  let authReadyResolve = null;
  const authReady = new Promise((resolve) => {
    authReadyResolve = resolve;
  });

  async function loadConfig() {
    if (publicConfig) return publicConfig;
    const res = await fetch("/api/config");
    publicConfig = await res.json();
    return publicConfig;
  }

  async function initAuth() {
    const cfg = await loadConfig();
    if (!cfg.apiKey || !cfg.projectId || typeof firebase === "undefined") {
      updateHeaderUser(null);
      if (authReadyResolve) authReadyResolve(null);
      return null;
    }

    if (!firebase.apps.length) {
      firebaseApp = firebase.initializeApp({
        apiKey: cfg.apiKey,
        authDomain: cfg.authDomain,
        projectId: cfg.projectId,
        storageBucket: cfg.storageBucket,
        messagingSenderId: cfg.messagingSenderId,
        appId: cfg.appId,
      });
    } else {
      firebaseApp = firebase.app();
    }

    firebaseAuth = firebase.auth();
    firebaseAuth.onAuthStateChanged(async (user) => {
      currentUser = user;
      updateHeaderUser(user);
      if (user) {
        loadNotifications();
      }
      if (authReadyResolve) {
        authReadyResolve(user);
        authReadyResolve = null;
      }
      document.dispatchEvent(new CustomEvent("findit:auth-changed", { detail: { user } }));
    });
    return firebaseAuth;
  }

  function updateHeaderUser(user) {
    const signedInBox = document.getElementById("header-signed-in");
    const signedOutBtn = document.getElementById("header-signed-out");
    const nameEl = document.getElementById("header-user-name");
    const avatarEl = document.getElementById("header-user-avatar");
    const fallbackEl = document.getElementById("header-user-initial");

    if (!signedInBox || !signedOutBtn) return;

    if (user) {
      signedInBox.classList.remove("hidden");
      signedOutBtn.classList.add("hidden");
      const displayName = user.displayName || user.email || "Signed-in user";
      if (nameEl) nameEl.textContent = displayName;
      if (user.photoURL && avatarEl) {
        avatarEl.src = user.photoURL;
        avatarEl.alt = displayName;
        avatarEl.classList.remove("hidden");
        if (fallbackEl) fallbackEl.classList.add("hidden");
      } else if (fallbackEl) {
        fallbackEl.textContent = displayName.charAt(0).toUpperCase();
        fallbackEl.classList.remove("hidden");
        if (avatarEl) avatarEl.classList.add("hidden");
      }
    } else {
      signedInBox.classList.add("hidden");
      signedOutBtn.classList.remove("hidden");
    }
  }

  async function getToken() {
    await authReady;
    if (!currentUser) return null;
    return await currentUser.getIdToken();
  }

  async function apiFetch(url, options = {}) {
    const token = await getToken();
    const headers = new Headers(options.headers || {});
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const res = await fetch(url, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = Array.isArray(data.detail)
        ? data.detail.map((d) => d.msg).filter(Boolean).join(" ")
        : data.detail;
      const err = new Error(detail || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function showToast(message, type = "error") {
    const toast = document.getElementById("global-toast");
    const msgEl = document.getElementById("global-toast-message");
    if (!toast || !msgEl) return;
    msgEl.textContent = message;
    toast.classList.remove("hidden");
    toast.setAttribute("data-type", type);
  }

  function hideToast() {
    const toast = document.getElementById("global-toast");
    if (toast) toast.classList.add("hidden");
  }

  async function loadNotifications() {
    const badge = document.getElementById("notif-badge");
    const list = document.getElementById("notif-list");
    if (!badge || !list) return;
    try {
      const data = await apiFetch("/api/notifications");
      const unread = data.unread_count || 0;
      if (unread > 0) {
        badge.textContent = String(unread);
        badge.classList.remove("hidden");
      } else {
        badge.classList.add("hidden");
      }
      if (!data.notifications || data.notifications.length === 0) {
        list.innerHTML = '<p class="px-4 py-3 text-sm text-on-surface-variant">No notifications yet.</p>';
        return;
      }
      list.innerHTML = data.notifications
        .map(
          (n) => `
          <a href="${escapeHtml(n.link || "/matches")}" data-notif-id="${escapeHtml(n.id)}"
             class="block px-4 py-3 hover:bg-surface-container-low border-b border-outline-variant last:border-b-0 ${n.read ? "opacity-75" : "bg-primary-container/30"}">
            <p class="text-sm font-semibold text-on-surface">${escapeHtml(n.title)}</p>
            <p class="text-xs text-on-surface-variant mt-0.5">${escapeHtml(n.body)}</p>
          </a>`
        )
        .join("");

      list.querySelectorAll("a[data-notif-id]").forEach((el) => {
        el.addEventListener("click", async () => {
          const id = el.getAttribute("data-notif-id");
          try {
            await apiFetch(`/api/notifications/${encodeURIComponent(id)}/read`, { method: "POST" });
          } catch (_) {
            // Ignore navigation race
          }
        });
      });
    } catch (_) {
      // User not signed in or offline
    }
  }

  async function signOut() {
    if (firebaseAuth) {
      await firebaseAuth.signOut();
    }
    window.location.href = "/signin";
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  document.addEventListener("DOMContentLoaded", () => {
    initAuth();

    const userBtn = document.getElementById("user-menu-btn");
    const userDropdown = document.getElementById("user-dropdown");
    if (userBtn && userDropdown) {
      userBtn.addEventListener("click", () => {
        const expanded = userBtn.getAttribute("aria-expanded") === "true";
        userBtn.setAttribute("aria-expanded", String(!expanded));
        userDropdown.classList.toggle("hidden");
      });
    }

    const notifBtn = document.getElementById("notif-btn");
    const notifPanel = document.getElementById("notif-panel");
    if (notifBtn && notifPanel) {
      notifBtn.addEventListener("click", () => {
        const expanded = notifBtn.getAttribute("aria-expanded") === "true";
        notifBtn.setAttribute("aria-expanded", String(!expanded));
        notifPanel.classList.toggle("hidden");
      });
    }

    const signoutBtn = document.getElementById("header-signout-btn");
    if (signoutBtn) {
      signoutBtn.addEventListener("click", signOut);
    }

    const toastDismiss = document.getElementById("global-toast-dismiss");
    if (toastDismiss) {
      toastDismiss.addEventListener("click", hideToast);
    }
  });

  return {
    authReady,
    loadConfig,
    getAuth: () => firebaseAuth,
    getUser: () => currentUser,
    apiFetch,
    showToast,
    hideToast,
    signOut,
    escapeHtml,
    loadNotifications,
  };
})();
