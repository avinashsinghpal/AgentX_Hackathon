/**
 * Unified API Client with automated session-bound CSRF token injection and transparent retry on CSRF_FAILED.
 */

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${name}=([^;]+)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export async function apiFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers || {});

  // For mutating methods, automatically inject the X-CSRF-Token from sr_csrf cookie
  const isMutating = ["POST", "PUT", "PATCH", "DELETE"].includes(method);
  if (isMutating && !headers.has("X-CSRF-Token")) {
    const csrfToken = getCookie("sr_csrf");
    if (csrfToken) {
      headers.set("X-CSRF-Token", csrfToken);
    }
  }

  // If body is plain object or JSON string, ensure Content-Type is set if not FormData
  if (
    isMutating &&
    init.body &&
    !(init.body instanceof FormData) &&
    typeof init.body === "string" &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  let res = await fetch(url, {
    ...init,
    headers,
  });

  // Transparent single retry on CSRF_FAILED: refresh session cookie pair and retry request once
  if (res.status === 403 && isMutating) {
    try {
      const clone = res.clone();
      const errorJson = await clone.json();
      if (errorJson?.error?.code === "CSRF_FAILED") {
        const refreshRes = await fetch("/api/v1/auth/refresh", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });

        if (refreshRes.ok) {
          const freshData = await refreshRes.json();
          const newCsrf = freshData?.csrf_token || getCookie("sr_csrf");
          if (newCsrf) {
            headers.set("X-CSRF-Token", newCsrf);
          }
          res = await fetch(url, {
            ...init,
            headers,
          });
        }
      }
    } catch {
      // Ignore JSON parse errors on non-JSON 403 responses
    }
  }

  return res;
}

