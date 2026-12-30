/* Version téléphone : le jeu passe par l'application (Bluetooth) au lieu du serveur web. */
let local = null;          // fenêtre propre à ce téléphone (accueil, salon, sauvegardes)
let lobby = null, wasMine = false, code = "", hybrid = false;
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
  if (path === "answer" || path === "act") body = {...body, move: S.move, seat: S.viewer};
  if (path === "load") { local = null; forgetFeed(); }
  send({type: "req", path, body});
};

function show(view) {
  document.body.dataset.view = view;
  drawNav();
  scrollTo(0, 0);
  if ($("#log")) $("#log").scrollTop = 1e9;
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
  local = "home"; S = null; lobby = null; hybrid = false; veil = false; resume = null; forgetFeed();
  $("#app").innerHTML = ""; drawNav();
  modal(`<h2>Mars</h2>${message ? `<p>${esc(message)}</p>` : ""}<div class="opts">
    <input id="me" placeholder="Votre nom" maxlength="20" value="${esc(myName)}">
    <button class="primary" onclick="createGame()">Créer une partie (hôte)</button>
    <button onclick="joinList()">Rejoindre une partie</button>
    <button onclick="myName = $('#me').value.trim() || myName; loadWindow()">📂 Mes sauvegardes</button>
    </div>`);
}
function readName() {
  myName = ($("#me")?.value || myName).trim();
  if (!myName) { alertBox("Entrez votre nom."); return false; }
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
  if (!/^\d{4}$/.test(value.trim())) return alertBox("Le code a 4 chiffres.");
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
  const typed = $("#localname")?.value || "", typing = document.activeElement?.id === "localname";
  const list = lobby.players.map((n, i) => `<p class="lobbyname" style="color:${COLORS[i]}">${lobby.mine.includes(i) ? `<button class="swatch" title="Choisir la couleur" style="background:${COLORS[i]}" onclick="lobbyColor(${i})">🎨</button>` : `<span class="swatch" style="background:${COLORS[i]}"></span>`}<b>${esc(n)}${lobby.mine.includes(i) ? lobby.mine.length > 1 ? " 📱" : " (vous)" : ""}</b></p>`).join("");
  modal(`<h2>Salon — ${lobby.players.length} joueur(s) sur 5</h2>${lobby.host ? invite() : ""}${list}${lobby.host ? resumeHTML() : ""}${hybridHTML()}<div class="opts">${lobby.host ? `
    <label><input type="checkbox" ${options.prelude ? "checked" : ""} onchange="options.prelude=this.checked"> Avec les préludes</label>
    <label><input type="checkbox" ${options.draft ? "checked" : ""} onchange="options.draft=this.checked"> Draft des cartes</label>
    ${setupHTML()}
    ${banButton()}
    <button class="primary" onclick="startGame()">Commencer la partie</button>
    <button onclick="loadWindow()">📂 Sauvegardes</button>` : "<p>En attente de l'hôte…</p>"}
    <button onclick="leave()">Quitter</button></div>`);
  const field = $("#localname");
  if (field) { field.value = typed; if (typing) field.focus(); }
}
function lobbyColor(i) {
  pickColor(lobby.players[i], lobby.colors[i], lobby.colors, color => api("color", {index: lobby.mine.indexOf(i), color}));
}
/* ---------- mode hybride : plusieurs joueurs se passent ce téléphone ---------- */
const localNames = () => lobby.mine.map(i => lobby.players[i]);
function hybridHTML() {
  const on = hybrid || lobby.mine.length > 1, names = localNames();
  return `<div class="hybrid ${on ? "on" : ""}"><label><input type="checkbox" ${on ? "checked" : ""} onchange="setHybrid(this.checked)"> <span><b>📱 Mode hybride</b><small>Plusieurs joueurs se passent cet appareil</small></span></label>
    ${on ? names.map((n, i) => `<div class="localrow"><b style="color:${COLORS[lobby.mine[i]]}">${esc(n)}</b>${i ? `<button onclick="removeLocal(${i})">Retirer</button>` : "<small>vous</small>"}</div>`).join("")
      + (lobby.players.length < 5 ? `<div class="localrow"><input id="localname" maxlength="20" placeholder="Nom du joueur à ajouter"><button class="primary" onclick="addLocal()">Ajouter</button></div>` : "<small>La partie est complète.</small>") : ""}</div>`;
}
function setHybrid(on) {
  hybrid = on;
  if (!on && lobby.mine.length > 1) api("locals", {names: localNames().slice(0, 1)}); else drawLobby();
}
function addLocal() {
  const name = $("#localname").value.trim();
  if (!name) return alertBox("Entrez le nom du joueur à ajouter.");
  $("#localname").value = "";
  api("locals", {names: [...localNames(), name]});
}
function removeLocal(i) { api("locals", {names: localNames().filter((_, k) => k !== i)}); }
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
  forgetFeed();
  api("new", {...options, banned: [...banned], ...setupBody()});
}

