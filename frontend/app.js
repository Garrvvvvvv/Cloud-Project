/* CampusFind single-page app: Cognito auth (direct IDP calls) + REST API. No build step. */
(() => {
  "use strict";
  const CFG = window.CAMPUSFIND || {};
  const CATEGORIES = ["Bags", "Electronics", "Wallets & Cards", "Keys", "Clothing",
    "Books & Stationery", "Water Bottles", "Jewellery & Watches", "ID Cards", "Other"];

  // ---------- tiny DOM helper (text is always a text node => no HTML injection) ----------
  const h = (tag, attrs = {}, ...kids) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "value") el.value = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  };
  const $ = (s, r = document) => r.querySelector(s);
  const view = $("#view"), nav = $("#nav"), dlg = $("#dlg"), toastEl = $("#toast");

  let toastTimer;
  const toast = (msg) => {
    toastEl.textContent = msg; toastEl.classList.add("show");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => toastEl.classList.remove("show"), 3500);
  };

  // ---------- auth ----------
  const store = {
    get() { try { return JSON.parse(localStorage.getItem("cf_auth")); } catch { return null; } },
    set(v) { try { localStorage.setItem("cf_auth", JSON.stringify(v)); } catch { /* private mode */ } },
    clear() { try { localStorage.removeItem("cf_auth"); } catch { /* ignore */ } },
  };
  const jwt = (t) => { try { return JSON.parse(atob(t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))); } catch { return {}; } };

  const friendly = (d) => {
    const m = d.message || d.Message || "";
    const pre = m.match(/PreSignUp failed with error (.*?)\.?$/);
    if (pre) return pre[1].endsWith(".") ? pre[1] : pre[1] + ".";
    return m || d.__type || "Something went wrong";
  };
  async function idp(target, body) {
    const r = await fetch(`https://cognito-idp.${CFG.region}.amazonaws.com/`, {
      method: "POST",
      headers: { "Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": "AWSCognitoIdentityProviderService." + target },
      body: JSON.stringify(body),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(friendly(d));
    return d;
  }
  const saveTokens = (res, keepRefresh) => {
    const a = res.AuthenticationResult;
    store.set({ idToken: a.IdToken, refreshToken: a.RefreshToken || keepRefresh });
  };
  async function signIn(email, password) {
    const res = await idp("InitiateAuth", { AuthFlow: "USER_PASSWORD_AUTH", ClientId: CFG.clientId, AuthParameters: { USERNAME: email, PASSWORD: password } });
    saveTokens(res); location.hash = "#/"; render();
  }
  async function ensureToken() {
    const a = store.get();
    if (!a) throw new Error("not signed in");
    if (jwt(a.idToken).exp * 1000 - Date.now() > 60000) return a.idToken;
    const res = await idp("InitiateAuth", { AuthFlow: "REFRESH_TOKEN_AUTH", ClientId: CFG.clientId, AuthParameters: { REFRESH_TOKEN: a.refreshToken } });
    saveTokens(res, a.refreshToken);
    return store.get().idToken;
  }
  const me = () => { const a = store.get(); return a ? jwt(a.idToken) : null; };
  const signOut = () => { store.clear(); location.hash = "#/login"; render(); };

  async function api(path, opts = {}) {
    let token;
    try { token = await ensureToken(); } catch { signOut(); throw new Error("Please sign in again"); }
    const r = await fetch(CFG.apiUrl + path, {
      method: opts.method || "GET",
      headers: { Authorization: token, ...(opts.body ? { "Content-Type": "application/json" } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    const d = await r.json().catch(() => ({}));
    if (r.status === 401) { signOut(); throw new Error("Session expired"); }
    if (!r.ok) throw new Error(d.error || d.message || `Request failed (${r.status})`);
    return d;
  }

  // ---------- shared bits ----------
  const photoUrl = (it) => it.photoUrl || `/photos/${it.itemId}`;
  const fmtDate = (d) => { try { return new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }); } catch { return d; } };
  const thumb = (it) => h("div", { class: "thumb" },
    it.hasPhoto ? h("img", { src: photoUrl(it), alt: it.title, loading: "lazy", onerror: (e) => { e.target.replaceWith(document.createTextNode("Photo pending")); } })
      : "No photo");
  const stateBadge = (it) => it.status === "resolved" ? h("span", { class: "badge resolved" }, "Resolved")
    : !it.processed ? h("span", { class: "badge wait" }, "Analysing photo...") : h("span", { class: `badge ${it.type}` }, it.type);
  const chips = (labels) => h("div", { class: "chips" }, (labels || []).slice(0, 8).map((l) => h("span", { class: "chip" }, l)));

  function card(it, onOpen) {
    return h("button", { class: "card item", onclick: () => onOpen(it), "aria-label": `${it.type}: ${it.title}` },
      thumb(it),
      h("div", { class: "body" }, stateBadge(it), h("h3", {}, it.title),
        h("div", { class: "meta" }, `${it.location} · ${fmtDate(it.date)}`),
        chips(it.labels)));
  }

  async function openDetail(it, refresh) {
    dlg.replaceChildren();
    const actions = h("div", { class: "dlg-actions" });
    const matchBox = h("div", {});
    dlg.append(
      it.hasPhoto ? h("img", { class: "dlg-img", src: photoUrl(it), alt: it.title }) : null,
      h("div", { class: "dlg-body" },
        h("div", { class: "chips" }, stateBadge(it), h("span", { class: "chip" }, it.category)),
        h("h2", { style: "margin:10px 0 4px" }, it.title),
        h("div", { class: "meta" }, `${it.type === "lost" ? "Lost" : "Found"} at ${it.location} on ${fmtDate(it.date)} · reported by ${it.reporter}`),
        it.description ? h("p", {}, it.description) : null,
        it.labels && it.labels.length ? h("div", {}, h("div", { class: "meta", style: "margin:10px 0 4px" }, "Tags detected by Amazon Rekognition"), chips(it.labels)) : null,
        matchBox, actions));
    actions.append(h("button", { onclick: () => dlg.close() }, "Close"));
    if (it.mine) {
      if (it.status === "open") {
        actions.append(h("button", { class: "primary", onclick: async (e) => {
          e.target.disabled = true;
          try { await api(`/items/${it.itemId}/resolve`, { method: "POST" }); toast("Marked as resolved"); dlg.close(); refresh && refresh(); }
          catch (x) { toast(x.message); e.target.disabled = false; }
        } }, "Mark as resolved"));
      }
      actions.append(h("button", { class: "danger", onclick: async (e) => {
        if (!confirm("Delete this report permanently?")) return;
        e.target.disabled = true;
        try { await api(`/items/${it.itemId}`, { method: "DELETE" }); toast("Report deleted"); dlg.close(); refresh && refresh(); }
        catch (x) { toast(x.message); e.target.disabled = false; }
      } }, "Delete"));
      if (it.processed && it.status === "open") {
        matchBox.append(h("h2", { style: "margin-top:18px" }, "Possible matches"), h("span", { class: "spin" }));
        try {
          const { matches } = await api(`/items/${it.itemId}/matches`);
          matchBox.replaceChildren(h("h2", { style: "margin-top:18px" }, "Possible matches"),
            ...(matches.length ? matches.map((m) => h("div", { class: "match" }, thumb(m.item),
              h("div", {}, h("b", {}, m.item.title), h("div", { class: "meta" }, `${m.item.location} · ${fmtDate(m.item.date)}`), chips(m.item.labels)),
              h("div", { class: "score" }, Math.round(m.score * 100) + "%")))
              : [h("p", { class: "meta" }, "No matches yet. You will get an email as soon as a similar report appears.")]));
        } catch (x) { matchBox.replaceChildren(h("p", { class: "err" }, x.message)); }
      }
    }
    if (!dlg.open) dlg.showModal();
  }
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });

  // ---------- views ----------
  function authView(mode = "login", prefill = "") {
    const err = h("div", { class: "err", role: "alert" });
    const email = h("input", { type: "email", required: true, autocomplete: "email", placeholder: "you@thapar.edu", value: prefill });
    const pass = h("input", { type: "password", required: true, minlength: 8, autocomplete: mode === "login" ? "current-password" : "new-password" });
    const name = h("input", { type: "text", required: true, autocomplete: "name", placeholder: "Full name" });
    const code = h("input", { type: "text", required: true, inputmode: "numeric", autocomplete: "one-time-code", placeholder: "6-digit code" });
    const btn = h("button", { class: "primary", type: "submit", style: "width:100%;margin-top:16px" },
      { login: "Sign in", signup: "Create account", confirm: "Verify e-mail" }[mode]);

    const form = h("form", { onsubmit: async (e) => {
      e.preventDefault(); err.textContent = ""; btn.disabled = true;
      try {
        if (mode === "login") {
          await signIn(email.value.trim(), pass.value);
        } else if (mode === "signup") {
          await idp("SignUp", { ClientId: CFG.clientId, Username: email.value.trim(), Password: pass.value,
            UserAttributes: [{ Name: "email", Value: email.value.trim() }, { Name: "name", Value: name.value.trim() }] });
          toast("We e-mailed you a verification code");
          authView("confirm", email.value.trim());
        } else {
          await idp("ConfirmSignUp", { ClientId: CFG.clientId, Username: email.value.trim(), ConfirmationCode: code.value.trim() });
          toast("E-mail verified - you can sign in now");
          authView("login", email.value.trim());
        }
      } catch (x) {
        if (/not confirmed/i.test(x.message) && mode === "login") { toast("Please verify your e-mail first"); authView("confirm", email.value.trim()); return; }
        err.textContent = /incorrect username or password/i.test(x.message) ? "Wrong e-mail or password." : x.message; btn.disabled = false;
      }
    } },
      mode === "signup" ? [h("label", {}, "Full name"), name] : null,
      h("label", {}, "E-mail"), email,
      mode === "confirm" ? [h("label", {}, "Verification code"), code,
        h("p", { class: "hint" }, "Check your inbox (and spam) for the code. ",
          h("button", { type: "button", class: "link", onclick: async () => { try { await idp("ResendConfirmationCode", { ClientId: CFG.clientId, Username: email.value.trim() }); toast("Code re-sent"); } catch (x) { err.textContent = x.message; } } }, "Resend"))]
        : [h("label", {}, "Password"), pass, mode === "signup" ? h("p", { class: "hint" }, "At least 8 characters with upper-case, lower-case and a number.") : null],
      btn, err);

    const demos = mode === "login" ? (CFG.demoAccounts || []) : [];
    const demo = demos.length ? h("div", { class: "demo" },
      h("div", { class: "or" }, h("span", {}, "or try the demo")),
      h("div", { class: "demo-btns" }, demos.map((a) => h("button", { type: "button", class: "demo-btn", onclick: async (e) => {
        const b = e.currentTarget; err.textContent = ""; b.disabled = true;
        try { await signIn(a.email, a.password); } catch (x) { err.textContent = x.message; b.disabled = false; }
      } }, h("b", {}, "Sign in as " + a.name), h("span", { class: "hint" }, "one click, no password")))),
      h("p", { class: "hint" }, "Shared demo accounts: anyone can use them, so do not enter personal information.")) : null;
    const tab = (m, label) => h("button", { type: "button", class: mode === m ? "on" : "", onclick: () => authView(m) }, label);
    view.replaceChildren(h("div", { class: "auth" },
      h("div", { class: "hero" },
        h("h1", {}, "Lost something on campus? Found something?"),
        h("p", { class: "sub" }, "Report it with a photo. CampusFind tags the picture automatically and e-mails you when a matching report shows up."),
        h("ul", {}, h("li", {}, "One searchable place instead of scattered chats"), h("li", {}, "Photos tagged by Amazon Rekognition"), h("li", {}, "Automatic matching by tags, category, place and date"))),
      h("div", { class: "card pad" }, mode !== "confirm" ? h("div", { class: "tabs" }, tab("login", "Sign in"), tab("signup", "Sign up")) : h("h2", {}, "Verify your e-mail"), form, demo)));
    (mode === "signup" ? name : mode === "confirm" ? code : email).focus();
  }

  const browseState = { type: "", q: "", category: "" };
  async function browseView() {
    const grid = h("div", { class: "grid" });
    const stats = h("div", { class: "stats" });
    const q = h("input", { type: "search", placeholder: "Search title, place, tag (e.g. backpack, library)", "aria-label": "Search", value: browseState.q });
    const type = h("select", { "aria-label": "Type" }, [["", "Lost & found"], ["lost", "Lost only"], ["found", "Found only"]].map(([v, l]) => h("option", { value: v, selected: browseState.type === v }, l)));
    const cat = h("select", { "aria-label": "Category" }, [h("option", { value: "" }, "All categories"), ...CATEGORIES.map((c) => h("option", { value: c, selected: browseState.category === c }, c))]);
    let timer;
    const load = async () => {
      Object.assign(browseState, { q: q.value, type: type.value, category: cat.value });
      grid.replaceChildren(h("div", { class: "empty" }, h("span", { class: "spin" })));
      try {
        const p = new URLSearchParams({ ...(q.value && { q: q.value }), ...(type.value && { type: type.value }), ...(cat.value && { category: cat.value }) });
        const { items } = await api("/items?" + p);
        grid.replaceChildren(...(items.length ? items.map((i) => card(i, (it) => openDetail(it, load))) : [h("div", { class: "empty", style: "grid-column:1/-1" }, "No open reports match. Try another search, or report an item.")]));
      } catch (x) { grid.replaceChildren(h("div", { class: "err" }, x.message)); }
    };
    q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 300); });
    type.addEventListener("change", load); cat.addEventListener("change", load);
    view.replaceChildren(h("h1", {}, "Browse reports"), h("p", { class: "sub" }, "Everything currently lost or found on campus."), stats, h("div", { class: "filters" }, q, type, cat), grid);
    load();
    api("/stats").then((s) => stats.replaceChildren(
      ...[["Lost items", s.lost], ["Found items", s.found], ["Reunited", s.resolved]].map(([l, n]) => h("div", { class: "card stat" }, h("b", {}, n), h("span", {}, l))))).catch(() => {});
  }

  // client-side downscale keeps uploads small and fast
  async function shrink(file, max = 1280) {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, max / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return new Promise((res, rej) => c.toBlob((b) => b ? res(b) : rej(new Error("Could not read image")), "image/jpeg", 0.85));
  }

  function reportView() {
    let type = "lost", blob = null;
    const err = h("div", { class: "err", role: "alert" });
    const today = new Date().toISOString().slice(0, 10);
    const f = {
      title: h("input", { required: true, maxlength: 80, placeholder: "e.g. Black Wildcraft backpack" }),
      category: h("select", { required: true }, CATEGORIES.map((c) => h("option", {}, c))),
      location: h("input", { required: true, maxlength: 100, placeholder: "e.g. Library, 2nd floor" }),
      date: h("input", { type: "date", required: true, max: today, value: today }),
      description: h("textarea", { maxlength: 500, placeholder: "Colour, brand, marks, what is inside... (never share ID numbers)" }),
    };
    const preview = h("div", {}, "Tap to add a photo (JPEG / PNG / WebP)");
    const file = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp", onchange: async () => {
      if (!file.files[0]) return;
      try { blob = await shrink(file.files[0]); preview.replaceChildren(h("img", { src: URL.createObjectURL(blob), alt: "Preview" }), "Tap to change photo"); }
      catch { blob = null; err.textContent = "That image format is not supported. Please use JPEG, PNG or WebP."; }
    } });
    const seg = h("div", { class: "seg", role: "group", "aria-label": "Report type" });
    const drawSeg = () => seg.replaceChildren(
      h("button", { type: "button", class: `lost ${type === "lost" ? "on" : ""}`, onclick: () => { type = "lost"; drawSeg(); } }, "I lost something"),
      h("button", { type: "button", class: `found ${type === "found" ? "on" : ""}`, onclick: () => { type = "found"; drawSeg(); } }, "I found something"));
    drawSeg();
    const btn = h("button", { class: "primary", type: "submit", style: "margin-top:18px" }, "Submit report");

    const form = h("form", { onsubmit: async (e) => {
      e.preventDefault(); err.textContent = ""; btn.disabled = true; btn.textContent = "Submitting...";
      try {
        const body = { type, title: f.title.value, category: f.category.value, location: f.location.value, date: f.date.value, description: f.description.value };
        if (blob) body.contentType = "image/jpeg";
        const res = await api("/items", { method: "POST", body });
        if (blob && res.upload) {
          const fd = new FormData();
          Object.entries(res.upload.fields).forEach(([k, v]) => fd.append(k, v));
          fd.append("file", blob, "photo.jpg");
          const up = await fetch(res.upload.url, { method: "POST", body: fd });
          if (!up.ok) throw new Error("Photo upload failed - please try again");
        }
        toast(blob ? "Submitted. Tagging your photo..." : "Submitted. Looking for matches...");
        location.hash = "#/mine";
      } catch (x) { err.textContent = x.message; btn.disabled = false; btn.textContent = "Submit report"; }
    } },
      seg,
      h("label", {}, "What is it?"), f.title,
      h("div", { class: "row" }, h("div", {}, h("label", {}, "Category"), f.category), h("div", {}, h("label", {}, "Date"), f.date)),
      h("label", {}, type === "lost" ? "Where did you lose it?" : "Where did you find it?"), f.location,
      h("label", {}, "Details (optional)"), f.description,
      h("label", {}, "Photo (recommended - used for automatic tagging)"),
      h("label", { class: "drop" }, file, preview),
      btn, err);
    view.replaceChildren(h("h1", {}, "Report an item"), h("p", { class: "sub" }, "We will email you when something similar is reported."), h("div", { class: "card pad", style: "max-width:640px" }, form));
  }

  let minePoll;
  async function mineView() {
    const list = h("div", { class: "stack" }, h("div", { class: "empty" }, h("span", { class: "spin" })));
    view.replaceChildren(h("h1", {}, "My reports"), h("p", { class: "sub" }, "Open a report to see possible matches or mark it resolved."), list);
    clearTimeout(minePoll);
    let polls = 0;
    const load = async () => {
      try {
        const { items } = await api("/items?mine=1");
        list.replaceChildren(...(items.length ? items.map((it) => h("button", { class: "card list-row", onclick: () => openDetail(it, load) },
          thumb(it), h("div", {}, h("b", {}, it.title), h("div", { class: "meta" }, `${it.location} · ${fmtDate(it.date)}`), chips(it.labels)), stateBadge(it)))
          : [h("div", { class: "empty" }, "You have no reports yet. ", h("a", { href: "#/report" }, "Report an item"))]));
        if (items.some((i) => !i.processed) && polls++ < 15 && location.hash === "#/mine") minePoll = setTimeout(load, 3000);
      } catch (x) { list.replaceChildren(h("div", { class: "err" }, x.message)); }
    };
    load();
  }

  // ---------- shell ----------
  function drawNav() {
    const u = me(), cur = location.hash || "#/";
    const link = (href, label) => h("a", { href, class: cur === href ? "active" : "", "aria-current": cur === href ? "page" : null }, label);
    nav.replaceChildren(...(u ? [link("#/", "Browse"), link("#/report", "Report"), link("#/mine", "My reports"),
      h("button", { onclick: signOut, title: u.email }, "Sign out")] : []));
  }
  function render() {
    clearTimeout(minePoll);
    if (dlg.open) dlg.close();
    drawNav();
    if (!CFG.apiUrl || !CFG.clientId) { view.replaceChildren(h("div", { class: "card pad" }, h("h2", {}, "Not configured"), h("p", {}, "config.js has no API / Cognito settings. Deploy the CloudFormation stack first."))); return; }
    const route = location.hash || "#/";
    if (!store.get()) { if (route !== "#/login") location.hash = "#/login"; authView("login"); return; }
    if (route === "#/login") { location.hash = "#/"; return; }
    ({ "#/": browseView, "#/report": reportView, "#/mine": mineView }[route] || browseView)();
    window.scrollTo(0, 0);
  }
  window.addEventListener("hashchange", render);
  render();
})();
