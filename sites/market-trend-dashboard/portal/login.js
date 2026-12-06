// Sign in / create account / reset password, on Supabase Auth (see web/lib/auth.mjs).
// Modes: ?mode=signin (default) | signup | reset (email me a link) | update (set a new password,
// reached from the reset email). ?next=/path returns there after signing in.
import { auth, friendlyMessage, safeNext } from "./tools/restaurant/lib/auth.mjs";

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(window.location.search);
const next = safeNext(params.get("next"), "./");
let mode = ["signin", "signup", "reset", "update"].includes(params.get("mode"))
  ? params.get("mode")
  : "signin";

const COPY = {
  signin: { title: "Sign in", submit: "Sign in", password: "Password", autocomplete: "current-password" },
  signup: { title: "Create account", submit: "Create account", password: "Password", autocomplete: "new-password" },
  reset: { title: "Reset your password", submit: "Email me a reset link" },
  update: { title: "Choose a new password", submit: "Save new password", password: "New password", autocomplete: "new-password" },
};

function say(text, tone = "info") {
  const box = $("auth-message");
  box.hidden = !text;
  box.textContent = text ?? "";
  box.dataset.tone = tone;
}

function setMode(value, { keepMessage = false } = {}) {
  mode = value;
  const copy = COPY[mode];
  $("auth-title").textContent = copy.title;
  $("auth-submit").textContent = copy.submit;
  $("field-email").hidden = mode === "update";
  $("field-password").hidden = mode === "reset";
  $("password-label").textContent = copy.password ?? "Password";
  $("auth-password").autocomplete = copy.autocomplete ?? "current-password";
  $("password-hint").hidden = mode === "signin";
  $("auth-tabs").hidden = mode === "reset" || mode === "update";
  $("link-reset").hidden = mode !== "signin";
  $("link-signin").hidden = mode === "signin" || mode === "signup";
  for (const tab of document.querySelectorAll("#auth-tabs [data-mode]")) {
    tab.setAttribute("aria-selected", String(tab.dataset.mode === mode));
  }
  if (!keepMessage) say("");
  const url = new URL(window.location.href);
  if (mode === "signin") url.searchParams.delete("mode");
  else url.searchParams.set("mode", mode);
  window.history.replaceState(window.history.state, "", url);
}

function showSignedIn(session) {
  const signedIn = Boolean(session) && mode !== "update";
  $("auth-form").hidden = signedIn;
  $("auth-tabs").hidden = signedIn || mode === "reset" || mode === "update";
  document.querySelector(".auth-links").hidden = signedIn;
  $("auth-done").hidden = !signedIn;
  if (signedIn) {
    $("auth-title").textContent = "You are signed in";
    $("done-email").textContent = session.user?.email ?? "";
    $("done-continue").href = next;
  } else {
    $("auth-title").textContent = COPY[mode].title;
  }
}

async function submit(event) {
  event.preventDefault();
  const email = $("auth-email").value;
  const password = $("auth-password").value;
  const button = $("auth-submit");
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  say("");
  try {
    if (mode === "signin") {
      await auth.signIn(email, password);
      window.location.assign(next);
      return;
    }
    if (mode === "signup") {
      const result = await auth.signUp(email, password);
      if (result.session) {
        window.location.assign(next);
        return;
      }
      say("Almost done: we sent you an email. Open the link in it to finish creating your account.", "ok");
    } else if (mode === "reset") {
      await auth.sendPasswordReset(email);
      say("If an account exists for that email, a reset link is on its way.", "ok");
    } else if (mode === "update") {
      await auth.updatePassword(password);
      mode = "signin";
      say("Your new password is saved.", "ok");
      showSignedIn(auth.getSession());
    }
  } catch (error) {
    say(friendlyMessage(error), "error");
  } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}

async function start() {
  if (!auth.configured) {
    $("auth-form").hidden = true;
    $("auth-tabs").hidden = true;
    document.querySelector(".auth-links").hidden = true;
    say("Sign-in is not set up on this site yet. All tools still work without an account.", "error");
    return;
  }
  setMode(mode);
  const redirect = await auth.completeRedirect(window.location.hash);
  if (redirect) {
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    if (redirect.error) {
      say(friendlyMessage(redirect.error), "error");
    } else if (redirect.type === "recovery") {
      setMode("update");
      say("Choose a new password for your account.", "info");
    } else {
      say("Your email is confirmed and you are signed in.", "ok");
    }
  }
  showSignedIn(auth.getSession());
  auth.onAuthChange((session) => showSignedIn(session));
}

for (const tab of document.querySelectorAll("#auth-tabs [data-mode]")) {
  tab.addEventListener("click", () => setMode(tab.dataset.mode));
}
$("link-reset").addEventListener("click", (event) => {
  event.preventDefault();
  setMode("reset");
});
$("link-signin").addEventListener("click", (event) => {
  event.preventDefault();
  setMode("signin");
});
$("done-signout").addEventListener("click", () => auth.signOut());
$("auth-form").addEventListener("submit", submit);
start();