/* ---------- sauvegardes (sur le téléphone hôte) ---------- */
saveWindow = function () {
  local = "save";
  library({op: "list"});
  modal(`<h2>Sauvegarder la partie</h2><div class="opts"><input id="savename" maxlength="40" value="Partie génération ${S.generation}">
    <button class="primary" onclick="save()">Sauvegarder</button><button onclick="closeLocal()">Annuler</button></div>`);
};
save = async function () {
  const name = $("#savename").value;
  if (saves.some(s => s.name === name.trim()) && !await confirmBox("Remplacer la sauvegarde ?", "« " + name + " » existe déjà.", "Remplacer", "Annuler", "💾")) return;
  api("save", {name});
};
library = msg => Native.library(JSON.stringify(msg));
loadWindow = function () { local = "load"; opening = true; library({op: "list"}); };
canLoad = () => !S;  // en pleine partie, on repasse par le salon
closeSaves = () => closeLocal();
if (!window.PC) { saveFile = (name, text) => Native.saveFile(name, text); openFile = () => Native.openFile(); }
/* Reprendre depuis l'accueil : on ouvre d'abord un salon, la partie choisie attend les joueurs. */
let resume = null;
const loadHere = loadGame;
loadGame = function (i) {
  if (lobby) return loadHere(i);
  resume = saves[i];
  createGame();
};
function resumeHTML() {
  if (!resume) return "";
  const need = resume.humans, ready = lobby.players.length === need.length;
  return `<div class="save"><div><b>▶ ${esc(resume.name)}</b><small>${need.length} joueur(s) : ${esc(need.join(", "))}</small></div><button class="primary" ${ready ? "" : "disabled"} onclick="api('load', {name: resume.name})">${ready ? "Reprendre cette partie" : `${lobby.players.length} / ${need.length} joueurs`}</button></div>`;
}
newGameScreen = async function () {
  if (!S.host) return leave();
  if (S.over || await confirmBox("Retourner au salon ?", "La partie reprendra à sa dernière sauvegarde. Sauvegardez pour ne rien perdre.", "Retour au salon", "Annuler", "🚪")) api("quit");
};
async function quitGame() {
  if (await confirmBox("Quitter la partie ?", "Vous pourrez la rejoindre avec le même nom.", "Quitter", "Rester", "🚪")) leave();
}
/* Bouton retour d'Android : ferme ce qui est ouvert, sinon propose de quitter. */
async function onBack() {
  if (closeDialog) return closeDialog(false);
  if ($("#palette")) return $("#palette").remove();
  if ($("#zoom").innerHTML) return zoom();
  if ($("#bans")) return closeBans();
  if (local === "load") return closeSaves();
  if (!S && !lobby) return Native.quit();
  if (await confirmBox("Quitter le jeu ?", (S || lobby).host ? "La partie reprendra à sa dernière sauvegarde." : "Vous pourrez rejoindre la partie avec le même nom.", "Quitter", "Rester", "🚪")) Native.quit();
}

