/* Version téléphone : le jeu passe par l'application (Bluetooth) au lieu du serveur web. */
let local = null;          // fenêtre propre à ce téléphone (accueil, salon, sauvegardes)
let lobby = null, wasMine = false, code = "";
const VIEWS = [["hand", "Main"], ["board", "Plateau"], ["actions", "Actions"], ["players", "Joueurs"], ["goals", "Jalons"]];

const store = memory;
loadCatalog = () => api("catalog");
const options = {prelude: true, draft: false};  // gardées quand un joueur arrive dans le salon
const uid = store.get("uid") || Math.random().toString(36).slice(2) + Date.now().toString(36);
store.set("uid", uid);
let myName = store.get("name") || "";

const send = msg => Native.send(JSON.stringify(msg));
const hello = () => send({type: "hello", id: uid, name: myName});
api = function (path, body = {}) {
  if (path === "answer" || path === "act") body = {...body, move: S.move};
  if (path === "load") local = null;
  send({type: "req", path, body});
};

function show(view) {
  document.body.dataset.view = view;
  drawNav();
  scrollTo(0, 0);
}
function drawNav() {
  $("#nav").innerHTML = S ? VIEWS.map(([k, l]) => `<button class="${document.body.dataset.view === k ? "on" : ""}" onclick="show('${k}')">${l}</button>`).join("") : "";
}
function modal(html) {
  $("#overlay").innerHTML = `<div class="modal">${html}</div>`;
}
function closeLocal() {
  local = null;
  if (S) render(); else if (lobby) drawLobby(); else home();
}

/* ---------- accueil et salon ---------- */
function home(message = "") {
  local = "home"; S = null; lobby = null;
  $("#app").innerHTML = ""; drawNav();
  modal(`<h2>Mars</h2>${message ? `<p>${esc(message)}</p>` : ""}<div class="opts">
    <input id="me" placeholder="Votre nom" maxlength="20" value="${esc(myName)}">
    <button class="primary" onclick="createGame()">Créer une partie (hôte)</button>
    <button onclick="joinList()">Rejoindre une partie</button>
    </div>`);
}
function readName() {
  myName = ($("#me")?.value || myName).trim();
  if (!myName) { alert("Entrez votre nom."); return false; }
  store.set("name", myName);
  return true;
}
function createGame() {
  if (!readName()) return;
  code = String(1000 + Math.floor(Math.random() * 9000));
  if (!Native.startHost(code)) return;
  local = null;
  hello();
}
let devices = [];
function joinList() {
  if (!readName()) return;
  modal(`<h2>Rejoindre</h2><div class="opts"><button class="primary" onclick="Native.scanQr()">📷 Scanner le QR code de l'hôte</button>
    <input id="code" inputmode="numeric" maxlength="4" placeholder="ou tapez le code à 4 chiffres">
    <button onclick="joinCode($('#code').value)">Rejoindre avec le code</button>
    <button onclick="pairedList()">Choisir parmi les appareils appairés</button><button onclick="home()">Retour</button></div>`);
}
function joinCode(value) {
  if (!/^\d{4}$/.test(value.trim())) return alert("Le code a 4 chiffres.");
  if (Native.find(value.trim())) waiting("Recherche de l'hôte…", "Cela peut prendre une quinzaine de secondes.");
}
function waiting(title, detail) {
  modal(`<h2>${esc(title)}</h2><p><small>${esc(detail)}</small></p><button onclick="leave()">Annuler</button>`);
}
function pairedList() {
  const json = Native.devices();
  if (!json) return;          // permission ou Bluetooth pas encore prêt
  devices = JSON.parse(json);
  modal(`<h2>Quel est le téléphone de l'hôte ?</h2><div class="opts">${devices.map((d, i) => `<button onclick="join(${i})">${esc(d.name)}</button>`).join("") || "<p>Aucun appareil appairé.</p>"}
    <button onclick="Native.bluetoothSettings()">Appairer un téléphone</button><button onclick="joinList()">Retour</button></div>`);
}
function join(i) {
  waiting("Connexion à " + devices[i].name + "…", "L'hôte doit avoir créé la partie.");
  Native.join(devices[i].address);
}
function leave() { Native.leave(); home(); }
function drawLobby() {
  local = "lobby";
  const list = lobby.players.map((n, i) => `<p style="color:${COLORS[i]}"><b>${esc(n)}${i === lobby.you ? " (vous)" : ""}</b></p>`).join("");
  modal(`<h2>Salon — ${lobby.players.length} joueur(s) sur 5</h2>${lobby.host ? invite() : ""}${list}<div class="opts">${lobby.host ? `
    <label><input type="checkbox" ${options.prelude ? "checked" : ""} onchange="options.prelude=this.checked"> Avec les préludes</label>
    <label><input type="checkbox" ${options.draft ? "checked" : ""} onchange="options.draft=this.checked"> Draft des cartes</label>
    ${banButton()}
    <button class="primary" onclick="startGame()">Commencer la partie</button>
    <button onclick="loadWindow()">📂 Reprendre une sauvegarde</button>` : "<p>En attente de l'hôte…</p>"}
    <button onclick="leave()">Quitter</button></div>`);
}
function invite() {
  const qr = qrcode(0, "M");
  qr.addData("MARS:" + code);
  qr.make();
  return `<div class="qr">${qr.createSvgTag({cellSize: 4, margin: 0, scalable: true})}</div><div class="code">${code}</div>
    <button onclick="Native.discoverable()">Rendre ce téléphone visible (5 min)</button>`;
}
function showInvite() {
  local = "invite";
  modal(`<h2>Rejoindre la partie</h2>${invite()}<div class="opts"><button class="primary" onclick="closeLocal()">Fermer</button></div>`);
}
function startGame() {
  local = "lobby";  // le salon reste affiché si la partie ne peut pas démarrer
  api("new", {...options, banned: [...banned]});
}

