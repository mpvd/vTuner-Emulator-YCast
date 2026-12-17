"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const HEADERS = { "X-Requested-With": "vey" };
  let state = [];          // [{name, stations: [{name, url, check?}]}]
  let dirty = false;
  let sortables = [];
  let audio = null;
  let playingKey = null;
  let history = [];        // snapshots for "Undo" (JSON strings, newest last)
  let savedSnapshot = "[]";
  let passwordSource = "none";   // none | file | env
  let knownChecks = {};    // url -> {status, detail, at (ms)}: last compatibility check, remembered by the server
  let editing = null;      // input element currently being typed in (one undo step per field)

  // ---------- helpers ----------
  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    });
    (children || []).forEach((c) => node.appendChild(c));
    return node;
  }

  async function api(path, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    opts.headers = Object.assign({}, HEADERS, opts.headers);
    const response = await fetch("/admin/api/" + path, opts);
    let data = {};
    try { data = await response.json(); } catch (e) { /* not json */ }
    if (!response.ok) {
      const err = new Error("request failed");
      err.errors = data.errors || ["Request failed (HTTP " + response.status + ")"];
      throw err;
    }
    return data;
  }

  function setDirty(value) {
    dirty = value;
    $("dirty").hidden = !value;
    $("btn-save").disabled = !value;
    $("btn-discard").hidden = !value;
  }

  function ageText(at) {
    const s = Math.max(0, (Date.now() - at) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + " min ago";
    if (s < 86400) return Math.floor(s / 3600) + " h ago";
    const days = Math.floor(s / 86400);
    if (days === 1) return "yesterday";
    if (days < 60) return days + " days ago";
    return Math.floor(days / 30) + " months ago";
  }

  function rememberCheck(url, result) {
    knownChecks[url] = { status: result.status, detail: result.detail, at: Date.now() - (result.age || 0) * 1000 };
  }

  function loadChecks(serverChecks) {
    Object.entries(serverChecks || {}).forEach(([url, r]) => rememberCheck(url, r));
  }

  // show the remembered result at every station whose URL we know a result for
  function attachChecks() {
    state.forEach((cat) => cat.stations.forEach((st) => {
      if (knownChecks[st.url]) st.check = knownChecks[st.url]; else delete st.check;
    }));
  }

  async function runCheck(st) {
    const url = st.url;
    if (!/^https?:\/\/[^\s/]{3,}/i.test(url) || st.checking) return;
    st.checking = true;
    if (st._paint) st._paint();
    try {
      rememberCheck(url, await api("check?url=" + encodeURIComponent(url)));
    } catch (e) {
      knownChecks[url] = { status: "error", detail: e.errors[0], at: Date.now() };
    }
    st.checking = false;
    if (st.url === url) st.check = knownChecks[url];
    if (st._paint) st._paint();
  }

  function snapshot() { return JSON.stringify(stripChecks(state)); }

  function updateUndo() { $("btn-undo").disabled = history.length === 0; }

  function pushHistory() {
    history.push(snapshot());
    if (history.length > 200) history.shift();
    updateUndo();
  }

  function markSaved() {
    history = [];
    savedSnapshot = snapshot();
    updateUndo();
    setDirty(false);
  }

  function undo() {
    if (!history.length) return;
    state = JSON.parse(history.pop());
    attachChecks();
    setDirty(snapshot() !== savedSnapshot);
    updateUndo();
    render();
  }

  // one undo step per editing session of a text field
  function trackTyping(input) {
    input.addEventListener("input", () => {
      if (editing !== input) { pushHistory(); editing = input; }
    }, true);
    input.addEventListener("blur", () => { if (editing === input) editing = null; });
  }

  function showErrors(errors) {
    const box = $("errors");
    box.replaceChildren();
    if (!errors || !errors.length) { box.hidden = true; return; }
    box.appendChild(el("b", { text: "Not saved:" }));
    box.appendChild(el("ul", {}, errors.map((e) => el("li", { text: e }))));
    box.hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  let noticeTimer = null;
  function showNotice(text) {
    const box = $("notice");
    box.textContent = text;
    box.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { box.hidden = true; }, 4000);
  }

  function stripChecks(categories) {
    return categories.map((c) => ({ name: c.name, stations: c.stations.map((s) => ({ name: s.name, url: s.url })) }));
  }

  // ---------- rendering ----------
  function destroySortables() { sortables.forEach((s) => s.destroy()); sortables = []; }

  function render() {
    editing = null;
    destroySortables();
    const root = $("categories");
    root.replaceChildren();
    state.forEach((cat, ci) => root.appendChild(renderCategory(cat, ci)));
    if (!state.length) root.appendChild(el("p", { class: "hint", text: "No categories yet – add one to get started." }));

    sortables.push(new Sortable(root, {
      animation: 150, handle: ".cat-grip", draggable: ".category", ghostClass: "sortable-ghost",
      onEnd: (evt) => {
        if (evt.oldIndex === evt.newIndex) return;
        pushHistory();
        state.splice(evt.newIndex, 0, state.splice(evt.oldIndex, 1)[0]);
        setDirty(true);
        render();
      },
    }));
    root.querySelectorAll(".stations").forEach((list) => {
      sortables.push(new Sortable(list, {
        group: "stations", animation: 150, handle: ".st-grip", draggable: ".station",
        ghostClass: "sortable-ghost", fallbackOnBody: true,
        onEnd: (evt) => {
          const from = Number(evt.from.dataset.ci);
          const to = Number(evt.to.dataset.ci);
          if (from === to && evt.oldIndex === evt.newIndex) return;
          pushHistory();
          const moved = state[from].stations.splice(evt.oldIndex, 1)[0];
          state[to].stations.splice(evt.newIndex, 0, moved);
          setDirty(true);
          render();
        },
      }));
    });
    refreshTargets();
  }

  function renderCategory(cat, ci) {
    const nameInput = el("input", { type: "text", value: cat.name, "aria-label": "Category name", maxlength: "100" });
    trackTyping(nameInput);
    nameInput.addEventListener("input", () => { cat.name = nameInput.value; setDirty(true); refreshTargets(); });
    const list = el("ul", { class: "stations" });
    list.dataset.ci = ci;
    cat.stations.forEach((st, si) => list.appendChild(renderStation(st, ci, si)));
    return el("section", { class: "card category" }, [
      el("div", { class: "cat-head" }, [
        el("span", { class: "grip cat-grip", title: "Drag to reorder", text: "⠿" }),
        nameInput,
        el("span", { class: "count", text: cat.stations.length + (cat.stations.length === 1 ? " station" : " stations") }),
        el("button", { class: "icon danger", title: "Delete category", text: "🗑", onclick: () => {
          if (cat.stations.length && !confirm("Delete category “" + cat.name + "” with " + cat.stations.length + " stations?")) return;
          pushHistory(); state.splice(ci, 1); setDirty(true); render();
        } }),
      ]),
      list,
      el("div", { class: "cat-foot" }, [
        el("button", { text: "+ Station", onclick: () => {
          pushHistory();
          cat.stations.push({ name: "", url: "http://" });
          setDirty(true); render();
          const inputs = document.querySelectorAll('.stations[data-ci="' + ci + '"] .station');
          const last = inputs[inputs.length - 1];
          if (last) last.querySelector("input").focus();
        } }),
      ]),
    ]);
  }

  function renderStation(st, ci, si) {
    const key = ci + ":" + si;
    const nameInput = el("input", { type: "text", value: st.name, placeholder: "Station name", "aria-label": "Station name", maxlength: "100" });
    const urlInput = el("input", { class: "url", type: "url", value: st.url, placeholder: "http://…", "aria-label": "Stream URL", spellcheck: "false" });
    const tools = el("div", { class: "tools" });
    const badge = el("span", { class: "badge" });
    function paintBadge() {
      const result = st.check;
      checkButton.disabled = !!st.checking;
      checkButton.textContent = st.checking ? "Checking…" : "Compatibility check";
      badge.title = "";
      if (st.checking) {
        badge.hidden = false;
        badge.className = "badge neutral";
        badge.textContent = "checking…";
      } else if (result) {
        badge.hidden = false;
        const stale = result.at && Date.now() - result.at > 30 * 86400 * 1000;
        badge.className = "badge " + result.status + (stale ? " stale" : "");
        badge.textContent = (result.status === "ok" ? "✓ " : result.status === "warn" ? "⚠ " : "✗ ") + result.detail +
          (result.at ? " · " + ageText(result.at) : "");
        if (result.at) badge.title = "Last compatibility check: " + new Date(result.at).toLocaleString() + (stale ? " – a long time ago, check again" : "");
      } else if (/^https:/i.test(st.url)) {
        badge.hidden = false;
        badge.className = "badge warn";
        badge.textContent = "https – receiver gets http://";
        badge.title = "Receivers cannot do https. Use “Compatibility check” to see whether the http:// address works.";
      } else {
        badge.hidden = true;
      }
    }
    st._paint = paintBadge;
    nameInput.addEventListener("input", () => { st.name = nameInput.value; setDirty(true); });
    urlInput.addEventListener("input", () => { st.url = urlInput.value; st.check = knownChecks[st.url]; paintBadge(); setDirty(true); });
    // a changed address is checked as soon as the field is left
    urlInput.addEventListener("change", () => runCheck(st));

    const playButton = el("button", { class: "icon", title: "Listen in the browser", text: playingKey === key ? "■" : "▶", onclick: () => togglePlay(key, st, playButton) });
    const checkButton = el("button", { class: "icon", title: "Compatibility check: does the address work the way your receiver gets it (http, audio stream)? The result is remembered.", text: "Compatibility check", onclick: () => runCheck(st) });
    const deleteButton = el("button", { class: "icon danger", title: "Delete station", text: "🗑", onclick: () => {
      pushHistory(); state[ci].stations.splice(si, 1); setDirty(true); render();
    } });
    tools.append(playButton, checkButton, deleteButton);
    paintBadge();
    return el("li", { class: "station" }, [el("span", { class: "grip st-grip", title: "Drag to reorder", text: "⠿" }), nameInput, urlInput, tools, badge]);
  }

  function refreshTargets() {
    const select = $("search-target");
    const previous = select.value;
    select.replaceChildren();
    state.forEach((cat, ci) => select.appendChild(el("option", { value: String(ci), text: cat.name || "(unnamed)" })));
    if (previous && Number(previous) < state.length) select.value = previous;
  }

  // ---------- audio preview ----------
  function stopAudio() {
    if (audio) { audio.pause(); audio.removeAttribute("src"); audio.load(); audio = null; }
    playingKey = null;
  }
  function togglePlay(key, st, button) {
    const wasPlaying = playingKey === key;
    stopAudio();
    document.querySelectorAll(".station button[title^='Listen']").forEach((b) => { b.textContent = "▶"; });
    if (wasPlaying) return;
    if (!/^https?:\/\//i.test(st.url)) { st.check = { status: "error", detail: "invalid URL" }; render(); return; }
    audio = new Audio(st.url);
    playingKey = key;
    button.textContent = "■";
    audio.addEventListener("error", () => {
      st.check = { status: "error", detail: "the browser cannot play this stream" };
      stopAudio(); render();
    }, { once: true });
    audio.play().catch(() => { /* error event handles failures */ });
  }

  // ---------- search ----------
  function playResult(url, button) {
    const same = audio && audio.src === url;
    stopAudio();
    document.querySelectorAll("#search-results .play").forEach((b) => { b.textContent = "▶"; });
    if (same) return;
    audio = new Audio(url);
    button.textContent = "■";
    audio.addEventListener("error", () => { button.textContent = "✗"; stopAudio(); }, { once: true });
    audio.play().catch(() => {});
  }

  $("btn-search-toggle").addEventListener("click", () => {
    $("search-panel").hidden = !$("search-panel").hidden;
    if (!$("search-panel").hidden) $("search-q").focus();
  });

  $("search-close").addEventListener("click", () => { $("search-panel").hidden = true; });

  $("search-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = $("search-status");
    const list = $("search-results");
    status.textContent = "Searching Radio-Browser…";
    list.replaceChildren();
    try {
      const data = await api("search?q=" + encodeURIComponent($("search-q").value));
      const term = $("search-q").value.trim();
      status.textContent = data.results.length
        ? data.results.length + " stations found in Radio-Browser (best voted first)"
        : "No station matching “" + term + "” found in Radio-Browser. Try a shorter or different search term.";
      data.results.forEach((r) => {
        const playBtn = el("button", { class: "icon play", title: "Listen", text: "▶" });
        playBtn.addEventListener("click", () => playResult(r.url, playBtn));
        const addBtn = el("button", { class: "icon", text: "+ Add", title: "Add to your favourites, in the selected category", onclick: () => {
          if (!state.length) { alert("Create a category first."); return; }
          const cat = state[Number($("search-target").value) || 0];
          pushHistory();
          const added = { name: r.name, url: r.url };
          cat.stations.push(added);
          setDirty(true); render();
          runCheck(added);   // find out right away whether the receiver can play it
          showNotice("Added “" + r.name + "” to " + cat.name + " – don't forget to Save.");
        } });
        const meta = [r.country, r.codec, r.bitrate ? r.bitrate + " kbit/s" : ""].filter(Boolean).join(" · ");
        list.appendChild(el("li", {}, [playBtn, el("div", { class: "name" }, [el("div", { text: r.name }), el("div", { class: "meta", text: meta })]), addBtn]));
      });
    } catch (e) {
      status.textContent = e.errors[0];
    }
  });

  // ---------- toolbar ----------
  $("btn-add-cat").addEventListener("click", () => {
    pushHistory();
    state.push({ name: "", stations: [] });
    setDirty(true); render();
    const inputs = document.querySelectorAll(".cat-head input");
    if (inputs.length) inputs[inputs.length - 1].focus();
  });

  $("btn-check-all").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const all = state.flatMap((c) => c.stations);
    if (!all.length) return;
    button.disabled = true; button.textContent = "Checking " + all.length + " stations…";
    try {
      const data = await api("check_many", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ urls: all.map((s) => s.url) }) });
      data.results.forEach((r, i) => { rememberCheck(all[i].url, r); });
      attachChecks();
    } catch (e) { showErrors(e.errors); }
    button.disabled = false; button.textContent = "Compatibility check (all)";
    render();
  });

  $("btn-undo").addEventListener("click", undo);
  document.addEventListener("keydown", (event) => {
    // Ctrl/Cmd+Z outside of text fields = undo (inside a field the browser undoes the typing itself)
    const tag = (event.target.tagName || "").toLowerCase();
    if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === "z" && tag !== "input" && tag !== "select") {
      event.preventDefault(); undo();
    }
  });

  $("btn-discard").addEventListener("click", async () => {
    if (!confirm("Throw away all unsaved changes and reload the saved favourites?")) return;
    try {
      const data = await api("stations");
      state = data.categories; loadChecks(data.checks); attachChecks(); markSaved(); showErrors(null); render();
      showNotice("Unsaved changes discarded.");
    } catch (e) { showErrors(e.errors); }
  });

  $("btn-save").addEventListener("click", async () => {
    $("btn-save").disabled = true;
    try {
      const data = await api("stations", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ categories: stripChecks(state) }) });
      state = data.categories;
      attachChecks();
      markSaved(); showErrors(null); render();
      showNotice("Saved. The receiver shows the new order right away.");
    } catch (e) {
      showErrors(e.errors); $("btn-save").disabled = false;
    }
  });

  $("file-import").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    if (dirty && !confirm("Importing replaces your favourites (unsaved changes are lost). Continue?")) return;
    if (!dirty && !confirm("Importing replaces your current favourites (a backup stays as stations.yml.bak). Continue?")) return;
    try {
      const data = await api("import", { method: "POST", headers: { "Content-Type": "text/yaml" }, body: await file.text() });
      state = data.categories; attachChecks(); markSaved(); showErrors(null); render(); showNotice("Imported and saved.");
    } catch (e) { showErrors(e.errors); }
  });

  window.addEventListener("beforeunload", (event) => {
    if (dirty) { event.preventDefault(); event.returnValue = ""; }
  });

  // ---------- password ----------
  function openPasswordDialog() {
    if (dirty) { showNotice("Save or discard your changes first - the page reloads after the password changed."); return; }
    const env = passwordSource === "env";
    const set = passwordSource === "file";
    $("pw-env").hidden = !env;
    $("pw-intro").hidden = env;
    $("pw-intro").textContent = set
      ? "Change the password, or remove it to open the editor to everyone in your network again. The login user is “admin”."
      : "Everyone in your network can change your favourites right now. Choose a password (at least 4 characters); the login user is “admin”. The receiver is not affected.";
    $("pw-current-row").hidden = !set;
    $("pw-new-row").hidden = env;
    $("pw-repeat-row").hidden = env;
    $("pw-remove").hidden = !set;
    $("pw-save").hidden = env;
    $("pw-save").textContent = set ? "Change password" : "Set password";
    ["pw-current", "pw-new", "pw-repeat"].forEach((id) => { $(id).value = ""; });
    $("pw-error").hidden = true;
    $("pw-dialog").showModal();
    (set ? $("pw-current") : $("pw-new")).focus();
  }

  async function sendPassword(payload) {
    try {
      await api("password", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      $("pw-dialog").close();
      showNotice(payload.remove ? "Password removed." : "Password saved - log in as “admin” now.");
      setTimeout(() => location.reload(), 900);   // the browser has to log in again with the new password
    } catch (e) {
      $("pw-error").textContent = e.errors[0];
      $("pw-error").hidden = false;
    }
  }

  $("btn-password").addEventListener("click", openPasswordDialog);
  $("btn-banner-pw").addEventListener("click", openPasswordDialog);
  $("pw-cancel").addEventListener("click", () => $("pw-dialog").close());
  $("pw-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if ($("pw-new").value !== $("pw-repeat").value) {
      $("pw-error").textContent = "The two new passwords are not the same.";
      $("pw-error").hidden = false;
      return;
    }
    sendPassword({ new: $("pw-new").value, current: $("pw-current").value });
  });
  $("pw-remove").addEventListener("click", () => {
    if (confirm("Remove the password? Everyone in your network can then edit your favourites.")) {
      sendPassword({ remove: true, current: $("pw-current").value });
    }
  });

  // ---------- start ----------
  (async function init() {
    try {
      const data = await api("stations");
      state = data.categories;
      loadChecks(data.checks);
      attachChecks();
      markSaved();
      $("version").textContent = data.version;
      $("banner-open").hidden = !data.open;
      passwordSource = data.password_source;
      render();
    } catch (e) { showErrors(e.errors); }
  })();
})();