/* ---------- messages reçus ---------- */
function onNative(msg) {
  if (msg.type === "connected") {
    hello();
  } else if (msg.type === "qr") {
    const found = /^MARS:(\d{4})$/.exec(msg.text);
    const pc = /^MARS@((?:[0-9A-F]{2}:){5}[0-9A-F]{2})$/.exec(msg.text);
    if (found) joinCode(found[1]);
    else if (pc) { waiting("Connexion au PC…", "Le PC hôte doit garder sa fenêtre ouverte."); Native.join(pc[1]); }
    else alertBox("Ce QR code ne vient pas du jeu.");
  } else if (msg.type === "lobby") {
    lobby = msg;
    if (!S) useColors(lobby.colors);
    if (!S && local !== "load") drawLobby();
  } else if (msg.type === "state") {
    const prev = S, s = msg.data, flipped = s.mine.length > 1 && s.viewer !== S?.viewer, same = S && S.viewer === s.viewer && S.move === s.move && S.decision && s.decision && S.decision.title === s.decision.title;
    S = s; resume = null;
    useColors(S.colors);
    if (!same) { picks = []; picks2 = []; peek = false; }
    $("#palette")?.remove();
    if (flipped) { veil = !s.over; local = null; tab = "hand"; zoom(); closeDialog?.(false); }
    if (local === "home" || local === "lobby") local = null;
    if ($("#bans")) closeBans();
    const mine = !S.over && !!(S.decision || S.actions.length);
    if (mine && (!wasMine || flipped)) { Native.vibrate(); tab = "hand"; show(S.decision?.kind === "space" ? "board" : "hand"); }
    else if (flipped) show("hand");
    else if (S.decision?.kind === "space") show("board");
    wasMine = mine;
    render();
    celebrate(prev);
  } else if (msg.type === "quit") {
    S = null; wasMine = false; veil = false; $("#app").innerHTML = ""; drawNav(); forgetFeed();
  } else if (msg.type === "catalog") {
    gotCatalog(msg);
  } else if (msg.type === "library") {
    gotLibrary(msg);
  } else if (msg.type === "file") {
    gotFile(msg.name, msg.text);
  } else if (msg.type === "saved") {
    modal(`<h2>Partie sauvegardée</h2><p>${esc(msg.name)}</p><button class="primary" onclick="closeLocal()">Continuer</button>`);
  } else if (msg.type === "error") {
    alertBox(msg.error);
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
  const me = S.players[S.viewer], header = $("#app > header");
  header.insertAdjacentHTML("beforeend", `<div class="myres">${Object.entries(RES).map(([k, [name, icon]]) => `<div title="${name}">${icon}<b>${me.res[k]}</b><span class="prod">${me.prod[k] >= 0 ? "+" : ""}${me.prod[k]}</span></div>`).join("")}</div>`);
  const mine = !S.over && !!(S.decision || S.actions.length);
  const others = S.waiting.filter(n => n !== me.name);
  let note = mine ? (S.decision ? "À vous de choisir" : "À vous de jouer") : S.over ? "" : "En attente de " + (others.join(", ") || S.players[S.turn].name);
  if (S.offline.length) note += ` · Déconnecté : ${S.offline.join(", ")}`;
  if (note) header.insertAdjacentHTML("afterend", `<div class="notice ${mine ? "mine" : ""}">${esc(note)}</div>`);
  if (S.mine.length > 1) header.insertAdjacentHTML("afterend", `<div class="seats"><small>📱 Cet appareil</small>${S.mine.map(i => `<button class="${i === S.viewer ? "on" : ""}" style="--pc:${COLORS[i]}" ${i === S.viewer ? "" : `onclick="api('view', {seat: ${i}})"`}>${esc(S.players[i].name)}</button>`).join("")}</div>`);
  $("#side").insertAdjacentHTML("beforeend", `<div class="game-buttons">${S.host ? '<button onclick="showInvite()">Code / QR</button><button onclick="saveWindow()">💾 Sauvegarder</button><button onclick="loadWindow()">📂 Sauvegardes</button><button onclick="newGameScreen()">Retour au salon</button>' : '<button onclick="quitGame()">Quitter</button>'}</div>${S.host ? `<p class="autosave">${autosaveText()}</p>` : ""}`);
  drawNav();
  fitHeader();  // la barre a grandi avec les ressources : les bulles se placent dessous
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


/* dans le salon, les réglages se redessinent avec le salon */
redrawSetup = function () { if (local === "lobby" && lobby?.host) drawLobby(); };
if (window.Native) home();
