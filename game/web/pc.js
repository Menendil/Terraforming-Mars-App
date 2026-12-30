/* PC : le Bluetooth est géré par le programme (link.py) ; la page lui parle en HTTP. */
let calls = Promise.resolve(), address = "";
const native = (call, ...args) => {   // l'une après l'autre, dans l'ordre
  calls = calls.then(() => fetch("/pc", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({call, args})}))
    .catch(() => alertBox("Le programme Mars ne répond plus. Relancez-le."));
  return true;
};
window.Native = {
  startHost: value => native("start_host", value), find: value => native("find", value), join: value => native("join", value),
  send: line => native("send", line), leave: () => native("leave"), library: line => native("library", line), vibrate() { document.title = "● À vous — Mars"; }
};
addEventListener("focus", () => document.title = "Mars");
addEventListener("pointerdown", () => document.title = "Mars");

const phoneHome = home;
home = function (message) {
  phoneHome(message);
  $("#overlay .opts").insertAdjacentHTML("beforeend", `<button onclick="location.href='/'">Jouer seulement sur ce PC</button>`);
};
joinList = function () {
  if (!readName()) return;
  modal(`<h2>Rejoindre un téléphone</h2><p><small>Le téléphone hôte affiche un code à 4 chiffres sous son QR code.</small></p><div class="opts">
    <input id="code" inputmode="numeric" maxlength="4" placeholder="Code à 4 chiffres"><button class="primary" onclick="joinCode($('#code').value)">Rejoindre</button>
    <button onclick="pairedList()">Choisir parmi les appareils appairés à ce PC</button><button onclick="home()">Retour</button></div>`);
};
pairedList = function () { waiting("Appareils appairés…", ""); native("devices"); };
function drawDevices(list) {
  devices = list;
  modal(`<h2>Quel est l'appareil de l'hôte ?</h2><div class="opts">${list.map((d, i) => `<button onclick="join(${i})">${esc(d.name || d.address)}</button>`).join("") || "<p>Aucun appareil appairé. Appairez le téléphone dans les paramètres Bluetooth de Windows.</p>"}
    <button onclick="joinList()">Retour</button></div>`);
}
invite = function () {
  const qr = qrcode(0, "M");
  qr.addData("MARS@" + address);
  qr.make();
  return `<div class="qr">${qr.createSvgTag({cellSize: 4, margin: 0, scalable: true})}</div>
    <small>Sur chaque téléphone : Rejoindre → Scanner le QR code (application 1.5 ou plus récente).<br>Si cela ne marche pas : appairez le téléphone avec ce PC, puis Rejoindre → Choisir parmi les appareils appairés.</small>`;
};

const events = new EventSource("/events");
events.onmessage = e => {
  const msg = JSON.parse(e.data);
  if (msg.type === "replaced") {
    events.close();
    S = null; $("#app").innerHTML = "";
    modal("<h2>Partie ouverte dans un autre onglet</h2><p>Vous pouvez fermer celui-ci.</p>");
  } else if (msg.type === "devices") drawDevices(msg.devices);
  else {
    if (msg.address) { address = msg.address; code = msg.code; }
    if (msg.type !== "hosting") onNative(msg);
  }
};
home();