/* ---------- sauvegardes (sur le téléphone hôte) ---------- */
saveWindow = function () {
  local = "save";
  modal(`<h2>Sauvegarder la partie</h2><div class="opts"><input id="savename" maxlength="40" value="Partie génération ${S.generation}">
    <button class="primary" onclick="save()">Sauvegarder</button><button onclick="closeLocal()">Annuler</button></div>`);
};
save = function () { api("save", {name: $("#savename").value}); };
loadWindow = function () { local = "load"; api("saves"); };
function drawSaves(list) {
  saves = list;
  modal(`<h2>Reprendre une partie</h2><div class="opts">${list.map((s, i) => `<button onclick="loadGame(${i})"><b>${esc(s.name)}</b><br><small>${esc(s.players.join(" / "))} · génération ${s.generation} · ${esc(s.date)}</small></button>`).join("") || "<p>Aucune sauvegarde.</p>"}
    <button onclick="closeLocal()">Retour</button></div>`);
}
newGameScreen = function () {
  if (!S.host) return leave();
  if (S.over || confirm("Retourner au salon ? La partie non sauvegardée sera perdue.")) api("quit");
};

/* ---------- journal ---------- */
function openLog() { local = "log"; drawLog(true); }
function drawLog(toEnd) {
  const old = $("#logwindow"), keep = old && !toEnd && old.scrollTop + old.clientHeight < old.scrollHeight - 20 ? old.scrollTop : null;
  modal(`<h2>Journal</h2>${moneyToggle()}<div id="logwindow">${logHTML()}</div><button class="primary" onclick="closeLocal()">Fermer</button>`);
  $("#logwindow").scrollTop = keep ?? 1e9;
}

