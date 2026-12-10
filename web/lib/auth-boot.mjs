// Loaded by every page after i18n-boot: <script type="module" src="…/lib/auth-boot.mjs"></script>
// Puts "Sign in" / the signed-in account in the app bar (inside [data-auth-slot], or after the
// language menu in .lang-slot) and keeps <html data-auth-state> up to date:
//   signed-in | signed-out | disabled (no publishable key configured)
// Mark content with data-auth="signed-in" or data-auth="signed-out" to show it only then.
// Members-only features use data-members="content" (shown when signed in, or when sign-in is
// switched off) and data-members="lock" (the "sign in to use this" card, shown when signed out).
// Links marked data-sign-in-link get a sign-in URL that comes back to this page.
// A "ri:auth" event fires on document with {detail: {session}} on every change.
import { auth } from "./auth.mjs";


function injectStyle() {
  if (document.getElementById("ri-auth-style")) return;
  const link = document.createElement("link");
  link.id = "ri-auth-style";
  link.rel = "stylesheet";
  link.href = new URL("./auth.css", import.meta.url).href;
  document.head.append(link);
}

function slots() {
  // The sign-in page has its own form; no app-bar button there.
  if (document.body.hasAttribute("data-auth-page")) return [];
  const explicit = [...document.querySelectorAll("[data-auth-slot]")];
  if (explicit.length) return explicit;
  return [...document.querySelectorAll(".appbar .lang-slot")].map((lang) => {
    const slot = document.createElement("span");
    slot.dataset.authSlot = "";
    lang.append(slot);
    return slot;
  });
}

function render(container, session) {
  const box = document.createElement("span");
  box.className = "ri-auth";
  if (session) {
    const email = session.user?.email ?? "";
    const who = document.createElement("span");
    who.className = "ri-auth-user";
    who.setAttribute("data-no-i18n", "");
    who.textContent = email;
    who.title = email;
    const out = document.createElement("button");
    out.type = "button";
    out.className = "ri-auth-signout";
    out.textContent = "Sign out";
    out.addEventListener("click", () => auth.signOut());
    // Small screens show only a round badge with the first letter; it opens the account page,
    // which has the sign-out button.
    const badge = document.createElement("a");
    badge.className = "ri-auth-badge";
    badge.href = auth.signInUrl();
    badge.setAttribute("data-no-i18n", "");
    badge.setAttribute("aria-label", `Account: ${email}`);
    badge.textContent = (email[0] ?? "?").toUpperCase();
    box.append(who, out, badge);
  } else {
    const link = document.createElement("a");
    link.className = "ri-auth-signin";
    link.href = auth.signInUrl();
    link.textContent = "Sign in";
    box.append(link);
  }
  container.replaceChildren(box);
}

function update(session) {
  const state = auth.configured ? (session ? "signed-in" : "signed-out") : "disabled";
  document.documentElement.dataset.authState = state;
  if (auth.configured) for (const slot of containers) render(slot, session);
  for (const link of document.querySelectorAll("a[data-sign-in-link]")) {
    link.href = auth.signInUrl(`${location.pathname}${location.search}${link.dataset.signInLink || ""}`);
  }
  document.dispatchEvent(new CustomEvent("ri:auth", { detail: { session, state } }));
}

injectStyle();
const containers = slots();
window.RIAuth = auth;
auth.onAuthChange(update);
update(auth.getSession());

if (auth.configured && auth.getSession()) {
  // Renew an expired token now, and keep it fresh while the page stays open.
  auth.getAccessToken();
  window.setInterval(() => auth.getAccessToken(), 60_000);
}