/* ---------- messages reçus ---------- */
function onNative(msg) {
  if (msg.type === "connected") {
    hello();
  } else if (msg.type === "qr") {
    const found = /^MARS:(\d{4})$/.exec(msg.text);
    if (found) joinCode(found[1]); else alert("Ce QR code ne vient pas du jeu.");
  } else if (msg.type === "lobby") {
    lobby = msg;
    if (!S && local !== "load") drawLobby();
  } else if (msg.type === "state") {
    const s = msg.data, same = S && S.move === s.move && S.decision && s.decision && S.decision.title === s.decision.title;
    S = s;
    if (!same) { picks = []; peek = false; }
    if (local === "home" || local === "lobby") local = null;
    if ($("#bans")) closeBans();
    const mine = !S.over && !!(S.decision || S.actions.length);
    if (mine && !wasMine) { Native.vibrate(); tab = "hand"; show(S.decision?.kind === "space" ? "board" : "hand"); }
    else if (S.decision?.kind === "space") show("board");
    wasMine = mine;
    render();
  } else if (msg.type === "quit") {
    S = null; wasMine = false; $("#app").innerHTML = ""; drawNav();
  } else if (msg.type === "catalog") {
    catalog = msg.cards;
    drawBans();
  } else if (msg.type === "saves") {
    if (local === "load") drawSaves(msg.saves);
  } else if (msg.type === "saved") {
    modal(`<h2>Partie sauvegardée</h2><p>${esc(msg.name)}</p><button class="primary" onclick="closeLocal()">Continuer</button>`);
  } else if (msg.type === "error") {
    alert(msg.error);
    if (!S && !lobby) { Native.leave(); home(); }
  } else if (msg.type === "disconnected") {
    Native.leave();
    home("Connexion perdue. Rejoignez avec le même nom pour reprendre votre place.");
  }
}

/* ---------- habillage de l'affichage commun ---------- */
const baseRender = render, baseOverlay = renderOverlay;
renderOverlay = function () {
  if (local || !S) return;
  baseOverlay();
};
render = function () {
  if (!S) return;
  const y = scrollY;
  baseRender();
  if (local === "log") drawLog();
  const me = S.players[S.viewer], header = $("#app > header");
  header.insertAdjacentHTML("beforeend", `<div class="myres">${Object.entries(RES).map(([k, [name, icon]]) => `<div title="${name}">${icon}<b>${me.res[k]}</b><span class="prod">${me.prod[k] >= 0 ? "+" : ""}${me.prod[k]}</span></div>`).join("")}</div>`);
  const mine = !S.over && !!(S.decision || S.actions.length);
  const others = S.waiting.filter(n => n !== me.name);
  let note = mine ? (S.decision ? "À vous de choisir" : "À vous de jouer") : S.over ? "" : "En attente de " + (others.join(", ") || S.players[S.turn].name);
  if (S.offline.length) note += ` · Déconnecté : ${S.offline.join(", ")}`;
  header.insertAdjacentHTML("beforeend", `<div class="tools"><button onclick="openLog()">📜 Journal</button>${S.host ? '<button onclick="saveWindow()">💾 Sauvegarder</button>' : ""}</div>`);
  if (note) header.insertAdjacentHTML("afterend", `<div class="notice ${mine ? "mine" : ""}">${esc(note)}</div>`);
  $("#side").insertAdjacentHTML("beforeend", `<div class="game-buttons">${S.host ? '<button onclick="showInvite()">Code / QR</button><button onclick="saveWindow()">💾 Sauvegarder</button><button onclick="newGameScreen()">Retour au salon</button>' : '<button onclick="confirm(\'Quitter la partie ?\') && leave()">Quitter</button>'}</div>`);
  drawNav();
  scrollTo(0, y);
};

/* ---------- balayage du pouce entre les onglets ---------- */
let touch = null;
addEventListener("touchstart", e => {
  const t = e.touches[0];
  touch = e.touches.length === 1 && S && !$("#overlay").innerHTML && !$("#zoom").innerHTML ? {x: t.clientX, y: t.clientY, at: Date.now()} : null;
}, {passive: true});
addEventListener("touchend", e => {
  if (!touch) return;
  const t = e.changedTouches[0], dx = t.clientX - touch.x, dy = t.clientY - touch.y;
  const quick = Date.now() - touch.at < 700;
  touch = null;
  if (!quick || Math.abs(dx) < 60 || Math.abs(dx) < 2 * Math.abs(dy)) return;  // défilement ou simple appui
  const i = VIEWS.findIndex(([k]) => k === document.body.dataset.view), next = VIEWS[i + (dx < 0 ? 1 : -1)];
  if (next) show(next[0]);
}, {passive: true});

if (window.Native) home();
