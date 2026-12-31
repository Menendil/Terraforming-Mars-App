let veilTimer, S = null, picks = [], picks2 = [], tab = "hand", veil = false, seen = null, peek = false;
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const COLORS = [0, 1, 2, 3, 4].map(i => `var(--p${i})`);

/* ---------- couleurs des joueurs : --p0 à --p4 suivent la palette ---------- */
const PALETTE = [["Rouge", "#e8495a"], ["Jaune", "#f4c542"], ["Bleu ciel", "#4fc3f7"], ["Vert", "#7fd36b"], ["Violet", "#c58cff"],
  ["Orange", "#ff8a3c"], ["Rose", "#ffa3d1"], ["Blanc", "#ffffff"], ["Turquoise", "#2ec4b0"], ["Bleu", "#5b8dff"],
  ["Citron vert", "#c3f03c"], ["Caramel", "#c98f55"], ["Fuchsia", "#ff4fd0"], ["Gris", "#a9b4c2"], ["Émeraude", "#23a866"],
  ["Pêche", "#ffc2a8"], ["Menthe", "#a5f2d8"], ["Indigo", "#8f7bff"], ["Sable", "#e6dca0"], ["Brique", "#c4603c"]];
function useColors(list) {
  list.forEach((c, i) => document.documentElement.style.setProperty("--p" + i, PALETTE[c][1]));
}
/* Fenêtre de choix : une couleur déjà prise par un autre n'est pas proposée. */
function pickColor(name, current, taken, done) {
  const box = Object.assign(document.createElement("div"), {id: "palette"});
  box.innerHTML = `<div class="ask"><h2>Couleur de ${esc(name)}</h2><div class="swatches">${PALETTE.map(([label, hex], i) => `<button data-c="${i}" title="${label}" aria-label="${label}" style="background:${hex}" class="${i === current ? "on" : ""}" ${taken.includes(i) && i !== current ? "disabled" : ""}>${i === current ? "✓" : taken.includes(i) ? "✕" : ""}</button>`).join("")}</div>
    <div class="askbuttons"><button data-close="1">Fermer</button></div></div>`;
  box.onclick = e => {
    if (e.target === box || e.target.dataset.close) return box.remove();
    if (e.target.dataset.c && !e.target.disabled) { box.remove(); done(+e.target.dataset.c); }
  };
  document.body.append(box);
}

async function api(path, body) {
  const r = await fetch("/api/" + path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const data = await r.json();
  if (!r.ok) return alertBox(data.error);
  if (path === "new" || path === "load") forgetFeed();
  const prev = S;
  S = data.none ? null : data;
  if (S) useColors(S.colors);
  picks = []; picks2 = []; peek = false;
  // En partie à deux, on cache l'écran quand la main change de joueur.
  if (S && !S.solo && !S.over) { if (seen !== null && seen !== S.viewer) { veil = true; tab = "hand"; clearTimeout(veilTimer); veilTimer = setTimeout(() => { veil = false; renderOverlay(); showDrawn(); }, 1000); } seen = S.viewer; }
  render();
  celebrate(prev);
}
/* ---------- questions et messages, dans le style du jeu ---------- */
let closeDialog = null;
function confirmBox(title, text = "", ok = "Confirmer", no = "Annuler", icon = "❔") {
  closeDialog?.(false);
  return new Promise(done => {
    const box = Object.assign(document.createElement("div"), {id: "dialog"});
    box.innerHTML = `<div class="ask" role="alertdialog" aria-modal="true"><div class="askicon">${icon}</div><h2>${esc(title)}</h2>${text ? `<p>${esc(text)}</p>` : ""}
      <div class="askbuttons">${no ? `<button data-v="0">${esc(no)}</button>` : ""}<button class="primary" data-v="1">${esc(ok)}</button></div></div>`;
    closeDialog = answer => { closeDialog = null; box.remove(); done(answer); };
    box.onclick = e => {
      if (e.target === box) closeDialog(false);
      else if (e.target.dataset.v) closeDialog(e.target.dataset.v === "1");
    };
    document.body.append(box);
    box.querySelector(".primary").focus();
  });
}
const alertBox = text => confirmBox(text, "", "OK", "", "ℹ️");

const act = async ({auto, usable, rates, ways, heat, ...action}) => {
  if (ways?.length && action.payment === undefined && action.choice === undefined) return chooseWay({...action, ways});
  if (heat && !await heatBox(heat)) return;
  // Passer et finir son tour sont définitifs : on demande confirmation.
  if (action.type === "pass" && !await confirmBox("Passer pour cette génération ?", "Vous ne jouerez plus avant la génération suivante.", "Passer", "Continuer à jouer", "⏭️")) return;
  if (action.type === "end" && !await confirmBox("Finir votre tour ?", "La main passe au joueur suivant.", "Finir mon tour", "Annuler", "✋")) return;
  return api("act", {action});
};
const heatBox = n => confirmBox("Payer en partie avec votre chaleur ?", `Il vous manque des M€ : ${n} chaleur seront dépensées (1 M€ chacune).`, "Payer", "Annuler", ICON.heat || "🔥");
const answer = async p => {
  const price = S.decision.price, yes = p.length && !/^(Non|Terminer)/.test(S.decision.options[p[0]]?.label || "");
  if (price && yes) {
    const short = price.cost * (price.each ? p.length : 1) - S.players[S.decision.player].res.megacredits;
    if (short > 0 && !await heatBox(short)) return;
  }
  for (const i of p) if (S.decision.options[i]?.card) chosenCards.add(S.decision.options[i].card.name);   // choisie, donc pas « piochée »
  return api("answer", {picks: p});
};

/* ---------- icônes originales ---------- */
const badge = (bg, inner) => `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="${bg}" stroke="#fff8" />${inner}</svg>`;
const TAG = {
  building: badge("#8a5a32", '<path d="M5 18V11l7-5 7 5v7h-5v-4h-4v4z" fill="#fff"/>'),
  space: badge("#222a44", '<path d="M12 4l3 7 5 2-6 1-2 6-2-6-6-1 5-2z" fill="#ffd34d"/>'),
  science: badge("#e8e8f4", '<path d="M10 5h4v5l4 8H6l4-8z" fill="#5b4bb5"/>'),
  power: badge("#6b2d8f", '<path d="M13 3L7 13h4l-1 8 7-11h-4z" fill="#ffe14d"/>'),
  earth: badge("#2471c4", '<path d="M6 8c4-3 6 1 4 3s1 3-1 5-4-4-3-8zM14 6c3 1 5 4 4 6s-4 0-3-2-2-3-1-4z" fill="#5fc46a"/>'),
  jovian: badge("#b56a2a", '<circle cx="12" cy="12" r="5" fill="#f3d3a0"/><ellipse cx="12" cy="12" rx="9" ry="3" fill="none" stroke="#fff" stroke-width="1.5" transform="rotate(-20 12 12)"/>'),
  plant: badge("#3f9b4f", '<path d="M6 17C5 9 11 5 19 5c0 8-4 13-11 11l-3 3z" fill="#d8f5a2"/>'),
  microbe: badge("#8bbf2e", '<circle cx="9" cy="10" r="4" fill="#eaffc4"/><circle cx="15" cy="15" r="3" fill="#eaffc4"/><circle cx="16" cy="8" r="2" fill="#eaffc4"/>'),
  animal: badge("#2f7f7a", '<circle cx="7" cy="10" r="2.2" fill="#fff"/><circle cx="12" cy="7" r="2.2" fill="#fff"/><circle cx="17" cy="10" r="2.2" fill="#fff"/><path d="M7 17c0-7 10-7 10 0-2 2-3 0-5 0s-3 2-5 0z" fill="#fff"/>'),
  city: badge("#76808c", '<path d="M5 19v-8h4V6h6v7h4v6z" fill="#fff"/>'),
  wild: badge("#666", '<text x="12" y="17" text-anchor="middle" font-size="14" fill="#fff" font-weight="bold">?</text>'),
  venus: badge("#3aa5c9", '<circle cx="12" cy="9" r="4.5" fill="none" stroke="#fff" stroke-width="2.400"/><path d="M12 13.500V21M8.500 17.500h7" stroke="#fff" stroke-width="2.400"/>'),
  event: badge("#d3503c", '<path d="M12 4l2 5 6-1-4 4 4 5-6-1-2 5-2-5-6 1 4-5-4-4 6 1z" fill="#ffe9b0"/>')
};
const RES = {
  megacredits: ["M€", '<svg viewBox="0 0 24 24"><rect x="2" y="2" width="20" height="20" rx="4" fill="#e8b43c"/><text x="12" y="17" text-anchor="middle" font-size="12" font-weight="800" fill="#3a2400">M€</text></svg>'],
  steel: ["Acier", '<svg viewBox="0 0 24 24"><path d="M3 17l4-9h10l4 9z" fill="#a9713f"/><path d="M7 8h10l-2 4H9z" fill="#d29a63"/></svg>'],
  titanium: ["Titane", '<svg viewBox="0 0 24 24"><path d="M12 2l9 8-9 12-9-12z" fill="#7b8696"/><path d="M12 2l4 8-4 12-4-12z" fill="#c8d2e0"/></svg>'],
  plants: ["Plantes", '<svg viewBox="0 0 24 24"><path d="M4 20C3 9 10 4 21 4c0 11-6 16-14 14z" fill="#53b957"/><path d="M5 20L16 9" stroke="#1f5d28" stroke-width="2"/></svg>'],
  energy: ["Énergie", '<svg viewBox="0 0 24 24"><path d="M14 2L5 14h6l-1 8 9-13h-6z" fill="#c46be8"/></svg>'],
  heat: ["Chaleur", '<svg viewBox="0 0 24 24"><path d="M12 2c1 6 7 7 7 13a7 7 0 01-14 0c0-4 3-5 3-8 3 2 3 4 3 5 2-2 2-6 1-10z" fill="#f4682f"/></svg>']
};

/* ---------- illustrations des cartes (générées, une variante par nom) ---------- */
let artSeq = 0;
function art(c) {
  let h = 0; for (const ch of c.name) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const r = n => (h = (h * 1103515245 + 12345) >>> 0) % n;
  const main = c.tags[0] || (c.type === "event" ? "event" : "building");
  const sky = {space:["#0b1030","#3a2a66"], jovian:["#120f2a","#6b3a2a"], science:["#1d2150","#4b7bb0"], plant:["#7fc7d9","#e6f2b8"], animal:["#86c5e8","#f4e7b5"], microbe:["#12352c","#4f9a5a"], power:["#2a1244","#b0508a"], earth:["#071a3a","#1f5a96"], city:["#f29a63","#5a2d4e"], venus:["#5ab7d6","#f1d27a"], building:["#f4b183","#9b4a3a"], wild:["#333","#777"], event:["#3a0d10","#e2662f"]}[main];
  const id = "g" + h.toString(36) + "-" + ++artSeq;
  let s = `<svg class="art" viewBox="0 0 170 74" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="${sky[0]}"/><stop offset="1" stop-color="${sky[1]}"/></linearGradient></defs><rect width="170" height="74" fill="url(#${id})"/>`;
  if (["space","jovian","earth","science","power","event"].includes(main)) for (let i = 0; i < 16; i++) s += `<circle cx="${r(170)}" cy="${r(45)}" r="${1 + r(2) / 2}" fill="#fff" opacity=".7"/>`;
  const x = 45 + r(80);
  const ground = col => `<path d="M0 ${56 + r(8)} Q${40 + r(30)} ${44 + r(10)} 90 ${58 + r(6)} T170 ${54 + r(8)} V74 H0z" fill="${col}"/>`;
  if (main === "building" || main === "city") { s += ground("#7c3426"); for (let i = 0; i < 4; i++) { const bx = 20 + i * 34 + r(12), bh = 14 + r(26); s += main === "city" || r(2) ? `<rect x="${bx}" y="${62 - bh}" width="${12 + r(8)}" height="${bh}" fill="#e9dccb"/><rect x="${bx + 3}" y="${66 - bh}" width="4" height="5" fill="#f4b942"/>` : `<path d="M${bx} 62a14 14 0 0128 0z" fill="#cfe8ef" stroke="#567" />`; } }
  else if (main === "space") s += ground("#5b2a3c") + `<g transform="translate(${x} 32) rotate(${20 + r(40)})"><path d="M0-22c9 9 9 22 4 32h-8c-5-10-5-23 4-32z" fill="#e8edf5"/><circle cy="-6" r="4" fill="#3d7ed0"/><path d="M-4 10l-6 8 6-2zM4 10l6 8-6-2z" fill="#d3503c"/><path d="M-3 12l3 14 3-14z" fill="#ffb02e"/></g>`;
  else if (main === "jovian") s += `<circle cx="${x}" cy="36" r="${22 + r(8)}" fill="#d99a5b"/><path d="M${x-28} 30q28 8 56 0M${x-28} 42q28 8 56 0" stroke="#8d4f2f" stroke-width="4" fill="none" opacity=".7"/><ellipse cx="${x}" cy="36" rx="48" ry="8" fill="none" stroke="#f3dcb4" stroke-width="3" transform="rotate(${-10 - r(20)} ${x} 36)"/><circle cx="${r(40) + 10}" cy="${12 + r(20)}" r="5" fill="#bbb"/>`;
  else if (main === "earth") s += `<circle cx="${x}" cy="40" r="28" fill="#2f86d6"/><path d="M${x-18} 25q14-9 18 2t-8 14q-10 2-10-16zM${x+6} 40q16-6 18 4t-12 16q-10-8-6-20z" fill="#57b368"/><ellipse cx="${x-4}" cy="34" rx="20" ry="3" fill="#fff" opacity=".6"/>`;
  else if (main === "science") s += ground("#33244c") + `<g transform="translate(${x} 38)" fill="none" stroke="#bfe8ff" stroke-width="2"><ellipse rx="30" ry="10"/><ellipse rx="30" ry="10" transform="rotate(60)"/><ellipse rx="30" ry="10" transform="rotate(120)"/><circle r="6" fill="#ffd34d" stroke="none"/></g>`;
  else if (main === "power") { s += ground("#3b1d3a"); for (let i = 0; i < 3; i++) { const tx = 30 + i * 52 + r(14), ty = 24 + r(14); s += `<path d="M${tx} ${ty}V66" stroke="#eee" stroke-width="3"/><g stroke="#eee" stroke-width="3"><path d="M${tx} ${ty}l0-14M${tx} ${ty}l12 8M${tx} ${ty}l-12 8"/></g>`; } s += `<path d="M${x} 4l-10 24h8l-4 20 16-28h-9z" fill="#ffe14d"/>`; }
  else if (main === "plant") { s += ground("#4f8a3a"); for (let i = 0; i < 6; i++) { const tx = 10 + i * 28 + r(14), th = 16 + r(24); s += `<path d="M${tx} 66v-${th/2}" stroke="#6b4226" stroke-width="3"/><path d="M${tx-10} ${66-th/2}L${tx} ${56-th}L${tx+10} ${66-th/2}z" fill="${["#2f7d3c","#3f9b4f","#6cb648"][r(3)]}"/>`; } }
  else if (main === "animal") s += ground("#8aaa4a") + `<g transform="translate(${x} 44)" fill="#5a3a2a"><ellipse rx="20" ry="11"/><circle cx="19" cy="-10" r="8"/><path d="M15-17l-1-9 7 6zM-14 6v16h5V8zM8 8v14h5V6zM-19-3q-14-6-11-14 6 8 14 8z"/><circle cx="22" cy="-11" r="1.6" fill="#fff"/></g>`;
  else if (main === "microbe") for (let i = 0; i < 7; i++) { const cx = 15 + r(140), cy = 10 + r(54), rr = 6 + r(12); s += `<circle cx="${cx}" cy="${cy}" r="${rr}" fill="#b7ef7a" opacity=".55" stroke="#eaffc4"/><circle cx="${cx+2}" cy="${cy-2}" r="${rr/3}" fill="#3d7a35"/>`; }
  else if (main === "venus") s += `<ellipse cx="${x}" cy="26" rx="26" ry="14" fill="#f6ead0" stroke="#a9843f" stroke-width="2"/><path d="M${x-12} 38l4 10h16l4-10" fill="#7b8696"/>` + [0, 1, 2].map(i => `<ellipse cx="${20 + i * 60 + r(20)}" cy="${56 + r(12)}" rx="34" ry="8" fill="#fff" opacity=".55"/>`).join("");
  else s += ground("#5a1f1a") + `<path d="M${x+55} 0L${x} 46l10 6z" fill="#ffd27a" opacity=".8"/><path d="M${x-22} 56l12-8-3-14 12 9 9-15 3 17 15-6-8 14 14 8z" fill="#ffb02e"/><circle cx="${x}" cy="50" r="8" fill="#fff0c0"/>`;
  return s + "</svg>";
}

/* ---------- effets dessinés en icônes ---------- */
const svg = (inner, cls = "ic") => `<svg class="${cls}" viewBox="0 0 24 24">${inner}</svg>`;
const hex = (fill, inner) => svg(`<path d="M12 1l10 5.5v11L12 23 2 17.500v-11z" fill="${fill}" stroke="#3a2418" stroke-width="1.200"/>${inner}`);
const ICON = {
  temperature: svg('<path d="M9 4a3 3 0 016 0v9a6 6 0 11-6 0z" fill="#fff" stroke="#5a3a2a" stroke-width="1.500"/><circle cx="12" cy="17" r="3.500" fill="#e0452f"/><path d="M12 17V7" stroke="#e0452f" stroke-width="2.500"/>'),
  oxygen: svg('<circle cx="12" cy="12" r="11" fill="#d7f0f5" stroke="#3f8f9f" stroke-width="1.500"/><text x="12" y="16" text-anchor="middle" font-size="11" font-weight="800" fill="#1d5560">O₂</text>'),
  venus: TAG.venus.replace("<svg ", '<svg class="ic" '),
  floater: svg('<ellipse cx="12" cy="9" rx="10" ry="6" fill="#f3d27a" stroke="#8a6210" stroke-width="1.500"/><path d="M8 15l1 5h6l1-5" fill="#7b8696"/>'),
  asteroid: svg('<path d="M4 9l5-6 8 2 4 7-4 8-9 1-5-6z" fill="#8d8078" stroke="#4b423d" stroke-width="1.500"/><circle cx="10" cy="10" r="2" fill="#5f554f"/><circle cx="15" cy="15" r="1.500" fill="#5f554f"/>'),
  colony: svg('<rect x="3" y="3" width="18" height="18" rx="4" fill="#e9dccb" stroke="#5a3a2a" stroke-width="1.500"/><path d="M6 17a6 6 0 0112 0z" fill="#3577c9"/>'),
  fleet: svg('<path d="M12 2c4 4 4 10 2 14h-4C8 12 8 6 12 2zM8 13l-4 6 6-2M16 13l4 6-6-2" fill="#d9e2ee" stroke="#4a5568"/>'),
  delegate: svg('<circle cx="12" cy="7" r="4.500" fill="#f6e7c8" stroke="#5a3a2a" stroke-width="1.500"/><path d="M4 22c0-7 4-9 8-9s8 2 8 9z" fill="#f6e7c8" stroke="#5a3a2a" stroke-width="1.500"/>'),
  influence: svg('<path d="M12 2l9 5v6c0 5-4 8-9 9-5-1-9-4-9-9V7z" fill="#8a5bd6" stroke="#fff" stroke-width="1.200"/><path d="M12 7v9M8 11h8" stroke="#fff" stroke-width="2"/>'),
  ocean: hex("#2f86d6", '<path d="M5 10q3.500-4 7 0t7 0M5 16q3.500-4 7 0t7 0" stroke="#fff" fill="none" stroke-width="2"/>'),
  greenery: hex("#3f9b4f", '<path d="M12 4l6 9h-4v2l4 4H6l4-4v-2H6z" fill="#d8f5a2"/>'),
  city: hex("#8f939c", '<path d="M6 18v-7h4V6h5v7h3v5z" fill="#fff"/>'),
  tile: hex("#c98f45", '<path d="M12 6l2 4 5 .500-4 3 1 5-4-3-4 3 1-5-4-3 5-.500z" fill="#fff2b0"/>'),
  tr: svg('<rect x="1" y="3" width="22" height="18" rx="5" fill="#e07b2f"/><text x="12" y="16" text-anchor="middle" font-size="10" font-weight="800" fill="#fff">NT</text>'),
  card: svg('<rect x="5" y="2" width="14" height="20" rx="2" fill="#fff8e8" stroke="#5a3a2a" stroke-width="1.500"/><text x="12" y="17" text-anchor="middle" font-size="12" font-weight="800" fill="#5a3a2a">?</text>'),
  animal: TAG.animal.replace("<svg ", '<svg class="ic" '), microbe: TAG.microbe.replace("<svg ", '<svg class="ic" '),
  science: TAG.science.replace("<svg ", '<svg class="ic" '),
  fighter: svg('<path d="M12 2l4 10 6 6-8-2-2 6-2-6-8 2 6-6z" fill="#55627a"/>'),
  resource: svg('<rect x="4" y="4" width="16" height="16" rx="3" fill="#b9a5a8"/><text x="12" y="17" text-anchor="middle" font-size="13" fill="#271a17">✱</text>')
};
const tagIcon = t => TAG[t].replace("<svg ", '<svg class="ic" ');
const resIcon = (r, label) => r === "megacredits" && label !== undefined
  ? svg(`<rect x="1" y="1" width="22" height="22" rx="5" fill="#f2c14a" stroke="#8a6210" stroke-width="1.500"/><text x="12" y="17" text-anchor="middle" font-size="13" font-weight="800" fill="#3a2400">${label}</text>`)
  : RES[r][1].replace("<svg ", '<svg class="ic" ');
const item = html => `<span class="it">${html}</span>`;
const many = (icon, n) => n > 0 && n <= 3 ? icon.repeat(n) : `<b>${n}</b>${icon}`;
const prodBox = html => html ? `<span class="prod" title="Production">${html}</span>` : "";

function amount(res, v) {
  if (typeof v === "number") {
    const sign = v < 0 ? "<b>−</b>" : "", n = Math.abs(v);
    return item(sign + (res === "megacredits" ? resIcon(res, n) : many(resIcon(res), n)));
  }
  let per = tagIcon("event");
  if (v.tag && TAG[v.tag]) per = tagIcon(v.tag);
  if (Array.isArray(v.tag)) per = v.tag.filter(t => TAG[t]).map(tagIcon).join("");
  if (v.cities) per = (v.tag ? per : "") + ICON.city;
  if (v.colonies) per = (v.tag || v.cities ? per : "") + ICON.colony;
  if (v.floaters) per = ICON.floater;
  const red = v.others || v.cities || v.all;
  return item(`${res === "megacredits" ? resIcon(res, v.each || 1) : resIcon(res)}<b>/</b>${v.per > 1 ? `<b>${v.per}</b>` : ""}<span class="${red ? "any" : ""}">${per}</span>`);
}

function effects(b) {
  if (!b) return "";
  if (b.or) return b.or.behaviors.map(effects).join('<em>ou</em>');
  const list = o => Object.entries(o || {}).map(([r, v]) => amount(r, v)).join("");
  let out = prodBox(list(b.production));
  const d = b.decreaseAnyProduction;
  if (d) out += prodBox(item(`<b>−</b><span class="any" title="N'importe quel joueur">${many(resIcon(d.type), d.count)}</span>`));
  out += list(b.stock);
  for (const [name, n] of Object.entries(b.global || {})) out += item(many(ICON[name], n));
  const politics = b.turmoil || {};
  if (politics.influenceBonus) out += item("<b>+1</b>" + ICON.influence);
  if (politics.sendDelegates) out += item(typeof politics.sendDelegates.count === "object" ? ICON.delegate + "<b>/</b>" + ICON.colony : many(ICON.delegate, politics.sendDelegates.count));
  const col = b.colonies || {};
  if (col.buildColony) out += item(ICON.colony);
  if (col.addTradeFleet) out += item("<b>+</b>" + ICON.fleet);
  if (col.tradeOffset) out += item(ICON.fleet + `<b>: +${col.tradeOffset}</b>`);
  if (col.tradeDiscount) out += item(ICON.fleet + "<b>: −1</b>");
  if (b.tr) out += item(many(ICON.tr, b.tr));
  if (b.ocean) out += item(many(ICON.ocean, b.ocean.count || 1));
  if (b.greenery) out += item(ICON.greenery);
  if (b.city) out += item(ICON.city);
  if (b.tile) out += item(ICON.tile);
  const dc = b.drawCard;
  if (dc !== undefined) out += item(typeof dc === "number" ? many(ICON.card, dc) : (typeof dc.count === "object" ? ICON.card + "<b>/</b>" + (dc.count.per > 1 ? `<b>${dc.count.per}</b>` : "") + tagIcon(dc.count.tag) : many(ICON.card, dc.count || 1)) + (dc.tag ? tagIcon(dc.tag) : "") + (dc.keep ? `<small>garde ${dc.keep}</small>` : "") + (dc.pay ? "<small>achat</small>" : ""));
  if (b.removeAnyPlants) out += item(`<b>−</b><span class="any">${many(resIcon("plants"), b.removeAnyPlants)}</span>`);
  const several = (icon, n) => typeof n === "object" ? icon + "<b>/</b>" + (n.tag ? tagIcon(n.tag) : "") : many(icon, n || 1);
  if (b.addResources) out += item("<b>+</b>" + several(ICON.resource, b.addResources));
  for (const a of [].concat(b.addResourcesToAnyCard || [])) out += item("<b>+</b>" + several(ICON[String(a.type || "resource").toLowerCase()] || ICON.resource, a.count) + `<small>sur une carte</small>${a.tag ? tagIcon(a.tag) : ""}`);
  if (b.steelValue) out += item(resIcon("steel") + "<b>+1</b>" + resIcon("megacredits", 1));
  if (b.titaniumValue) out += item(resIcon("titanium") + "<b>+1</b>" + resIcon("megacredits", 1));
  if (b.greeneryDiscount) out += item(`<b>${8 - b.greeneryDiscount}</b>${resIcon("plants")}<b>→</b>${ICON.greenery}`);
  return out;
}

function actionIcons(a) {
  if (a.or) return a.or.behaviors.map(actionIcons).join('<em>ou</em>');
  let cost = Object.entries(a.spend || {}).map(([r, n]) => r === "resourcesHere" ? item(many(ICON.resource, n)) : RES[r] ? amount(r, n) : "").join("");
  const own = a.spend?.resourceFromAnyCard;
  if (own) cost = item(many(ICON[own.type.toLowerCase()] || ICON.resource, own.count || 1));
  const rm = a.removeResourcesFromAnyCard;
  if (rm) cost = item(`<span class="any">${ICON[rm.type.toLowerCase()]}</span>`);
  const rest = Object.fromEntries(Object.entries(a).filter(([k]) => !["spend", "removeResourcesFromAnyCard", "title"].includes(k)));
  return `<span class="act">${cost}<b class="arrow">➜</b>${effects(rest)}</span>`;
}

// Cartes dont les effets sont codés en Python (special.py) : leurs icônes sont décrites ici.
const R_ = (r, n) => amount(r, n), P_ = (r, n) => prodBox(amount(r, n));
const ON = (trigger, result) => `<span class="act">${trigger}<b class="arrow">:</b>${result}</span>`;
const ACT = (cost, result) => `<span class="act">${cost}<b class="arrow">➜</b>${result}</span>`;
const OR_ = (...x) => x.join("<em>ou</em>");
const ANY = html => `<span class="any">${html}</span>`;
const plus = (icon, n = 1) => item("<b>+</b>" + many(icon, n));
const lose = (r, n) => item("<b>−</b>" + ANY(r === "megacredits" ? resIcon(r, n) : many(resIcon(r), n)));
const tags_ = (...t) => t.map(tagIcon).join("");
const SPECIAL_ICONS = {
  "Arctic Algae": () => ON(ICON.ocean, R_("plants", 2)),
  "Herbivores": () => ON(ICON.greenery, plus(ICON.animal)),
  "Pets": () => ON(ANY(ICON.city), plus(ICON.animal)),
  "Rover Construction": () => ON(ANY(ICON.city), R_("megacredits", 2)),
  "Immigrant City": () => P_("energy", -1) + P_("megacredits", -2) + item(ICON.city) + ON(ANY(ICON.city), P_("megacredits", 1)),
  "Tharsis Republic": () => ON(ICON.city, R_("megacredits", 3)) + ON(ANY(ICON.city), P_("megacredits", 1)),
  "Decomposers": () => ON(tags_("animal", "plant", "microbe"), plus(ICON.microbe)),
  "Ecological Zone": () => item(ICON.tile) + ON(tags_("animal", "plant"), plus(ICON.animal)),
  "Optimal Aerobraking": () => ON(tags_("space", "event"), R_("megacredits", 3) + R_("heat", 3)),
  "Media Group": () => ON(tags_("event"), R_("megacredits", 3)),
  "Interplanetary Cinematics": () => ON(tags_("event"), R_("megacredits", 2)),
  "Mars University": () => ON(tags_("science"), item("<b>−</b>" + ICON.card + "<b>+</b>" + ICON.card)),
  "Olympus Conference": () => ON(tags_("science"), OR_(plus(ICON.science), item("<b>−</b>" + ICON.science + "<b>+</b>" + ICON.card))),
  "Viral Enhancers": () => ON(tags_("plant", "animal", "microbe"), OR_(R_("plants", 1), plus(ICON.resource))),
  "Standard Technology": () => ON("<small>projet standard</small>", R_("megacredits", 3)),
  "CrediCor": () => ON(item(resIcon("megacredits", "20+")), R_("megacredits", 4)),
  "Saturn Systems": () => ON(ANY(tags_("jovian")), P_("megacredits", 1)),
  "Point Luna": () => ON(tags_("earth"), item(ICON.card)),
  "Mining Guild": () => ON(resIcon("steel") + resIcon("titanium"), P_("steel", 1)),
  "Helion": () => ON(resIcon("heat"), resIcon("megacredits", "")),
  "ThorGate": () => ON("<small>centrale</small>", item("<b>−</b>" + resIcon("megacredits", 3))),
  "Vitor": () => ON("<small>carte à PV</small>", R_("megacredits", 3)),
  "United Nations Mars Initiative": () => ON(item(resIcon("megacredits", 3)), ICON.tr),
  "Robinson Industries": () => ON(item(resIcon("megacredits", 4)), prodBox(ICON.resource)),
  "Extreme-Cold Fungus": () => OR_(R_("plants", 1), plus(ICON.microbe, 2)),
  "Search For Life": () => ON(item(resIcon("megacredits", 1)), tags_("microbe") + "<b>?</b>" + plus(ICON.science)),
  "Power Infrastructure": () => ON(item("<b>X</b>" + resIcon("energy")), item("<b>X</b>" + resIcon("megacredits", ""))),
  "Insulation": () => prodBox(item("<b>−X</b>" + resIcon("heat"))) + prodBox(item("<b>+X</b>" + resIcon("megacredits", ""))),
  "Large Convoy": () => OR_(R_("plants", 5), plus(ICON.animal, 4)),
  "Imported Hydrogen": () => OR_(R_("plants", 3), plus(ICON.microbe, 3), plus(ICON.animal, 2)),
  "Local Heat Trapping": () => R_("heat", -5) + OR_(R_("plants", 4), plus(ICON.animal, 2)),
  "Moss": () => R_("plants", -1), "Nitrophilic Moss": () => R_("plants", -2),
  "Nitrogen-Rich Asteroid": () => OR_(P_("plants", 1), ON(many(tagIcon("plant"), 3), P_("plants", 4))),
  "Mining Rights": () => item(ICON.tile) + prodBox(OR_(resIcon("steel"), resIcon("titanium"))),
  "Mining Area": () => item(ICON.tile) + prodBox(OR_(resIcon("steel"), resIcon("titanium"))),
  "Industrial Center": () => item(ICON.tile),
  "Urbanized Area": () => P_("energy", -1) + item(ICON.city),
  "Noctis City": () => P_("energy", -1) + item(ICON.city),
  "Lava Tube Settlement": () => item(ICON.city),
  "Land Claim": () => item(ICON.tile),
  "Terraforming Ganymede": () => item(ICON.tr) + item(ICON.tr + "<b>/</b>" + tagIcon("jovian")),
  "Asteroid Mining Consortium": () => lose("titanium", 1).replace('class="it"', 'class="prod"') + P_("titanium", 1),
  "Great Escarpment Consortium": () => prodBox(lose("steel", 1)) + P_("steel", 1),
  "Energy Tapping": () => prodBox(lose("energy", 1)) + P_("energy", 1),
  "Power Supply Consortium": () => prodBox(lose("energy", 1)) + P_("energy", 1),
  "Hackers": () => prodBox(lose("megacredits", 2)),
  "Hired Raiders": () => OR_(R_("steel", 2), R_("megacredits", 3)),
  "Sabotage": () => OR_(lose("titanium", 3), lose("steel", 4), lose("megacredits", 7)),
  "Virus": () => OR_(item("<b>−</b>" + ANY(many(ICON.animal, 2))), lose("plants", 5)),
  "Flooding": () => item(ICON.ocean) + lose("megacredits", 4),
  "Robotic Workforce": () => prodBox(tags_("building") + "<b>×2</b>"),
  "Nirgal Enterprises": () => ON("🏆 🥇", resIcon("megacredits", 0)),
  "Palladin Shipping": () => ON(tags_("space", "event"), R_("titanium", 1)),
  "Sagitta Frontier Services": () => item(ICON.card) + ON("<small>0 badge</small>", R_("megacredits", 4)) + ON("<small>1 badge</small>", R_("megacredits", 1)),
  "Ecotec": () => ON(tags_("plant", "microbe", "animal"), OR_(R_("plants", 1), plus(ICON.microbe))),
  "Spire": () => item("<small>1re action</small><b>+4 −3</b>" + ICON.card) + ON("<small>2 badges ou +</small>", plus(ICON.science)) + ON(ICON.science, resIcon("megacredits", 2) + "<small>projet standard</small>"),
  "Applied Science": () => ACT(item(ICON.science), OR_(plus(ICON.resource), "<small>1 ressource standard</small>")),
  "Board of Directors": () => ACT(item(ICON.resource + resIcon("megacredits", 12)), "<small>1 prélude pioché</small>"),
  "Floating Trade Hub": () => OR_(ACT("", plus(ICON.floater, 2)), ACT(item("<b>X</b>" + ICON.floater), "<small>X ressources standard</small>")),
  "Focused Organization": () => plus(ICON.resource) + ACT(item(ICON.card + ICON.resource), item(ICON.card + ICON.resource)),
  "Industrial Complex": () => prodBox(ICON.resource + "<b>≥ 1</b>"),
  "Main Belt Asteroids": () => ON(ICON.asteroid, R_("titanium", 1)),
  "Nobel Prize": () => item(many(ICON.card, 2) + "<small>à prérequis</small>"),
  "Preservation Program": () => ON("<small>1er NT de la génération</small>", "<b>✕</b>"),
  "Project Eden": () => item(ICON.ocean) + item(ICON.city) + item(ICON.greenery) + item("<b>−3</b>" + ICON.card),
  "Recession": () => lose("megacredits", 5) + prodBox(lose("megacredits", 1)),
  "Soil Bacteria": () => ON(tags_("plant", "microbe"), R_("plants", 1)),
  "Suitable Infrastructure": () => ON(prodBox(plus(ICON.resource)), R_("megacredits", 2)),
  "Atmospheric Enhancers": () => item(many(ICON.card, 2) + ICON.floater),
  "Planetary Alliance": () => item(ICON.card + tagIcon("jovian")) + item(ICON.card + tagIcon("venus")),
  "Venus Contract": () => ON(ICON.venus, R_("megacredits", 3)),
  "Colony Trade Hub": () => ON(ANY(ICON.colony), R_("megacredits", 2)),
  "Early Colonization": () => item("<b>+2</b><small>curseur de chaque colonie</small>") + item(ICON.colony),
  "Old Mining Colony": () => item("<b>−</b>" + ICON.card),
  "Corridors of Power": () => ON("<small>chef de parti</small>", item(ICON.card)),
  "High Circles": () => item(ICON.card + "<small>à parti</small>"),
  "Terraforming Deal": () => ON(ICON.tr, R_("megacredits", 2)),
  "World Government Advisor": () => ACT("", OR_(item(ICON.temperature), item(ICON.oxygen), item(ICON.ocean))),
  "Indentured Workers": () => item(ICON.card + "<b>:</b><b>−</b>" + resIcon("megacredits", 8)),
  "Eccentric Sponsor": () => item(ICON.card + "<b>:</b><b>−</b>" + resIcon("megacredits", 25)),
};

function iconsHTML(c) {
  let out = effects(c.behavior);
  if (SPECIAL_ICONS[c.name]) out += SPECIAL_ICONS[c.name]();
  if (c.firstAction) out += `<span class="act"><small>1re action</small>${effects(c.firstAction)}</span>`;
  if (c.action) out += actionIcons(c.action);
  for (const d of [].concat(c.cardDiscount || [])) out += item((d.tag ? tagIcon(d.tag) : ICON.card) + "<b>:</b><b>−</b>" + resIcon("megacredits", d.amount));
  if (c.type === "prelude" && c.startingMegaCredits < 0) out += item("<b>−</b>" + resIcon("megacredits", -c.startingMegaCredits));
  return out;
}

function reqHTML(c) {
  return (c.requirements || []).map(r => {
    const word = r.max ? "max" : "min";
    if ("temperature" in r) return `${word} ${r.temperature} °C ${ICON.temperature}`;
    if ("oxygen" in r) return `${word} ${r.oxygen} % ${ICON.oxygen}`;
    if ("oceans" in r) return `${word} ${many(ICON.ocean, r.oceans)}`;
    if (r.party) return `${partyTag(r.party)} ou 2${ICON.delegate}`;
    if (r.chairman) return "président";
    if (r.partyLeader) return `${r.partyLeader} chef(s) de parti`;
    if ("venus" in r) return `${word} ${r.venus} % ${ICON.venus}`;
    if (r.floaters) return many(ICON.floater, r.floaters);
    if ("colonies" in r) return `${word} ${many(ICON.colony, r.colonies)}`;
    if (r.tr) return `${r.tr} ${ICON.tr}`;
    if (r.resourceTypes) return `${r.resourceTypes} types ${ICON.resource}`;
    if (r.plantsRemoved) return `<b>−</b>${resIcon("plants")}`;
    if (r.tag) return many(tagIcon(r.tag), r.count || 1);
    if (r.production) return prodBox(resIcon(r.production));
    if (r.greeneries) return many(ICON.greenery, r.greeneries);
    if (r.cities) return many(ICON.city, r.cities);
    return "";
  }).join(" ");
}

function goalIcon(counter) {
  const [kind, arg] = counter.split(":");
  if (kind === "tag") return tagIcon(arg);
  if (kind === "production") return prodBox(arg.split("+").length > 4 ? ICON.resource : arg.split("+").map(r => resIcon(r)).join(""));
  if (kind === "tags") return arg.split("+").map(t => tagIcon(t)).join("");
  if (kind === "resource") return arg.split("+").map(r => resIcon(r)).join("");
  const other = {distinct_tags: TAG.wild.replace("<svg ", '<svg class="ic" '), bio_tags: tagIcon("plant") + tagIcon("animal"),
    with_requirements: ICON.temperature, bottom_tiles: ICON.tile, south_tiles: ICON.tile, shore_tiles: ICON.ocean,
    all_productions: prodBox(ICON.resource), best_production: prodBox(ICON.resource), project_cards: ICON.card,
    green_cards: ICON.card, expensive_cards: resIcon("megacredits", "20"), events: tagIcon("event"), card_resources: ICON.resource,
    colonies: ICON.colony, towns: ICON.colony + ICON.city, special_tiles: ICON.tile, near_special: ICON.tile, tile_kinds: ICON.city + ICON.greenery, volcanic_tiles: "🌋",
    edge_tiles: ICON.tile, inland_tiles: ICON.tile, largest_group: ICON.tile, bio_resources: tagIcon("animal") + tagIcon("microbe"), planet_tags: tagIcon("earth") + tagIcon("venus") + tagIcon("jovian"),
    delegates: ICON.delegate, cheap_cards: ICON.card, played_cards: ICON.card};
  return other[kind] || {tr: ICON.tr, cities: ICON.city, greeneries: ICON.greenery, tiles: ICON.tile, hand: ICON.card, floaters: ICON.floater}[kind] || ICON.resource;
}

const KIND = {automated: "Automatisée", active: "Active", event: "Événement", prelude: "Prélude", corporation: "Corporation"};
function vpBadge(c) {
  const v = c.victoryPoints;
  if (v == null) return "";
  let body = v;
  if (v === "special") body = "3<small>?</small>";
  else if (typeof v === "object") {
    if ("resourcesHere" in v) body = `${v.each || 1}/${v.per > 1 ? v.per : ""}${ICON[String(c.resourceType || "resource").toLowerCase()] || ICON.resource}`;
    else if (v.colonies) body = `1/${v.per > 1 ? v.per : ""}${ICON.colony}`;
    else if (v.tag) body = "1/" + tagIcon(v.tag);
    else if ("nextToThis" in v) body = "1/" + ("oceans" in v ? ICON.ocean : ICON.city);
    else body = `1/${v.per > 1 ? v.per : ""}${ICON.city}`;
  }
  return `<span class="vp" title="${esc(c.vp)}">${body}</span>`;
}
const tagRow = c => c.tags.concat(c.type === "event" ? ["event"] : []).map(t => TAG[t] || "").join("");
/* Carte en réduction : prix de départ, remise, prix net. */
function deal(c) {
  if (c.cost == null || c.price == null || c.price >= c.cost) return "";
  return `<div class="deal" title="Prix de départ ${c.cost} M€, remise de ${c.cost - c.price} M€, prix net ${c.price} M€"><s>${c.cost}</s><span>−${c.cost - c.price}</span><b>${c.price} M€</b></div>`;
}
/* Peut-on jouer la carte ? Du plus grave au moins grave : injouable, pas encore, condition du joueur, trop chère, jouable. */
function playState(c) {
  const a = c.avail;
  if (!a) return null;
  for (const [k, icon, label] of [["never", "⛔", "Injouable"], ["wait", "⏳", "Pas encore"], ["player", "👤", "Condition"]])
    if (a.why.some(w => w[0] === k)) return {k, icon, label, why: a.why.map(w => w[1])};
  if (a.need == null) return c.req ? {k: "ok", icon: "✓", label: "Prérequis remplis", why: []} : null;   // budget pas encore connu
  const missing = a.need - Math.max(0, a.have - (c.spent || 0));
  return missing > 0 ? {k: "money", icon: "💰", label: `Il manque ${missing} M€`, why: []} : {k: "ok", icon: "✓", label: "Jouable", why: []};
}
function playHTML(c) {
  const s = playState(c);
  return s ? `<div class="can-play ${s.k}"><b>${s.icon} ${s.label}</b>${s.why.map(w => `<span>${esc(w)}</span>`).join("")}</div>` : "";
}
const PLAY_LEGEND = `<div class="playlegend"><span class="ok">✓ Jouable</span><span class="money">💰 Trop chère</span><span class="player">👤 Condition à remplir</span><span class="wait">⏳ Mars pas prête</span><span class="never">⛔ Injouable</span></div>`;
/* Effet variable : ce que la carte donne ou fait perdre si on la joue maintenant. */
function nowHTML(c) {
  if (!c.now?.length) return "";
  const row = x => {
    const label = `${x.most ? "max " : ""}${x.n > 0 ? "+" : x.n < 0 ? "−" : ""}${Math.abs(x.n)}`;
    if (x.kind === "none") return `<span class="zero">aucun effet</span>`;
    const icon = {production: () => prodBox(resIcon(x.res)), stock: () => resIcon(x.res), tr: () => ICON.tr, cards: () => ICON.card, delegates: () => ICON.delegate, vp: () => "<b>PV</b>",
      held: () => x.res === "here" ? (ICON[String(c.resourceType).toLowerCase()] || ICON.resource) : x.res === "Microbe" ? tagIcon("microbe") : ICON[String(x.res).toLowerCase()] || ICON.resource}[x.kind]();
    const who = x.who == null ? "" : `<i style="--pc:${COLORS[x.who]}">${esc(S.players[x.who].name)}</i>`;
    return `<span class="${x.n ? "" : "zero"}">${who}<b>${label}</b>${icon}</span>`;
  };
  const part = (rows, title) => rows.length ? `<div><small>${title}</small>${rows.map(row).join("")}</div>` : "";
  return `<div class="now" title="Valeur actuelle de l'effet variable">${part(c.now.filter(x => !x.action), "Maintenant")}${part(c.now.filter(x => x.action), "Action, maintenant")}</div>`;
}
function cardHTML(c, cls = "", attrs = "") {
  return `<div class="card ${c.type} ${cls} ${playState(c)?.k === "never" ? "dead" : ""}" ${attrs}><header>${c.cost != null ? `<span class="cost">${c.price ?? c.cost}</span>` : ""}<span class="tg">${tagRow(c)}</span></header>
  <div class="title">${esc(c.name)}</div>${playHTML(c)}${deal(c)}${art(c)}${c.req ? `<div class="req" title="Requiert : ${esc(c.req)}">${reqHTML(c)}</div>` : ""}
  <div class="fx">${iconsHTML(c)}</div>${nowHTML(c)}<div class="txt">${esc(c.text)}</div><div class="foot"><span class="kind">${KIND[c.type]}</span>${c.money != null ? `<span>Départ : ${c.money} M€</span>` : ""}${c.resources != null ? `<span>● ${c.resources} ${esc(c.resourceType)}</span>` : ""}${vpBadge(c)}</div></div>`;
}

/* ---------- rappel des cartes à usage unique, zoom ---------- */
const oneShot = c => c.type === "automated" || c.type === "event";
let zoomed = [];
function chip(c) {
  const i = zoomed.push(c) - 1;
  const pts = c.victoryPoints == null ? "" : `<b class="pts">${c.points} PV</b>`;
  return `<button class="chip ${c.type}" onclick="zoom(${i})" title="Voir la carte"><span class="tg">${tagRow(c)}</span><span>${esc(c.name)}</span>${pts}</button>`;
}
function zoom(i) { $("#zoom").innerHTML = i == null ? "" : cardHTML(zoomed[i]); }
/* Cartes bleues et corporations : ce qui reste actif toute la partie. */
function lasting(c) {
  const b = c.behavior || {};
  return c.type === "active" || c.hasAction || c.cardDiscount || SPECIAL_ICONS[c.name] && !oneShot(c)
    || b.steelValue || b.titaniumValue || b.greeneryDiscount || /Effet/.test(c.text);
}
const effectCards = p => (p.corpCard ? [p.corpCard] : []).concat(p.played.filter(c => c.type !== "event" && c.type !== "corporation")).filter(lasting);
function effectTile(c) {
  const i = zoomed.push(c) - 1;
  return `<div class="effect ${c.type}" onclick="zoom(${i})"><b>${esc(c.name)}</b>${c.resources != null ? `<small>● ${c.resources}</small>` : ""}
    <div class="fx">${iconsHTML(c)}</div><p>${esc(c.text)}</p></div>`;
}
function reminder(p) {
  const active = effectCards(p);
  const effects = active.length ? `<h3 class="sep">Effets et actions en jeu</h3><div class="effects">${active.map(effectTile).join("")}</div>` : "";
  return effects + greenReminder(p);
}
function greenReminder(p) {
  const cards = p.played.filter(oneShot);
  if (!cards.length) return "";
  const points = cards.reduce((n, c) => n + (c.victoryPoints == null ? 0 : c.points), 0);
  return `<h3 class="sep">Cartes vertes et événements joués — ${points} PV</h3><div class="chips">${cards.map(chip).join("")}</div>`;
}

/* ---------- actions bleues, toujours visibles ---------- */
function actionPanel() {
  const me = S.players[S.viewer], cards = me.played.filter(c => c.hasAction);
  let ready = 0;
  const rows = cards.map(c => {
    const a = S.actions.findIndex(x => x.type === "card" && x.name === c.name);
    if (a >= 0) ready++;
    const i = zoomed.push(c) - 1;
    const icons = c.action ? actionIcons(c.action) : SPECIAL_ICONS[c.name]?.() || "";
    return `<div class="bluecard ${a >= 0 ? "ready" : ""}"><div class="bn"><a onclick="zoom(${i})">${esc(c.name)}</a>${c.resources != null ? `<small>● ${c.resources}</small>` : ""}</div>
    <div class="bi">${icons}</div>${a >= 0 ? `<button class="primary" onclick="act(S.actions[${a}])">Utiliser</button>` : `<small>${c.used ? "✓ utilisée" : "indisponible"}</small>`}</div>`;
  }).join("");
  return `<div class="panel blue"><h3>Actions de ${esc(me.name)} <span class="count">${ready}</span></h3>${rows || "<small>Aucune carte action en jeu.</small>"}</div>`;
}

/* ---------- sauvegarde manuelle ---------- */
function saveWindow() {
  $("#overlay").innerHTML = `<div class="modal"><h2>Sauvegarder la partie</h2><div class="opts">
  <input id="savename" maxlength="40" value="Partie génération ${S.generation}"><button class="primary" onclick="save()">Sauvegarder</button><button onclick="render()">Annuler</button></div></div>`;
}
async function save() {
  const name = $("#savename").value;
  const list = await (await fetch("/api/saves")).json();
  if (list.some(s => s.name === name.trim()) && !await confirmBox("Remplacer la sauvegarde ?", "« " + name + " » existe déjà.", "Remplacer", "Annuler", "💾")) return;
  const r = await fetch("/api/save", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({name})});
  const data = await r.json();
  if (!r.ok) return alertBox(data.error);
  $("#overlay").innerHTML = `<div class="modal"><h2>Partie sauvegardée</h2><p>${esc(data.saved)}<br><small>${esc(data.folder)}</small></p><button class="primary" onclick="render()">Continuer</button></div>`;
}
/* ---------- toutes les sauvegardes : reprendre, exporter, supprimer, importer ---------- */
let saves = [], opening = false;
let library = async msg => {   // les téléphones passent par l'application (mobile.js, pc.js)
  const r = await fetch("/api/library", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(msg)});
  gotLibrary(await r.json());
};
let canLoad = () => true, closeSaves = () => S ? render() : newGameScreen();
function loadWindow() { opening = true; library({op: "list"}); }
function gotLibrary(m) {
  if (m.saves) saves = m.saves;
  if (opening || $("#saves")) drawSaves();
  opening = false;
  if (m.file) saveFile(m.file.name, m.file.text);
  if (m.error) alertBox(m.error); else if (m.note) alertBox(m.note);
}
function drawSaves() {
  const y = $("#overlay .modal")?.scrollTop || 0;
  const row = (s, i) => `<div class="save"><div><b>${s.auto ? "🔄 " : ""}${esc(s.name)}</b><small>${esc(s.players.join(" / "))}</small><small>${s.over ? "Partie terminée" : "Génération " + s.generation}${s.map ? " · " + esc(s.map) : ""} · ${esc(s.date)}</small></div>
    <div class="saveacts">${canLoad() ? `<button class="primary" onclick="loadGame(${i})">${s.over ? "Revoir" : "Reprendre"}</button>` : ""}<button onclick="library({op: 'export', name: saves[${i}].name})">Exporter</button><button onclick="deleteSave(${i})" aria-label="Supprimer">🗑</button></div></div>`;
  $("#overlay").innerHTML = `<div class="modal" id="saves"><h2>Sauvegardes</h2>${saves.map(row).join("") || "<p>Aucune sauvegarde sur cet appareil.</p>"}
    <div class="opts"><button onclick="openFile()">📥 Importer une sauvegarde</button><button onclick="closeSaves()">Retour</button></div>
    <small>🔄 enregistrée seule à la fin de chaque génération. Un fichier exporté permet de retrouver les mains de tous les joueurs : ne l'envoyez pas à un adversaire en cours de partie.</small></div>`;
  $("#overlay .modal").scrollTop = y;
}
async function deleteSave(i) {
  const s = saves[i];
  if (await confirmBox("Supprimer cette sauvegarde ?", `« ${s.name} » sera perdue pour de bon.`, "Supprimer", "Garder", "🗑")) library({op: "delete", name: s.name});
}
async function loadGame(i) {
  if (S && !S.over && !await confirmBox("Charger cette partie ?", "La partie en cours reprendra seulement à sa dernière sauvegarde.", "Charger", "Annuler", "📂")) return;
  seen = -1; tab = "hand";
  api("load", {name: saves[i].name});
}
let saveFile = (name, text) => {
  const a = Object.assign(document.createElement("a"), {download: name, href: URL.createObjectURL(new Blob([text], {type: "application/json"}))});
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
};
let openFile = () => {
  const input = Object.assign(document.createElement("input"), {type: "file", accept: ".json,application/json"});
  input.onchange = async () => { const f = input.files[0]; if (f) gotFile(f.name, await f.text()); };
  input.click();
};
const gotFile = (name, text) => library({op: "import", name, text});
const autosaveText = () => !S.autosave ? "" : S.autosave.failed ? "⚠️ La sauvegarde automatique a échoué : vérifiez l'espace libre." : `🔄 Sauvegarde automatique : ${S.autosave.over ? "fin de partie" : "début de la génération " + S.autosave.generation}, ${S.autosave.time}`;

/* ---------- mémoire de l'appareil ---------- */
const memory = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* sans mémoire : tant pis */ } },
};

/* ---------- journal : chaque entrée dit ce qu'elle a changé ---------- */
const KIND_ICON = () => ({bonus: "🎴", tr: "⬆️", corp: "🏢", play: "🃏", prelude: "🚀", action: "⚡", sell: "💰", standard: "🏗️", milestone: "🏆",
  award: "🥇", colony: ICON.colony, trade: ICON.fleet, government: "🏛️", turmoil: "🗳️", pass: "⏭️", heat: ICON.temperature, greenery: ICON.greenery, city: ICON.city, capital: ICON.city,
  ocean: ICON.ocean, attack: "💥", buy: ICON.card, income: "📈", end: "🏁", info: "ℹ️"});
const kindIcon = k => KIND_ICON()[k] || ICON.tile;
const signed = n => (n > 0 ? "+" : "−") + Math.abs(n);
const delta = (n, inner) => `<span class="delta ${n > 0 ? "up" : "down"}">${signed(n)}${inner}</span>`;
function playerChanges(d) {
  const prod = Object.keys(RES).filter(r => d.prod?.[r]).map(r => delta(d.prod[r], resIcon(r))).join("");
  return (prod ? `<span class="prod" title="Revenus (production)">${prod}</span>` : "")
    + Object.keys(RES).filter(r => d.res?.[r]).map(r => delta(d.res[r], resIcon(r))).join("")
    + (d.tr ? delta(d.tr, ICON.tr) : "") + (d.cards ? delta(d.cards, ICON.card) : "");
}
function changesHTML(e) {
  const world = [["temperature", " °C", ICON.temperature], ["oxygen", " %", ICON.oxygen], ["oceans", "", ICON.ocean], ["venus", " %", ICON.venus]]
    .filter(([k]) => e.g[k]).map(([k, unit, icon]) => delta(e.g[k], unit + icon)).join("");
  const rows = Object.entries(e.d).map(([i, d]) => {
    const body = playerChanges(d);
    return body && `<span class="who">${+i === e.p ? "" : `<b style="color:${COLORS[i]}">${esc(S.players[i].name)}</b>`}${body}</span>`;
  }).join("");
  return (world ? `<span class="who">${world}</span>` : "") + rows;
}
const entryColor = e => e.p == null ? "var(--muted)" : COLORS[e.p];
const logHTML = () => S.log.map(e => `<div class="logline ${e.k}" style="--pc:${entryColor(e)}" onclick="replay(${e.n})">
  <span class="ki">${kindIcon(e.k)}</span><div><span>${esc(e.t)}</span><div class="changes">${changesHTML(e)}</div></div></div>`).join("");

const publicCards = () => S.players.flatMap(p => (p.corpCard ? [p.corpCard] : []).concat(p.played)).concat(S.hand);
/* Toucher une ligne du journal ou une bulle rejoue l'action : effets, carte et cases concernées. */
function replay(n) {
  const e = S.log.find(x => x.n === n);
  if (!e) return;
  const card = e.card && publicCards().find(c => c.name === e.card);
  const map = e.c.length ? boardSVG(e.c).replace('id="board"', 'class="miniboard"').replace(/id="(planet|land|sea)"/g, 'id="$1-m"').replace(/url\(#(planet|land|sea)\)/g, "url(#$1-m)") : "";
  $("#zoom").innerHTML = `<div class="detail" style="--pc:${entryColor(e)}"><h3><span class="ki">${kindIcon(e.k)}</span> ${esc(e.t)}</h3>
    <div class="changes big">${changesHTML(e)}</div>${map}${card ? cardHTML(card) : ""}<small>Touchez pour fermer</small></div>`;
}

/* ---------- bulles : le fil des actions ---------- */
let feedSeen = null, feedQueue = [], feedTimer = null;
function forgetFeed() {
  handsSeen.clear(); chosenCards.clear();
  feedSeen = null; feedQueue = []; aiAsked = null; pickFilter = ["", ""];
  const box = $("#feed");
  if (box) box.innerHTML = "";
}
function bubbleHTML(e) {
  return `<span class="ki">${kindIcon(e.k)}</span><div><span>${esc(e.t)}</span><div class="changes">${changesHTML(e)}</div></div>`;
}
function popBubble() {
  const n = feedQueue.shift();
  if (n === undefined) { feedTimer = null; return; }
  const e = S && S.log.find(x => x.n === n);
  if (e) {
    let box = $("#feed");
    if (!box) document.body.append(box = Object.assign(document.createElement("div"), {id: "feed"}));
    const b = Object.assign(document.createElement("div"), {className: "bubble " + e.k, innerHTML: bubbleHTML(e)});
    b.dataset.n = n;
    b.style.setProperty("--pc", entryColor(e));
    b.onclick = () => { b.remove(); replay(n); };
    box.append(b);
    while (box.children.length > 3) box.firstChild.remove();
    setTimeout(() => b.classList.add("gone"), 5200);
    setTimeout(() => b.remove(), 5700);
  }
  feedTimer = setTimeout(popBubble, 450);
}
const fresh = new Map();   // case -> heure à laquelle la tuile vient d'être posée
/* Met dans la file les entrées nouvelles ; met à jour les bulles dont les effets se complètent. */
function feed() {
  const sig = e => JSON.stringify([e.t, e.d, e.g, e.c]);
  const same = feedSeen && S.log.every(e => !feedSeen.has(e.n) || JSON.parse(feedSeen.get(e.n))[0] === e.t)
    && (S.log.at(-1)?.n ?? -1) >= Math.max(-1, ...feedSeen.keys());
  if (!same) {
    forgetFeed();
    feedSeen = new Map(S.log.map(e => [e.n, sig(e)]));
    return false;
  }
  for (const e of S.log) {
    const old = feedSeen.get(e.n);
    if (old === sig(e)) continue;
    feedSeen.set(e.n, sig(e));
    for (const id of e.c) fresh.set(id, Date.now());
    const shown = document.querySelector(`#feed [data-n="${e.n}"]`);
    if (shown) shown.innerHTML = bubbleHTML(e);
    else if (!feedQueue.includes(e.n)) feedQueue.push(e.n);
  }
  feedQueue = feedQueue.slice(-6);
  if (!feedTimer) popBubble();
  return true;
}

/* ---------- ressources, production, température... qui s'envolent ---------- */
function float(el, html, up, wait) {
  if (!el || !el.offsetParent && getComputedStyle(el).position !== "fixed") return;
  setTimeout(() => {
    const r = el.getBoundingClientRect();
    if (!r.width || r.bottom < 0 || r.top > innerHeight) return;
    const f = Object.assign(document.createElement("div"), {className: "float " + (up ? "up" : "down"), innerHTML: html});
    f.style.left = Math.min(innerWidth - 40, Math.max(40, r.left + r.width / 2)) + "px";
    f.style.top = r.top + r.height / 2 + "px";
    document.body.append(f);
    el.classList.remove("bump");
    void el.offsetWidth;
    el.classList.add("bump");
    setTimeout(() => f.remove(), 2200);
  }, wait);
}
function animate(prev) {
  let wait = 0;
  const show = (el, n, inner) => { float(el, signed(n) + inner, n > 0, wait); wait += 90; };
  const header = $("#app > header");
  if (!header) return;
  const gauges = header.querySelectorAll(".gauge");
  if (S.temperature !== prev.temperature) show(gauges[0], S.temperature - prev.temperature, " °C" + ICON.temperature);
  if (S.oxygen !== prev.oxygen) show(gauges[1], S.oxygen - prev.oxygen, " %" + ICON.oxygen);
  if (S.venus !== prev.venus) show(header.querySelector(".gauge.venus"), S.venus - prev.venus, " %" + ICON.venus);
  if (S.oceans !== prev.oceans) show(header.querySelector(".seas"), S.oceans - prev.oceans, ICON.ocean);
  S.players.forEach((p, i) => {
    const old = prev.players[i], panel = $("#side")?.children[i], mine = i === S.viewer;
    const top = mine ? header.querySelector(".myres") : null;
    if (p.bot) {
      const gain = p.res.megacredits - old.res.megacredits;
      if (gain) show(panel?.querySelector(".botmoney"), gain, resIcon("megacredits"));
    } else Object.keys(RES).forEach((r, j) => {
      const boxes = [top?.children[j], panel?.querySelector(".res").children[j]];
      for (const [group, html] of [["res", resIcon(r)], ["prod", `<span class="prod">${resIcon(r)}</span>`]]) {
        const n = p[group][r] - old[group][r];
        if (n) for (const box of boxes) show(box, n, html);
      }
    });
    if (p.tr !== old.tr) {
      if (mine) show(header.querySelector(".mytr"), p.tr - old.tr, ICON.tr);
      show(panel?.querySelector(".tr"), p.tr - old.tr, ICON.tr);
    }
  });
}
/* À appeler après chaque nouvel état reçu. */
function celebrate(prev) {
  if (!S) return forgetFeed();
  for (const [id, at] of fresh) if (Date.now() - at > 3500) fresh.delete(id);
  const known = fresh.size, same = feed();
  if (fresh.size > known) render();   // pour faire « tomber » les nouvelles tuiles
  showDrawn();
  if (same && !veil && prev && prev.players.length === S.players.length) animate(prev);
}

/* ---------- carte de Mars, jalons et récompenses ---------- */
let setup = {map: "Tharsis", goals: "map", milestones: [], awards: [], ext: {}, automa: "", scores: true, ais: 0, aiLevel: "normal", test: false}, goalData = null, extData = null, picking = null;
try { Object.assign(setup, JSON.parse(memory.get("setup") || "{}")); } catch { /* réglage illisible : valeurs par défaut */ }
delete setup.ext.inedites;   // cartes de la 1.19, retirées
const BOT_LEVELS = [["", "Personne : solo classique"], ["easy", "MarsBot, facile"], ["normal", "MarsBot, normal"], ["hard", "MarsBot, difficile"], ["brutal", "MarsBot, brutal"]];
const BOT_TEXT = {"": "Terraformez Mars avant la dernière génération.", easy: "Il avance moins vite et vaut 5 de moins dans chaque récompense.",
  normal: "Un adversaire automatique : faites mieux que son score.", hard: "Ses cartes lui rapportent des points et il vise plus tôt les jalons.", brutal: "Comme difficile, avec une carte de plus à chaque génération."};
/* MarsBot ne joue que contre un joueur seul. */
const alone = () => window.MOBILE ? lobby?.players.length === 1 : $("#mode")?.value === "1";
/* Joueurs IA : ils prennent de vrais sièges, jusqu'à 5 joueurs en tout. */
const AI_LEVELS = [["easy", "Facile"], ["normal", "Normal"], ["hard", "Difficile"]];
const scoreSetting = () => ({true: "all", false: "mine"})[setup.scores] || setup.scores;   // vrai ou faux avant la 1.14
const humans = () => window.MOBILE ? lobby?.players.length || 1 : +($("#mode")?.value || 2);
const aiCount = () => Math.min(setup.ais, 5 - humans());
const withBot = () => alone() && !aiCount() && setup.automa ? setup.automa : null;
/* Contre MarsBot, les extensions n'apportent que leurs cartes. */
const extNow = () => withBot() ? Object.fromEntries(Object.entries(setup.ext).filter(([, v]) => ["cards", "both"].includes(v)).map(([k]) => [k, "cards"])) : setup.ext;
const BIG_MAP = "Amazonis Planitia";
let mapNames = null;
const MAP_TEXT = {"Hellas": "Pôle Sud : un océan pour 6 M€.", "Vastitas Borealis": "Pôle Nord : température +2 °C pour 4 M€. Avec Turmoil, deux cases donnent un délégué.",
  "Terra Cimmeria": "Avec Colonies, une case permet d'installer une colonie pour 5 M€.",
  "Amazonis Planitia": "Grand plateau : 11 océans, 18 % d'oxygène, +14 °C, Vénus à 33 %. La partie est plus longue ; en solo, une génération de plus."};
/* Le plateau choisi ; MarsBot ne sait pas jouer sur Amazonis. */
const mapNow = () => withBot() && setup.map === BIG_MAP ? "Tharsis" : setup.map;
/* Un jalon qui demande une extension absente ne peut pas être obtenu. */
const goalOk = g => !g.needs || ["rules", "both"].includes(extNow()[g.needs]);
const goalCount = () => `Jalons ${setup.milestones.length}/5 · récompenses ${setup.awards.length}/5`;
function setupHTML() {
  if (!goalData) setTimeout(loadCatalog);
  const option = (v, label, current) => `<option value="${v}" ${v === current ? "selected" : ""}>${label}</option>`;
  let preview = "";
  if (goalData && setup.goals === "map" && setup.map !== "random")
    preview = ["milestones", "awards"].map(k => goalData[k].filter(g => g.map === mapNow()).map(g => goalOk(g) ? esc(g.name) : `<s>${esc(g.name)}</s> (sans ${EXT[g.needs]} : un autre au hasard)`).join(", ")).map((t, i) => `<small>${i ? "🥇" : "🏆"} ${t}</small>`).join("");
  const room = 5 - humans(), ais = aiCount();
  const aiRow = room ? `<label class="pickrow">🧠 Joueurs IA <select onchange="setSetup('ais', +this.value)">${[...Array(room + 1).keys()].map(n => option(n, n ? `${n} joueur${n > 1 ? "s" : ""}` : "Aucun", ais)).join("")}</select></label>
  ${ais ? `<label class="pickrow">Niveau des IA <select onchange="setSetup('aiLevel', this.value)">${AI_LEVELS.map(([v, l]) => option(v, l, setup.aiLevel)).join("")}</select></label><small>Une IA joue comme vous : une corporation, une main, toutes les extensions. Elle ne voit ni votre main ni la pioche.</small>` : ""}` : "";
  return `${aiRow}${alone() && !ais ? `<label class="pickrow">🤖 Adversaire <select onchange="setSetup('automa', this.value)">${BOT_LEVELS.map(([v, l]) => option(v, l, setup.automa)).join("")}</select></label><small>${BOT_TEXT[setup.automa]}</small>` : ""}
  <label class="pickrow">Carte de Mars <select onchange="setSetup('map', this.value)">${(mapNames || ["Tharsis", "Hellas", "Elysium"]).filter(m => m !== BIG_MAP || !withBot()).map(m => option(m, m, mapNow())).join("")}${option("random", "Au hasard", mapNow())}</select></label>
  ${MAP_TEXT[mapNow()] ? `<small>${MAP_TEXT[mapNow()]}</small>` : ""}
  <label class="pickrow">Jalons et récompenses <select onchange="setSetup('goals', this.value)">${option("map", "Ceux de la carte", setup.goals)}${option("random", "Au hasard", setup.goals)}${option("custom", "Je choisis", setup.goals)}</select></label>
  <label class="pickrow">Score dans les fiches <select onchange="setSetup('scores', this.value)">${option("all", "De tous", scoreSetting())}${option("mine", "Le mien seul", scoreSetting())}${option("none", "Caché jusqu'à la fin", scoreSetting())}</select></label>
  <label><input type="checkbox" ${setup.test ? "checked" : ""} onchange="setSetup('test', this.checked)"> 🧪 Mode test : choisir sa corporation et ses préludes</label>
  ${extensionsHTML(option)}
  ${setup.goals === "custom" ? `<button class="goalbutton" onclick="openGoals()">${goalCount()}</button>` : preview}`;
}
/* ---------- extensions : cartes compatibles, mécanique, ou les deux ---------- */
const EXT = {venus: "Vénus", colonies: "Colonies", turmoil: "Turmoil", promo: "Cartes promo", prelude2: "Prélude 2"};
function extensionsHTML(option) {
  if (!extData) return "";
  const ext = extNow(), bot = withBot(), has = k => ["rules", "both"].includes(ext[k]);
  const rows = ["venus", "colonies"].map(k => {
    const n = extData[k], v = ext[k] || "off";
    const venus = mode => k === "venus" ? mode !== "cards" : has("venus");   // les cartes à flotteurs demandent sa mécanique
    const cards = mode => n.cards - (venus(mode) ? 0 : n.venusCards), rules = n.rules - (venus("rules") ? 0 : n.venusRules);
    return `<label class="pickrow">${ICON[k === "venus" ? "venus" : "colony"]}<span>${EXT[k]}</span><select onchange="setExt('${k}', this.value)">${option("off", "Sans", v)}${option("cards", `Cartes compatibles (${cards("cards")})`, v)}${bot ? "" : option("rules", `Mécanique et ses cartes (${rules})`, v) + option("both", `Les deux (${cards("both") + rules})`, v)}</select></label>`;
  });
  if (!bot) rows.push(`<label class="pickrow">${ICON.delegate}<span>${EXT.turmoil}</span><select onchange="setExt('turmoil', this.value)">${option("off", "Sans", setup.ext.turmoil || "off")}${option("rules", `Mécanique et ses cartes (${extData.turmoil.rules})`, setup.ext.turmoil)}</select></label>`);
  const p2 = Object.entries(extData.prelude2.needs).filter(([k]) => k.split("+").every(has)).reduce((n, [, x]) => n + x, 0);
  rows.push(`<label class="pickrow">${ICON.card}<span>${EXT.promo}</span><select onchange="setExt('promo', this.value)">${option("off", "Sans", setup.ext.promo || "off")}${option("cards", `Avec (${extData.promo.cards - (has("venus") ? 0 : extData.promo.venusCards)})`, setup.ext.promo)}</select></label>`,
    `<label class="pickrow">${ICON.card}<span>${EXT.prelude2}</span><select onchange="setExt('prelude2', this.value)">${option("off", "Sans", setup.ext.prelude2 || "off")}${option("cards", "Avec", setup.ext.prelude2)}</select></label>`);
  const more = extData.prelude2.starters, preludes = ["venus", "colonies", "turmoil"].reduce((n, k) => n + (has(k) ? more["preludes+" + k] : 0), more.preludes) - (bot ? 1 : 0);
  if (setup.ext.prelude2 === "cards") rows.push(`<small class="hint">Prélude 2 ajoute ${more.corporations} corporations, ${preludes} préludes (si la partie en utilise) et ${p2} carte(s) projet${p2 || bot ? "" : ". La mécanique de Vénus, de Colonies ou de Turmoil en ajoute d'autres"}.</small>`);
  const hints = bot ? ["MarsBot ne connaît pas encore les règles de Vénus, de Colonies et de Turmoil : seules leurs cartes compatibles sont proposées."] : [];
  return `<div class="exts"><b>Extensions</b><small>Cartes compatibles : elles n'utilisent ni les badges ni les règles de l'extension.</small>${rows.join("")}${hints.map(h => `<small class="hint">${h}</small>`).join("")}</div>`;
}
function setExt(key, value) { setSetup("ext", {...setup.ext, [key]: value}); }
function setSetup(key, value) {
  setup[key] = value;
  memory.set("setup", JSON.stringify(setup));
  redrawSetup();
  if (key === "goals" && value === "custom") openGoals();
}
function setupBody() {
  const custom = {milestones: setup.milestones, awards: setup.awards};
  return {map: mapNow(), ext: extNow(), automa: withBot(), ai: {count: aiCount(), level: setup.aiLevel}, scores: scoreSetting(), test: setup.test, goals: setup.goals === "custom" ? custom : setup.goals};
}
function redrawSetup() {
  const mode = $("#mode");
  if (!mode) return;
  const keep = {mode: mode.value, names: [1, 2, 3, 4, 5].map(i => $("#n" + i).value), prelude: $("#prelude").checked, draft: $("#draft").checked};
  newGameScreen(!!S);
  $("#mode").value = keep.mode; modeChanged();
  keep.names.forEach((v, i) => $("#n" + (i + 1)).value = v);
  $("#prelude").checked = keep.prelude; $("#draft").checked = keep.draft;
}
function openGoals() {
  picking = "goals";
  if (goalData) drawGoals(); else loadCatalog();
}
function drawGoals() {
  let box = $("#bans");
  if (!box) document.body.append(box = Object.assign(document.createElement("div"), {id: "bans"}));
  const scroll = box.querySelector(".banlist")?.scrollTop || 0;
  box.innerHTML = `<div class="modal"><h2>Jalons et récompenses</h2><p>${goalCount()}</p><div class="banlist">${["milestones", "awards"].map(k => `<h3 class="sep">${k === "awards" ? "Récompenses (5)" : "Jalons (5)"}</h3>` + goalData[k].map(g => `<label><input type="checkbox" ${setup[k].includes(g.name) ? "checked" : ""} ${!setup[k].includes(g.name) && (setup[k].length >= 5 || !goalOk(g)) ? "disabled" : ""} data-kind="${k}" data-name="${esc(g.name)}" onchange="toggleGoal(this)">
    <span><b>${esc(g.name)}</b> · ${g.map}<small>${esc(g.desc)}${goalOk(g) ? "" : ` — demande ${EXT[g.needs]}`}</small></span></label>`).join("")).join("")}</div>
    <div class="banfoot"><button class="primary" onclick="closeBans()">Terminé</button></div></div>`;
  box.querySelector(".banlist").scrollTop = scroll;
}
function toggleGoal(box) {
  const list = setup[box.dataset.kind], name = box.dataset.name;
  setup[box.dataset.kind] = box.checked ? [...list, name] : list.filter(n => n !== name);
  memory.set("setup", JSON.stringify(setup));
  for (const b of document.querySelectorAll(".goalbutton")) b.textContent = goalCount();
  drawGoals();
}
function gotCatalog(data) {
  const first = !goalData;
  catalog = data.cards; goalData = data.goals; mapNames = data.maps; extData = data.extensions;
  if (picking === "bans") drawBans();
  if (picking === "goals") drawGoals();
  if (first) redrawSetup();
}

/* ---------- cartes bannies ---------- */
let banned = new Set(), catalog = null, banKind = "corporations";
try { banned = new Set(JSON.parse(memory.get("banned") || "[]")); } catch { /* liste illisible : on repart de zéro */ }
const banLabel = () => `🚫 Cartes bannies (${banned.size})`;
const banButton = () => `<button class="banbutton" onclick="openBans()">${banLabel()}</button>`;
let loadCatalog = async () => gotCatalog(await (await fetch("/api/catalog")).json());
function openBans() {
  picking = "bans";
  if (catalog) drawBans(); else loadCatalog();
}
function drawBans() {
  let box = $("#bans");
  if (!box) document.body.append(box = Object.assign(document.createElement("div"), {id: "bans"}));
  const kinds = [["corporations", "Corporations"], ["preludes", "Préludes"], ["cartes", "Cartes"]];
  box.innerHTML = `<div class="modal"><h2>Cartes bannies</h2>
    <div class="tabs">${kinds.map(([k, l]) => `<button class="${banKind === k ? "on" : ""}" onclick="banKind='${k}';drawBans()">${l} (<span data-count="${k}">${catalog.filter(c => c.kind === k && banned.has(c.name)).length}</span>)</button>`).join("")}</div>
    <input id="bansearch" placeholder="Rechercher un nom ou un effet" oninput="filterBans()">
    <div class="banlist">${catalog.filter(c => c.kind === banKind).map(c => `<label><input type="checkbox" ${banned.has(c.name) ? "checked" : ""} data-name="${esc(c.name)}" onchange="toggleBan(this)">
      <span><b>${esc(c.name)}</b>${c.cost != null ? ` · ${c.cost} M€` : ""}${EXT[c.set] ? ` · ${EXT[c.set]}` : ""}<small>${esc(c.text)}</small></span></label>`).join("")}</div>
    <div class="banfoot"><button onclick="clearBans()">Tout autoriser</button><button class="primary" onclick="closeBans()">Terminé</button></div></div>`;
}
function filterBans() {
  const wanted = $("#bansearch").value.toLowerCase();
  for (const row of document.querySelectorAll(".banlist label")) row.hidden = !row.textContent.toLowerCase().includes(wanted);
}
function saveBans() {
  memory.set("banned", JSON.stringify([...banned]));
  for (const b of document.querySelectorAll(".banbutton")) b.textContent = banLabel();
}
function toggleBan(box) {
  banned[box.checked ? "add" : "delete"](box.dataset.name);
  $(`[data-count="${banKind}"]`).textContent = catalog.filter(c => c.kind === banKind && banned.has(c.name)).length;
  saveBans();
}
function clearBans() { banned.clear(); saveBans(); drawBans(); }
function closeBans() { $("#bans").remove(); picking = null; saveBans(); }

/* ---------- plateau ---------- */
// Tuiles spéciales : nom français et dessin, d'après la carte qui les a posées.
const TILES = {"Mining Rights": ["Mine", "⛏️"], "Mining Area": ["Mine", "⛏️"], "Mohole Area": ["Cratère (Mohole)", "🕳️"],
  "Nuclear Zone": ["Zone nucléaire", "☢️"], "Natural Preserve": ["Réserve naturelle", "🌿"], "Ecological Zone": ["Zone écologique", "🐾"],
  "Industrial Center": ["Centre industriel", "🏭"], "Commercial District": ["Quartier commercial", "🏬"],
  "Restricted Area": ["Zone interdite", "🚫"], "Lava Flows": ["Coulées de lave", "🌋"], "Deimos Down (promo)": ["Cratère de Deimos", "☄️"], "Great Dam (promo)": ["Grand barrage", "🌊"],
  "Magnetic Field Generators (promo)": ["Générateurs magnétiques", "🧲"], "Capital": ["Capitale", "★"], "Neural Instance": ["Réseau neuronal", "🧠"],
  "Noctis City": ["Noctis", ""], "Lava Tube Settlement": ["Colonie en tunnel de lave", ""], "Urbanized Area": ["Zone urbanisée", ""], "Immigrant City": ["Ville d'immigrants", ""]};
const TILE_KIND = {ocean: ["Océan", "+2 M€ pour chaque tuile posée à côté."], greenery: ["Forêt", "1 PV, et 1 PV pour chaque ville voisine."],
  city: ["Ville", "1 PV par forêt voisine à la fin de la partie."], capital: ["Capitale", "Compte comme une ville : 1 PV par forêt voisine à la fin de la partie."], special: ["Tuile spéciale", ""]};
function tileInfo(id) {
  const c = S.cells.find(x => x.id === id), p = S.players[c.owner];
  const [kind, rule] = TILE_KIND[c.tile], name = TILES[c.card]?.[0] || kind;
  const card = c.card && p?.played.find(x => x.name === c.card);
  const owner = p ? `Posée par <b style="color:${COLORS[c.owner]}">${esc(p.name)}</b>` : c.owner === -1 ? "Tuile neutre" : "N'appartient à personne";
  $("#zoom").innerHTML = `<div class="detail" style="--pc:${p ? COLORS[c.owner] : "var(--line)"}"><h3>${TILES[c.card]?.[1] || ""} ${esc(name)}</h3>
    <div>${owner}</div>${rule ? `<div>${rule}</div>` : ""}${card ? cardHTML(card) : ""}<small>Touchez pour fermer</small></div>`;
}
const BONUS = {steel: "steel", titanium: "titanium", plants: "plants", card: null, heat: "heat", energy: "energy"};
const BONUS_ICON = {any: "resource", delegate: "delegate"};
/* Bonus payants : le prix sous le dessin. */
const SOLD = {ocean: 6, temperature: 4, colony: 5};
function boardSVG(hot = []) {
  const d = S.decision, targets = d && d.kind === "space" && !hot.length ? d.options.map(o => o.space) : [];
  const R = 34, W = R * Math.sqrt(3);
  const mid = Math.max(...S.rows) - 1, half = (S.rows.length - 1) / 2, big = S.rows.length > 9;
  let s = `<svg id="board" viewBox="${big ? "36 4 568 552" : "0 0 640 560"}"><defs>
  <radialGradient id="planet"><stop offset=".75" stop-color="#a4462b"/><stop offset="1" stop-color="#4a1c18"/></radialGradient>
  <radialGradient id="land" cx=".35" cy=".3"><stop stop-color="#e08a55"/><stop offset="1" stop-color="#ab5535"/></radialGradient>
  <radialGradient id="sea" cx=".35" cy=".3"><stop stop-color="#6fc3f0"/><stop offset="1" stop-color="#1c5fa8"/></radialGradient></defs>
  <circle cx="320" cy="280" r="272" fill="url(#planet)" stroke="#ff9a6055" stroke-width="10"/><g ${big ? 'transform="translate(320 280) scale(.835) translate(-320 -280)"' : ""}>`;
  for (const c of S.cells) {
    const x = 320 + (c.x - mid) * W / 2, y = 280 + (c.row - half) * R * 1.5;
    const pts = [...Array(6)].map((_, k) => { const a = Math.PI / 3 * k - Math.PI / 2; return `${x + (R - 1) * Math.cos(a)},${y + (R - 1) * Math.sin(a)}`; }).join(" ");
    const fill = c.tile === "ocean" ? "url(#sea)" : c.tile === "greenery" ? "#3f8f45" : c.tile ? "#8f939c" : "url(#land)";
    const target = targets.indexOf(c.id);
    const state = hot.includes(c.id) ? "hot" : Date.now() - (fresh.get(c.id) || 0) < 3500 ? "fresh" : "";
    s += `<g class="${state}" ${target >= 0 ? `onclick="answer([${target}])" style="cursor:pointer"` : c.tile && !hot.length ? `onclick="tileInfo('${c.id}')" style="cursor:pointer"` : ""}><polygon class="cell ${target >= 0 ? "target" : ""}" points="${pts}" fill="${fill}"/>`;
    if (!c.tile) {
      if (c.kind === "ocean") s += `<polygon points="${pts}" fill="#2f9df0" opacity=".62"/><path d="M${x-13} ${y+17}q6-6 13 0t13 0" stroke="#bfe6ff" fill="none" stroke-width="2"/>`;
      if (c.kind === "volcanic") s += `<path d="M${x-14} ${y+22}l10-13h8l10 13z" fill="#4a1c18"/><path d="M${x-3} ${y+9}l3-7 3 7z" fill="#ffb02e"/>`;
      c.bonus.forEach((b, i) => {
        const bx = x - c.bonus.length * 10 + i * 20, by = y - 14;
        const own = (name, left, top, size) => ICON[name].replace("<svg ", `<svg x="${left}" y="${top}" width="${size}" height="${size}" `);
        if (b === "temperature" || b === "colony") s += own(b, x - 13, y - 23, 26) + `<text x="${x}" y="${y+15}" text-anchor="middle" font-size="12" font-weight="800" fill="#fff" stroke="#4a1c18" stroke-width="3" paint-order="stroke">−${SOLD[b]} M€</text>`;
        else if (BONUS_ICON[b]) s += own(BONUS_ICON[b], bx, by, 20);
        else if (b === "ocean") s += `<path d="M${x} ${y-20}l15 9v17l-15 9-15-9v-17z" fill="#2f86d6"/><text x="${x}" y="${y+2}" text-anchor="middle" font-size="11" font-weight="800" fill="#fff">−6 M€</text>`;
        else s += BONUS[b] ? RES[BONUS[b]][1].replace("<svg ", `<svg x="${bx}" y="${by}" width="20" height="20" `) : `<rect x="${bx+3}" y="${by+1}" width="13" height="18" rx="2" fill="#f3e9da" stroke="#553"/>`;
      });
      if (c.reserved) s += `<text x="${x}" y="${y+14}" text-anchor="middle" font-size="10" fill="#fff">Noctis</text>`;
    } else if (c.tile === "ocean") s += `<path d="M${x-18} ${y-4}q9-8 18 0t18 0M${x-18} ${y+9}q9-8 18 0t18 0" stroke="#d6f0ff" fill="none" stroke-width="2.5"/>`;
    else if (c.tile === "greenery") for (const [dx, dy] of [[-12, 6], [2, -8], [13, 9]]) s += `<path d="M${x+dx} ${y+dy+9}v-6" stroke="#4a2c14" stroke-width="3"/><path d="M${x+dx-9} ${y+dy+4}l9-16 9 16z" fill="#a8e063" stroke="#1f5d28"/>`;
    else if (c.tile === "city" || c.tile === "capital") s += `<path d="M${x-21} ${y+14}a21 21 0 0142 0z" fill="#d9f1f7" stroke="#456" stroke-width="2"/><path d="M${x-12} ${y+13}v-13h8v13M${x} ${y+13}v-20h9v20" fill="#59606e"/>${c.tile === "capital" ? `<text x="${x}" y="${y-13}" text-anchor="middle" font-size="16">★</text>` : ""}`;
    else s += `<path d="M${x} ${y-17}l15 9v17l-15 9-15-9v-17z" fill="#ffd34d" stroke="#6b4a10" stroke-width="2"/><text x="${x}" y="${y+7}" text-anchor="middle" font-size="19">${TILES[c.card]?.[1] || "✦"}</text><title>${esc(TILES[c.card]?.[0] || "Tuile spéciale")}</title>`;
    if (c.nomads) s += `<text x="${x}" y="${y+7}" text-anchor="middle" font-size="22">⛺<title>Nomades</title></text>`;
    if (c.cathedral) s += `<text x="${x+17}" y="${y-8}" text-anchor="middle" font-size="16">⛪<title>Cathédrale</title></text>`;
    const owner = c.owner ?? c.claimed;
    if (owner != null) s += `<circle cx="${x}" cy="${y+22}" r="7" fill="${owner < 0 ? "#ddd" : COLORS[owner]}" stroke="#1a0c0c" stroke-width="2"/>`;
    s += "</g>";
  }
  return s + "</g></svg>";
}

/* ---------- panneaux ---------- */
function gauge(label, value, pct, color, cls = "", bonus = []) {
  const marks = bonus.map(b => `<i class="${b.done ? "done" : ""}" style="left:${b.at}%">${b.icon}</i>`).join("");
  return `<div class="gauge ${cls}" onclick="trackInfo('${label}')" title="Voir les bonus">${label}<b>${value}</b><div class="bar"><i style="width:${pct}%;background:${color}"></i></div>${marks ? `<div class="marks">${marks}</div>` : ""}</div>`;
}
/* Bonus imprimés sur les pistes ; le plateau dit où ils sont. */
const TRACK_BONUS = {heat: [() => prodBox(resIcon("heat")), "production de chaleur +1"], plants: [() => prodBox(resIcon("plants")), "production de plantes +1"],
  ocean: [() => ICON.ocean, "posez un océan"], temperature: [() => ICON.temperature, "température +2 °C"], card: [() => ICON.card, "piochez 1 carte"],
  tr: [() => ICON.tr, "NT +1"], colony: [() => ICON.colony, "installez une colonie (avec l'extension Colonies)"]};
function trackOf(name) {
  const [key, unit] = {"Température": ["temperature", "°C"], "Oxygène": ["oxygen", "%"], "Vénus": ["venus", "%"]}[name], [low, high] = S.limits[key];
  return {now: () => S[key], low, high, unit, bonus: S.tracks[key].map(([v, b]) => [v, ...TRACK_BONUS[b]])};
}
const trackPct = (name, t = trackOf(name)) => (t.now() - t.low) / (t.high - t.low) * 100;
const trackMarks = name => { const t = trackOf(name); return t.bonus.map(([v, icon]) => ({at: (v - t.low) / (t.high - t.low) * 100, icon: icon(), done: t.now() >= v})); };
function trackInfo(name) {
  const t = trackOf(name);
  const rows = t.bonus.map(([v, icon, text]) => `<li class="${t.now() >= v ? "done" : ""}"><b>${v} ${t.unit}</b>${icon()}<span>${text}${t.now() >= v ? " (déjà pris)" : ""}</span></li>`).join("");
  $("#zoom").innerHTML = `<div class="detail"><h3>${name} : ${t.now()} ${t.unit}</h3><p>Maximum sur ce plateau : ${t.high} ${t.unit}. Chaque cran rapporte 1 NT. Le joueur qui atteint ces cases gagne en plus :</p><ul class="bonuslist">${rows}</ul><small>Touchez pour fermer</small></div>`;
}
/* Plateau de MarsBot : ses pistes, et ce que déclenche la prochaine case de chacune. */
function trackIcon(what) {
  if ([".", "venus", "floater"].includes(what)) return "–";   // Vénus et flotteurs : sans effet sans cette mécanique
  if (what === "+") return "➜";
  if (what.startsWith("tr")) return `+${what.slice(2)}<small>NT</small>`;
  if (what.startsWith(">")) return "➜" + TAG[what.slice(1)];
  if (what === "milestone") return "🏆";
  if (what === "award") return "🥇";
  if (what === "temperature2") return ICON.temperature + "×2";
  return ICON[what] || "–";
}
function botHTML(p, i) {
  const b = p.bot, sc = Object.entries(p.score || {}).filter(([k]) => k !== "total").map(([k, v]) => `${k} ${v}`).join(" · ");
  const tracks = b.tracks.map(t => {
    const next = t.pos + 1, effect = next > 18 ? "fin" : t.skip.includes(next) ? "–" : trackIcon(t.layout[next]);
    return `<div class="trk"><span class="tt">${t.tags.map(x => TAG[x]).join("")}</span><div class="bar"><i style="width:${t.pos / 18 * 100}%"></i></div><b>${t.pos}</b><span class="nx" title="Prochaine case">${effect}</span></div>`;
  }).join("");
  return `<div class="panel player bot ${S.turn === i && !S.over ? "turn" : ""}" style="--pc:${COLORS[i]}">
  <div class="name"><span>🤖 MarsBot${S.first === i ? ' <small class="firstp" title="Premier joueur de la génération">1er</small>' : ""}${p.passed ? " (a passé)" : ""}</span><span class="tr">NT ${p.tr}</span></div>
  <small>Niveau ${b.level} · ${b.left} carte(s) à révéler${p.score ? ` · <span title="${esc(sc)}">score <b>${p.score.total}</b></span>` : ""}</small>
  <div class="botmoney">${resIcon("megacredits", p.res.megacredits)}<small>${b.rate} M€ = 1 point en fin de partie</small></div>
  <div class="tracks"><div class="trk head"><span>Piste</span><span></span><span></span><span>Ensuite</span></div>${tracks}</div>
  ${b.turn.length ? `<details class="botturn" open><summary>Son dernier tour</summary><ul>${b.turn.map(t => `<li>${esc(t)}</li>`).join("")}</ul></details>` : ""}</div>`;
}
function playerHTML(p, i) {
  if (p.bot) return botHTML(p, i);
  const res = Object.entries(RES).map(([k, [name, icon]]) => `<div title="${name}">${icon}<b>${p.res[k]}</b><span class="prod" title="Production">${p.prod[k] >= 0 ? "+" : ""}${p.prod[k]}</span></div>`).join("");
  const tags = Object.entries(p.tags).map(([t, n]) => `<span>${TAG[t]}${n}</span>`).join("");
  const sc = Object.entries(p.score || {}).filter(([k]) => k !== "total").map(([k, v]) => `${k} ${v}`).join(" · ");
  return `<div class="panel player ${S.turn === i && !S.over ? "turn" : ""}" style="--pc:${COLORS[i]}">
  <div class="name"><span>${S.ai?.includes(i) ? "🧠 " : ""}${esc(p.name)}${S.first === i && !S.solo ? ' <small class="firstp" title="Premier joueur de la génération">1er</small>' : ""}${p.passed ? " (a passé)" : ""}</span><span class="tr">NT ${p.tr}</span></div>
  <small>${esc(p.corp || "")} · ${p.handCount} en main${p.score ? ` · <span title="${esc(sc)}">score <b>${p.score.total}</b></span>` : ""}</small><div class="res">${res}</div><div class="tags">${tags}</div>${effectCards(p).length ? `<div class="chips">${effectCards(p).map(chip).join("")}</div>` : ""}${lastAction(i)}</div>`;
}
function lastAction(i) {
  const e = S.log.findLast(x => x.p === i);
  return e ? `<div class="last" onclick="replay(${e.n})">${kindIcon(e.k)} ${esc(e.t)}</div>` : "";
}
/* À qui le tour, puis les suivants : une section de couleur par joueur qui doit encore jouer. */
function turnHTML() {
  if (S.over) return `<span class="turnbadge" style="--pc:${COLORS[S.turn]}"><b>Partie terminée</b></span>`;
  const together = S.waiting && ["setup", "research"].includes(S.stage);   // chacun choisit sur son écran
  const n = S.players.length, order = together ? S.players.map((_, i) => (S.first + i) % n) : S.order;
  const next = order.map(i => `<i style="--pc:${COLORS[i]}" title="${esc(S.players[i].name)}">${esc([...S.players[i].name].slice(0, 2).join(""))}</i>`).join("");
  const label = together ? (S.stage === "setup" ? "Préparation" : "Recherche") : "Tour de " + esc(S.players[S.turn].name);
  return `<span class="turnbadge" style="--pc:${together ? "var(--text)" : COLORS[S.turn]}"><b>${label}</b>${S.solo ? "" : next}</span>`;
}

/* ---------- Turmoil : partis, délégués, événements mondiaux ---------- */
const PARTY = {"Mars First": ["Mars d'abord", "#c8653d"], Scientists: ["Scientifiques", "#dfe3e8"], Unity: ["Unité", "#5b8dd6"],
  Greens: ["Verts", "#4faa4f"], Reds: ["Rouges", "#d2394a"], Kelvinists: ["Kelvinistes", "#a58bd0"]};
const partyTag = k => `<span class="party" style="--party:${PARTY[k][1]}">${PARTY[k][0]}</span>`;
const whoIs = i => i < 0 ? "neutre" : esc(S.players[i].name);
const pawn = (i, leader) => `<span class="pawn ${leader ? "leader" : ""}" title="${leader ? "Chef : " : ""}${whoIs(i)}" style="background:${i < 0 ? "#8d8088" : COLORS[i]}">${leader ? "★" : ""}</span>`;
function turmoilHTML() {
  const t = S.turmoil;
  if (!t) return "";
  const me = S.viewer, policy = findAction("policy"), cost = t.cost[me];
  const rows = t.parties.map(p => {
    const pawns = p.delegates.map(([who, n]) => Array.from({length: n}, (_, k) => pawn(who, k === 0 && who === p.leader)).join("")).join("");
    const a = findAction("delegate", "party", p.key);
    return `<div class="area ${p.key === t.ruling ? "ruling" : ""}" style="--party:${PARTY[p.key][1]}"><div class="ah">${partyTag(p.key)}${p.key === t.ruling ? "<em>au pouvoir</em>" : ""}${p.key === t.dominant ? "<em>dominant</em>" : ""}
      <button ${a < 0 ? "disabled" : `onclick="act(S.actions[${a}])"`}>${ICON.delegate} ${cost ? cost + " M€" : "gratuit"}</button></div>
      <div class="pawns">${pawns || "<small>Aucun délégué</small>"}</div><small><b>Politique :</b> ${esc(p.policy)}<br><b>Bonus :</b> ${esc(p.bonus)}</small></div>`;
  }).join("");
  const event = (when, e) => e ? `<div class="gevent"><small>${when}</small><b>${esc(e.name)}</b><span>${esc(e.text)}</span></div>` : `<div class="gevent"><small>${when}</small><span>Aucun</span></div>`;
  return `<div class="panel p-turmoil"><h3>Turmoil</h3>
    <div class="tsum"><span>Président : ${pawn(t.chairman, true)} ${whoIs(t.chairman)}</span>${S.players.map((p, i) => `<span>${pawn(i)} ${ICON.influence}<b>${t.influence[i]}</b></span>`).join("")}<span>${ICON.delegate} ${t.reserve[me]} en réserve</span></div>
    ${policy < 0 ? "" : `<button class="primary policy" onclick="act(S.actions[${policy}])">Politique au pouvoir : ${esc(t.parties.find(p => p.key === t.ruling).policy)}</button>`}
    <div class="gevents">${event("Fin de cette génération", t.current)}${event("Suivante", t.coming)}${event("Dans deux générations", t.distant)}</div>
    <div class="areas">${rows}</div></div>`;
}

/* ---------- pioche : visible seulement par celui qui pioche ---------- */
const handsSeen = new Map(), chosenCards = new Set();
let dealt = "";
/* À chaque nouvel état : les cartes arrivées en main depuis la dernière fois que ce joueur a vu son écran. */
function showDrawn() {
  if (!S || veil) return;
  const before = handsSeen.get(S.viewer), now = S.hand.map(c => c.name);
  handsSeen.set(S.viewer, now);
  if (!before || S.over) return;
  const drawn = S.hand.filter(c => !before.includes(c.name) && !chosenCards.has(c.name));
  for (const n of now) chosenCards.delete(n);
  if (!drawn.length) return;
  $("#drawn")?.remove();
  const box = Object.assign(document.createElement("div"), {id: "drawn"});
  const shown = drawn.slice(0, 6), zoomedBefore = zoomed;
  box.innerHTML = `<b>${drawn.length > 1 ? `${drawn.length} cartes piochées` : "Carte piochée"}</b><div>${shown.map((c, i) => `<div class="flip" style="--i:${i}"><div class="back"></div>${cardHTML(c)}</div>`).join("")}</div>`;
  zoomed = zoomedBefore;
  document.body.append(box);
  setTimeout(() => box.remove(), 2600 + shown.length * 140);
}

/* ---------- tuiles colonies ---------- */
function gainIcon(t, kind, n) {
  if (Array.isArray(kind)) return kind;
  if (kind.startsWith("prod:")) return prodBox(resIcon(kind.slice(5)));
  if (kind === "cards" || kind === "swap") return ICON.card;
  if (kind === "resource") return ICON[t.resource.toLowerCase()];
  return resIcon(kind);
}
function coloniesHTML() {
  if (!S.colonyTiles.length) return "";
  const me = S.players[S.viewer];
  const tiles = S.colonyTiles.map((t, i) => {
    const [kind, amounts] = t.trade, trades = S.actions.filter(a => a.type === "trade" && a.index === i);
    const track = amounts.map((n, k) => `<span class="${k === t.track ? "on" : ""}">${Array.isArray(kind) ? prodBox(resIcon(kind[k].slice(5))) : n}${k < 3 ? `<i ${t.owners[k] != null ? `style="background:${COLORS[t.owners[k]]}"` : ""}></i>` : ""}</span>`).join("");
    return `<div class="colony ${t.active ? "" : "off"}"><div class="ch"><b>${esc(t.name)}</b>${Array.isArray(kind) ? "" : gainIcon(t, kind)}
      ${t.visitor != null ? `<span class="visit" style="color:${COLORS[t.visitor]}">${ICON.fleet} ${esc(S.players[t.visitor].name)}</span>` : trades.length ? `<button class="primary" onclick="tradeWindow(${i})">Commercer</button>` : ""}</div>
      <div class="track">${track}</div><small>${t.active ? `Installer : ${esc(t.buildText)} · Par colonie : ${t.owner[1]}` : "Inactive jusqu'à la première carte à " + ({Floater: "flotteurs", Microbe: "microbes", Animal: "animaux"})[t.resource]}${t.active ? gainIcon(t, t.owner[0]) : ""}${t.owner[0] === "swap" && t.active ? " puis défausse" : ""}</small></div>`;
  }).join("");
  return `<div class="panel p-colonies"><h3>Colonies · ${ICON.fleet} ${me.fleets} flotte(s) disponible(s)</h3><div class="colonies">${tiles}</div></div>`;
}
function tradeWindow(i) {
  const t = S.colonyTiles[i], names = {megacredits: "M€", energy: "énergie", titanium: "titane", floater: "flotteur (Titan Floating Launch-pad)"};
  const rows = S.actions.map((a, k) => a.type === "trade" && a.index === i ? `<button onclick="act(S.actions[${k}])">${S.tradeCosts[a.pay]} ${names[a.pay]}</button>` : "").join("");
  $("#overlay").innerHTML = `<div class="modal"><h2>Commercer avec ${esc(t.name)}</h2><p>Comment payer ?</p><div class="opts">${rows}<button onclick="renderOverlay()">Annuler</button></div></div>`;
}
const findAction = (type, key, val) => S.actions.findIndex(a => a.type === type && (key === undefined || a[key] === val));
const actButton = (i, label, right = "") => `<button ${i < 0 ? "disabled" : `onclick="act(S.actions[${i}])"`}><span>${label}</span><span>${right}</span></button>`;

/* L'écran de l'hôte donne le rythme : chaque coup d'une IA est montré avant de demander le suivant. */
let aiAsked = null;
function askAI() {
  if (S.over || !S.host || S.thinking == null || aiAsked === S.tick) return;
  const n = aiAsked = S.tick;
  setTimeout(() => { if (S && S.tick === n && S.thinking != null) api("tick", {n}); }, ["actions", "final_greenery"].includes(S.stage) ? 900 : 60);
}
function render() {
  if (!S) return newGameScreen();
  askAI();
  zoomed = [];
  const sideScroll = $("#side")?.scrollTop || 0;
  const me = S.players[S.viewer];
  const gains = {sell: {stock: {megacredits: 1}}, power: {production: {energy: 1}}, asteroid: {global: {temperature: 1}}, aquifer: {ocean: {}}, greenery: {greenery: {}}, city: {city: {}, production: {megacredits: 1}}, venus: {global: {venus: 1}}, colony: {colonies: {buildColony: {}}}};
  const std = Object.entries(S.standards).map(([k, v]) => actButton(findAction("standard", "key", k), v.name, (k === "sell" ? item("<b>−</b>" + ICON.card) : item(resIcon("megacredits", v.cost))) + '<b class="arrow">➜</b>' + effects(gains[k]))).join("");
  const conv = actButton(findAction("plants"), "Forêt", `<b>${me.plantCost}</b>${resIcon("plants")}<b class="arrow">➜</b>${ICON.greenery}`) + actButton(findAction("heat"), "Température", `<b>8</b>${resIcon("heat")}<b class="arrow">➜</b>${ICON.temperature}`);
  const goals = (list, type, cost) => list.map((g, i) => {
    const a = findAction(type, "index", i);
    return `<div class="goal"><span class="gi">${goalIcon(g.counter)}</span><div class="gn">${esc(g.name)}<small>${esc(g.desc)}</small>${g.ranks ? ranksHTML(g.ranks) : ""}</div>${g.owner != null ? `<span class="dot" style="background:${COLORS[g.owner]}"></span>` : `<button ${a < 0 ? "disabled" : `onclick="act(S.actions[${a}])"`}>${cost} M€</button>`}</div>`;
  }).join("");
  const hand = S.hand.map((c, i) => {
    const a = findAction("play", "index", i);
    return cardHTML(c, a >= 0 ? "can" : "", a >= 0 ? `onclick="playCard(${a})"` : "");
  }).join("") || "<p>Aucune carte en main.</p>";
  const tableau = i => S.players[i].bot ? S.players[i].bot.cards.map(c => cardHTML(c)).join("") || "<p>MarsBot n'a encore révélé aucune carte.</p>" : S.players[i].played.filter(c => !oneShot(c)).map(c => {
    const a = i === S.viewer ? S.actions.findIndex(x => x.type === "card" && x.name === c.name) : -1;
    return cardHTML(c, a >= 0 ? "can" : c.used ? "used" : "", a >= 0 ? `onclick="act(S.actions[${a}])" title="Utiliser l'action"` : "");
  }).join("");
  const tabs = [["hand", `Main (${S.hand.length})`], ...S.players.map((p, i) => ["p" + i, `Cartes jouées — ${esc(p.name)} (${(p.bot ? p.bot.cards : p.played).length})`])];
  const colonies = S.colonies.map(c => `${esc(c.name)} <span class="dot" style="background:${COLORS[c.owner]}"></span>`).join(" ");
  const d = S.decision;
  const oldLog = $("#log");
  $("#app").innerHTML = `<header><span class="gen">Génération ${S.generation}${S.lastGeneration ? " / " + S.lastGeneration : ""} <span class="mytr" title="Votre niveau de terraformation">· NT ${me.tr}</span></span>
  ${turnHTML()}
  ${gauge("Température", S.temperature + " °C", trackPct("Température"), "linear-gradient(90deg,#4aa3ff,#ff6a3d)", "", trackMarks("Température"))}
  ${gauge("Oxygène", S.oxygen + " %", trackPct("Oxygène"), "#8fe08f", "", trackMarks("Oxygène"))}
  ${S.venus == null ? "" : gauge("Vénus", S.venus + " %", trackPct("Vénus"), "linear-gradient(90deg,#5ab7d6,#f1d27a)", "venus", trackMarks("Vénus"))}
  <span class="seas" title="Océans posés">${ICON.ocean}<b>${S.oceans}/${S.limits.oceans[1]}</b></span>
  <span class="autosave">${window.MOBILE ? "" : autosaveText()}</span><button onclick="saveWindow()">💾 Sauvegarder</button><button onclick="loadWindow()">📂 Sauvegardes</button><button onclick="newGameScreen(true)">Nouvelle partie</button></header>
  ${d && d.kind === "space" ? `<div class="banner">${esc(me.name)} — ${esc(d.title)} : cliquez une case entourée.</div>` : ""}
  ${peek && S.over ? `<div class="banner">${esc(endTitle())} <button onclick="peek=false;render()">Revenir au score</button></div>` : ""}${peek && d ? `<div class="banner">Choix en attente <button onclick="peek=false;renderOverlay()">Revenir au choix</button></div>` : ""}
  <main><div class="col" id="side">${S.players.map(playerHTML).join("")}${actionPanel()}</div>
  <div class="col"><div class="panel p-board"><small class="mapname">Carte : ${esc(S.map)}</small>${boardSVG()}<div>${colonies ? "Hors de Mars : " + colonies : ""}</div></div>
  ${turmoilHTML()}${coloniesHTML()}
  <div class="actions"><b class="whose" style="color:${COLORS[S.turn]}">Au tour de ${esc(S.players[S.turn].name)}</b>${conv}${actButton(findAction("end"), "Finir mon tour")}${actButton(findAction("pass"), "<b>Passer (fin de génération)</b>")}</div>
  <div class="panel p-cards"><small class="piles">${ICON.card} Pioche : ${S.deck} · Défausse : ${S.discard}</small><div class="tabs">${tabs.map(([k, l]) => `<button class="${tab === k ? "on" : ""}" onclick="tab='${k}';render()">${l}</button>`).join("")}</div>
  <div class="cards">${tab === "hand" ? hand : tableau(+tab[1])}</div>${reminder(S.players[tab === "hand" ? S.viewer : +tab[1]])}</div></div>
  <div class="col"><div class="panel list p-std"><h3>Projets standards</h3>${std}</div>
  ${S.solo ? "" : `<div class="panel p-goals"><h3>Jalons</h3>${goals(S.milestones, "milestone", S.milestoneCost)}</div><div class="panel p-goals"><h3>Récompenses</h3>${goals(S.awards, "award", S.awardCost)}</div>`}
  <div class="panel p-log"><h3>Journal — touchez une ligne pour la revoir</h3><div id="log">${logHTML()}</div></div></div></main>`;
  fitHeader();
  const log = $("#log"), reading = oldLog && oldLog.clientHeight && oldLog.scrollTop + oldLog.clientHeight < oldLog.scrollHeight - 30;
  log.scrollTop = reading ? oldLog.scrollTop : 1e9;
  $("#side").scrollTop = sideScroll;
  renderOverlay();
}

/* hauteur de la barre fixe, pour placer la colonne de gauche juste dessous */
function fitHeader() {
  const h = $("#app > header");
  if (h) document.documentElement.style.setProperty("--hh", h.offsetHeight + "px");
}
addEventListener("resize", fitHeader);

/* ---------- fin de partie : détail des points et courbes ---------- */
const ALL_PARTS = ["NT", "Jalons", "Récompenses", "Forêts", "Villes", "Cartes", "Politique", "Réseau neuronal", "M€"];
const parts = () => ALL_PARTS.filter(k => S.players.some(p => k in p.score));
let endTab = "result", endPart = "total", endRes = "megacredits", endAt = null;
const endSet = (key, v) => { if (key === "tab") { endTab = v; endAt = null; } else if (key === "part") endPart = v; else if (key === "res") endRes = v; else if (endAt === v) return; else endAt = v; renderOverlay(); };
const who = i => `<span class="dot" style="background:${COLORS[i]}"></span> ${esc(S.players[i].name)}`;
function resultTable() {
  const best = Math.max(...S.players.map(p => p.score.total));
  const row = (label, key, cls = "") => `<tr class="${cls}"><th>${label}</th>${S.players.map(p => `<td class="${key === "total" && p.score.total === best ? "best" : ""}">${p.score[key] ?? "–"}</td>`).join("")}</tr>`;
  return `<table class="stats"><thead><tr><th></th>${S.players.map((p, i) => `<th>${who(i)}<small>${esc(p.corp || "")}</small></th>`).join("")}</tr></thead>
    <tbody>${parts().map(k => row(k, k)).join("")}${row("Total", "total", "total")}</tbody></table>`;
}
const endTitle = () => S.result ? S.result[0].toUpperCase() + S.result.slice(1) : "Partie terminée";
/* D'où viennent les points des jalons, des récompenses et des cartes. */
function detailsHTML() {
  const d = S.details;
  if (!d) return "";
  const pts = n => `<b class="won ${n < 0 ? "minus" : n ? "" : "nil"}">${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n)}</b>`;
  const goals = d.milestones.map(([name, i]) => `<li><span>${esc(name)}</span><span>${who(i)}</span>${pts(5)}</li>`).join("");
  const awards = d.awards.map(a => `<li class="head"><span>${esc(a.name)}</span><small>financée par ${esc(S.players[a.by].name)}</small></li>${a.rows.map(([i, v, n]) => `<li class="sub"><span>${who(i)}</span><span>${v}</span>${pts(n)}</li>`).join("")}`).join("");
  const cards = S.players.map((p, i) => {
    const list = d.cards[i];
    return `<details class="cardpoints"><summary><span>${who(i)}</span><small>${list.length} carte${list.length > 1 ? "s" : ""} à points</small>${pts(p.score.Cartes)}</summary><ul>${list.map(([name, n]) => {
      const c = p.played.find(x => x.name === name);
      return `<li ${c ? `class="see" onclick="zoom(${zoomed.push(c) - 1})"` : ""}><span>${esc(name)}</span><span>${c?.resources ? `${c.resources} ${ICON[String(c.resourceType).toLowerCase()] || (c.resourceType === "Microbe" ? tagIcon("microbe") : ICON.resource)}` : ""}</span>${pts(n)}</li>`;
    }).join("") || "<li><span>Aucune</span></li>"}</ul></details>`;
  }).join("");
  const solo = S.solo;
  return `<div class="details">${solo ? "" : `<h3>🏆 Jalons</h3><ul>${goals || "<li><span>Aucun jalon revendiqué</span></li>"}</ul><h3>🥇 Récompenses</h3><ul>${awards || "<li><span>Aucune récompense financée</span></li>"}</ul>`}<h3>🃏 Cartes</h3>${cards}</div>`;
}
/* Une courbe par joueur ; toucher une génération affiche ses valeurs sous le graphique. */
function curves(value) {
  const stats = S.stats, n = stats.length, series = S.players.map((_, i) => stats.map(s => value(s.players[i])));
  const all = series.flat(), low = Math.min(0, ...all), top = Math.max(1, ...all);
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200].find(s => (top - low) / s <= 5) || 500;
  const y0 = Math.floor(low / step) * step, y1 = Math.ceil(top / step) * step;
  const L = 30, R = 276, T = 10, B = 180, X = k => L + (R - L) * (n > 1 ? k / (n - 1) : 0), Y = v => B - (B - T) * (v - y0) / (y1 - y0);
  const at = Math.min(endAt ?? n - 1, n - 1);
  let g = "";
  for (let v = y0; v <= y1; v += step) g += `<line x1="${L}" x2="${R}" y1="${Y(v)}" y2="${Y(v)}" class="${v === 0 ? "zero" : "grid"}"/><text x="${L - 6}" y="${Y(v) + 3.5}" text-anchor="end">${v}</text>`;
  stats.forEach((s, k) => { g += `<text x="${X(k)}" y="${B + 15}" text-anchor="middle" class="${k === at ? "on" : ""}">${s.label === "Départ" ? "Dép." : s.label}</text>`; });
  g += `<line x1="${X(at)}" x2="${X(at)}" y1="${T}" y2="${B}" class="cursor"/>`;
  series.forEach((v, i) => { g += `<polyline points="${v.map((x, k) => `${X(k)},${Y(x)}`).join(" ")}" style="stroke:${COLORS[i]}"/>`; });
  series.forEach((v, i) => { g += `<circle cx="${X(at)}" cy="${Y(v[at])}" r="4.5" style="fill:${COLORS[i]}"/>`; });
  const ends = series.map((v, i) => ({i, y: Y(v[n - 1])})).sort((a, b) => a.y - b.y);   // noms au bout des courbes, sans chevauchement
  ends.forEach((e, k) => { if (k) e.y = Math.max(e.y, ends[k - 1].y + 13); });
  const over = Math.max(0, ends.at(-1).y - B);
  for (const e of ends) { const name = S.players[e.i].name; g += `<circle cx="${R + 10}" cy="${e.y - over}" r="3.5" style="fill:${COLORS[e.i]};stroke:none"/><text x="${R + 17}" y="${e.y - over + 3.5}" class="name">${esc(name.length > 9 ? name.slice(0, 8) + "…" : name)}</text>`; }
  const w = n > 1 ? (R - L) / (n - 1) : R - L;
  stats.forEach((_, k) => { g += `<rect x="${X(k) - w / 2}" y="0" width="${w}" height="${B + 20}" fill="transparent" onpointerenter="endSet('at',${k})" onclick="endSet('at',${k})"/>`; });
  const label = s => s.label === "Départ" ? "Au départ" : s.label === "Fin" ? "Fin de partie" : "Fin de génération " + s.label;
  return `<svg class="curves" viewBox="0 0 345 200">${g}</svg>
    <div class="reading"><b>${label(stats[at])}</b>${series.map((v, i) => `<span>${who(i)} <b>${v[at]}</b></span>`).join("")}</div>
    <details class="alldata"><summary>Toutes les valeurs</summary><table class="stats"><thead><tr><th>Génération</th>${S.players.map((_, i) => `<th>${who(i)}</th>`).join("")}</tr></thead>
    <tbody>${stats.map((s, k) => `<tr><th>${s.label}</th>${series.map(v => `<td>${v[k]}</td>`).join("")}</tr>`).join("")}</tbody></table></details>`;
}
function endStats() {
  const tabs = [["result", "Résultat"], ["points", "Points"], ["prod", "Productions"]];
  const chips = (list, key, current) => `<div class="tabs small">${list.map(([k, l]) => `<button class="${k === current ? "on" : ""}" onclick="endSet('${key}','${k}')">${l}</button>`).join("")}</div>`;
  let body = resultTable() + detailsHTML();
  if (endTab === "points") body = chips([["total", "Total"], ...parts().map(k => [k, k])], "part", endPart) + curves(p => p.score[endPart] ?? 0);
  if (endTab === "prod") body = chips(Object.entries(RES).map(([k, [name, icon]]) => [k, icon + name]), "res", endRes) + curves(p => p.prod[endRes]) + (S.players.some(p => p.bot) ? "<p><small>MarsBot ne produit rien : sa courbe montre la position de la piste correspondante.</small></p>" : "");
  return `<div class="tabs">${tabs.map(([k, l]) => `<button class="${k === endTab ? "on" : ""}" onclick="endSet('tab','${k}')">${l}</button>`).join("")}</div>${body}`;
}

/* Le plateau final, avec un bouton pour revenir au score. */
function seeBoard() { peek = true; render(); if (window.MOBILE) show("board"); }

/* ---------- fenêtres ---------- */
/* Le bouton dit ce qu'il valide : l'action, le nombre de cartes et la somme en jeu. */
function confirmLabel(d, n) {
  const title = d.title.replace(S.players[d.player].name + " : ", "").toLowerCase();
  const cards = `${n} carte${n > 1 ? "s" : ""}`;
  const [what, price] = /(^| )achete/.test(title) ? ["l'achat", 3] : /^vendez/.test(title) ? ["la vente", 1] : /défaussez/.test(title) ? ["la défausse", /2 m€/.test(title) ? 2 : 0]
    : /gardez/.test(title) ? ["la pioche", 0] : /^reprenez/.test(title) ? ["la reprise", 0] : ["", 0];
  if (!n) return what === "l'achat" ? "Valider sans acheter de carte" : "Valider sans choisir de carte";
  return what ? `Valider ${what} de ${cards}${price ? ` (${price * n} M€)` : ""}` : `Valider ${cards}`;
}
/* Classement d'une récompense, aux couleurs des joueurs ; les ex æquo partagent la même place. */
function ranksHTML(ranks) {
  const places = [...new Set(ranks.map(r => r[0]))];
  return `<div class="ranks">${places.map(n => `<span class="place"><em>${n === 1 ? "1er" : n + "e"}</em>${ranks.filter(r => r[0] === n).map(([, i, v]) => `<b style="--pc:${COLORS[i]}" title="${esc(S.players[i].name)}">${v}</b>`).join("")}</span>`).join("")}</div>`;
}
/* Corporation et préludes déjà choisis, toujours visibles en haut des choix de départ. */
function startStrip(cards, wanted = cards.length) {
  const slots = cards.map(c => `<button class="start ${c.type}" onclick="zoom(${zoomed.push(c) - 1})" title="Voir la carte"><span class="tg">${tagRow(c)}</span><b>${esc(c.name)}</b><span class="fx">${iconsHTML(c)}</span></button>`);
  if (wanted > cards.length) {
    const corp = cards[0]?.type === "corporation";
    if (!corp) slots.unshift(`<span class="start empty">Corporation ?</span>`);
    while (slots.length < wanted) slots.push(`<span class="start empty">Prélude ?</span>`);
  }
  return `<div class="startstrip">${slots.join("")}</div>`;
}
/* Une option qui désigne une carte : ses badges, ses pictogrammes et son texte, pour choisir en connaissance de cause. */
function cardFacts(c) {
  const held = c.resources == null ? "" : `<span class="held">${c.resourceType === "Microbe" ? tagIcon("microbe") : ICON[String(c.resourceType).toLowerCase()] || ICON.resource}<b>${c.resources}</b></span>`;
  return `<span class="fx">${iconsHTML(c)}</span><span class="facts">${held}${vpBadge(c)}${c.points && c.victoryPoints != null && typeof c.victoryPoints !== "number" ? `<small>${c.points} PV actuellement</small>` : ""}</span>${c.text ? `<small class="what">${esc(c.text)}</small>` : ""}`;
}
function aboutHTML(x, i) {
  const c = x.about;
  return `<button class="about ${c.type}" onclick="answer([${i}])"><span class="top"><b>${esc(x.label)}</b><span class="tg">${tagRow(c)}</span></span>${cardFacts(c)}</button>`;
}
/* La carte dont l'effet demande ce choix. */
const sourceHTML = c => `<div class="about source ${c.type}"><span class="top"><b>${esc(c.name)}</b><span class="tg">${tagRow(c)}</span></span>${cardFacts(c)}</div>`;
/* Mode test : toutes les cartes sont proposées, un filtre aide à les trouver. */
let pickFilter = ["", ""];
const filterBox = (n, list) => list.length > 10 ? `<input class="pickfilter" id="pickfilter${n}" placeholder="Rechercher un nom ou un effet" value="${esc(pickFilter[n])}" oninput="pickFilter[${n}]=this.value;filterPicks()">` : "";
function filterPicks() {
  document.querySelectorAll("#overlay .cards.big").forEach((box, n) => {
    const wanted = pickFilter[n].trim().toLowerCase();
    for (const c of box.children) c.hidden = !c.textContent.toLowerCase().includes(wanted) && !c.classList.contains("picked");
  });
}
function renderOverlay() {
  const typing = document.activeElement?.classList?.contains("pickfilter") ? [document.activeElement.id, document.activeElement.selectionStart] : null;
  const o = $("#overlay"), d = S.decision;
  if (veil) {
    const name = esc(S.players[S.viewer].name);
    o.innerHTML = window.MOBILE ? `<div class="modal veil" style="--pc:${COLORS[S.viewer]}"><div class="askicon">📱</div><h2>Passez ${window.PC ? "l'ordinateur" : "le téléphone"} à<br><b>${name}</b></h2><button class="primary" onclick="unveil()">Je suis ${name}</button></div>`
      : `<div class="modal" style="background:#140d12"><h2>Passez l'ordinateur à ${name}</h2></div>`;
    o.style.background = "#140d12";
    return;
  }
  o.style.background = "";
  if (S.over) {
    const open = !!o.querySelector(".alldata[open]"), y = o.firstElementChild?.scrollTop || 0;
    o.innerHTML = peek ? "" : `<div class="modal end"><h2>${esc(endTitle())}</h2>${endStats()}<button class="primary" onclick="newGameScreen(true)">Nouvelle partie</button> <button onclick="seeBoard()">Voir le plateau</button></div>`;
    if (!peek) { const all = o.querySelector(".alldata"); if (all) all.open = open; o.firstElementChild.scrollTop = y; }
    return;
  }
  if (!d || d.kind === "space" || peek) { o.innerHTML = ""; return; }
  let body, title = d.title;
  if (d.then) {   // corporation et préludes sur le même écran
    title = `${S.players[d.player].name} : corporation et préludes`;
    const part = (n, label, list, chosen, need, fn) => `<h3 class="pickhead ${chosen.length === need ? "done" : ""}"><span>${n}</span>${label}<b>${chosen.length === need ? "✓" : `${chosen.length}/${need}`}</b></h3>
      ${filterBox(n - 1, list)}<div class="cards big">${list.map((x, i) => cardHTML(x.card, "pick " + (chosen.includes(i) ? "picked" : ""), `onclick="${fn}(${i})"`)).join("")}</div>`;
    const ready = picks.length === d.min && picks2.length === d.then.min;
    const chosen = [...picks.map(i => d.options[i]), ...picks2.map(i => d.then.options[i])].map(x => x.card);
    body = startStrip(chosen, d.min + d.then.min) + part(1, "Choisissez 1 corporation", d.options, picks, d.min, "toggle") + part(2, `Choisissez ${d.then.min} préludes`, d.then.options, picks2, d.then.min, "toggle2")
      + (d.refs?.length ? `<h3 class="sep">Vos cartes de départ, à acheter ensuite</h3><div class="cards refs">${d.refs.map(c => cardHTML(c)).join("")}</div>` : "")
      + `<div class="pickfoot"><small>${chosen.length} choisie(s) sur ${d.min + d.then.min}</small><button class="primary" ${ready ? "" : "disabled"} onclick="api('answer', {picks, then: picks2})">Valider 1 corporation et ${d.then.min} préludes</button></div>`;
  } else if (d.kind === "cards") {
    const need = d.min === d.max ? `Choisissez ${d.min}` : `Choisissez de ${d.min} à ${d.max}`;
    const buying = /(^| )achete/.test(d.title.toLowerCase());
    d.options.forEach((x, i) => { x.card.spent = buying ? 3 * (picks.length + !picks.includes(i)) : 0; });   // ce qui restera après l'achat
    const legend = d.options.some(x => x.card.avail) ? PLAY_LEGEND : "", big = d.options.length > 10 && !d.options[0].card.avail;
    body = `${d.chosen?.length ? startStrip(d.chosen) : ""}<p>${need} — ${picks.length} sélectionnée(s)</p>${legend}${big ? filterBox(0, d.options) : ""}<div class="cards ${big ? "big" : ""}">${d.options.map((x, i) => cardHTML(x.card, "pick " + (picks.includes(i) ? "picked" : ""), `onclick="toggle(${i})"`)).join("")}</div>
    ${d.refs?.length ? `<h3 class="sep">Vos cartes et options, pour vous aider à choisir</h3><div class="cards refs">${d.refs.map(c => cardHTML(c)).join("")}</div>` : ""}
    <button class="primary" ${picks.length < d.min || picks.length > d.max ? "disabled" : ""} onclick="answer(picks)">${confirmLabel(d, picks.length)}</button>`;
  } else body = `${d.source ? sourceHTML(d.source) : ""}<div class="opts">${d.options.map((x, i) => x.about ? aboutHTML(x, i) : `<button onclick="answer([${i}])">${esc(x.label)}</button>`).join("")}</div>`;
  const scroll = o.firstElementChild?.scrollTop || 0;
  // cartes proposées (achat, draft, choix) : distribuées une à une la première fois qu'on les voit
  const offer = d.kind === "cards" ? [S.viewer, d.title, S.generation, ...d.options.map(x => x.card.name)].join("|") : "";
  const deal = offer && offer !== dealt && d.options.length <= 10 && !d.options.every(x => S.hand.some(c => c.name === x.card.name));
  if (offer) dealt = offer;
  o.innerHTML = `<div class="modal ${deal ? "dealing" : ""}"><h2 style="color:${COLORS[d.player]}">${esc(title)}</h2>${body} <button onclick="peek=true;render()">Voir le plateau</button></div>`;
  if (pickFilter.some(Boolean)) filterPicks();
  o.firstElementChild.scrollTop = scroll;
  if (typing) { const box = document.getElementById(typing[0]); box?.focus({preventScroll: true}); box?.setSelectionRange(typing[1], typing[1]); }
}
function toggle(i) {
  if (picks.includes(i)) picks = picks.filter(x => x !== i);
  else if (S.decision.max === 1) picks = [i];
  else if (picks.length < S.decision.max) picks.push(i);
  renderOverlay();
}

function toggle2(i) {
  const max = S.decision.then.max;
  if (picks2.includes(i)) picks2 = picks2.filter(x => x !== i);
  else if (picks2.length < max) picks2.push(i);
  else picks2 = [...picks2.slice(1), i];   // le plus ancien choix laisse sa place
  renderOverlay();
}
function unveil() { veil = false; render(); showDrawn(); }

let pay = null;
function playCard(a) {
  const action = S.actions[a];
  if (!action.usable.length) return act(action);
  const card = S.hand[action.index];
  openPay({...action, title: card.name, price: card.price, body: deal(card), go: "Jouer", run: payment => act({...action, payment})});
}
function openPay(p) {
  pay = {...p, amounts: Object.fromEntries(p.usable.map(r => [r, p.auto[r] || 0]))};
  payWindow();
}
/* Action bleue payable en acier, titane ou chaleur : l'option s'il y en a plusieurs, puis le paiement. */
let wayAction = null;
function chooseWay(action) {
  wayAction = action;
  if (action.ways.length === 1) return takeWay(0);
  $("#overlay").innerHTML = `<div class="modal"><h2>${esc(action.name)} : choisissez</h2><div class="opts">${action.ways.map((w, i) => `<button onclick="takeWay(${i})">${esc(w.label)}</button>`).join("")}</div><button onclick="renderOverlay()">Annuler</button></div>`;
}
function takeWay(i) {
  const {ways, ...action} = wayAction, w = ways[i];
  if (w.choice !== null) action.choice = w.choice;
  if (!w.usable.length) return act({...action, payment: {}});
  openPay({...w, title: action.name, price: w.cost, body: w.label === action.name ? "" : `<p>${esc(w.label)}</p>`, go: "Utiliser", run: payment => act({...action, payment})});
}
/* « 2 M€ + 1 titane », et ce qui est perdu quand le métal vaut plus que le prix. */
function paySummary(left, over) {
  const parts = [...(left ? [`${left} M€`] : []), ...pay.usable.filter(r => pay.amounts[r]).map(r => `${pay.amounts[r]} ${esc(pay.rates[r][0].toLowerCase())}`)];
  return `<p class="paysum">Vous dépensez : <b>${parts.join(" + ") || "rien"}</b></p>${over > 0 ? `<p class="paylost">⚠️ ${over} M€ de valeur perdus : le jeu ne rend pas la monnaie.</p>` : ""}`;
}
function payWindow() {
  const action = pay, me = S.players[S.viewer];
  let left = pay.price;
  for (const [r, n] of Object.entries(pay.amounts)) left -= n * action.rates[r][1];
  const over = -left;
  left = Math.max(0, left);
  const rows = action.usable.map((r, i) => `<div class="step">${(RES[r]?.[1] || ICON.resource).replace("<svg ", '<svg width="22" height="22" ')} ${esc(action.rates[r][0])} (${action.rates[r][1]} M€)
    <button onclick="bump(${i},-1)">−</button><b>${pay.amounts[r]}</b><button onclick="bump(${i},1)">+</button></div>`).join("");
  $("#overlay").innerHTML = `<div class="modal"><h2>${esc(pay.title)} : ${pay.price} M€</h2>${pay.body}${rows}<p>Reste à payer en M€ : <b>${left}</b> (vous avez ${me.res.megacredits})</p>${paySummary(left, over)}
  <button class="primary" ${left > me.res.megacredits ? "disabled" : ""} onclick="pay.run(pay.amounts)">${pay.go}</button> <button onclick="renderOverlay()">Annuler</button></div>`;
}
function bump(i, n) {
  const r = pay.usable[i];
  pay.amounts[r] = Math.max(0, Math.min(pay.rates[r][2], pay.amounts[r] + n));
  payWindow();
}

let pcColors = [0, 1, 2, 3, 4];
try { const saved = JSON.parse(memory.get("colors")); if (Array.isArray(saved) && saved.length === 5 && saved.every(c => PALETTE[c])) pcColors = saved; } catch { /* couleurs par défaut */ }
function pcColor(i) {
  pickColor($("#n" + (i + 1)).value, pcColors[i], pcColors.slice(0, +$("#mode").value), c => {
    const other = pcColors.indexOf(c);
    if (other >= 0) pcColors[other] = pcColors[i];   // couleur d'une place inutilisée : on échange
    pcColors[i] = c;
    memory.set("colors", JSON.stringify(pcColors));
    document.querySelectorAll("#names .swatch").forEach((b, k) => b.style.background = PALETTE[pcColors[k]][1]);
  });
}
function newGameScreen(cancel) {
  $("#overlay").style.background = "";
  $("#overlay").innerHTML = `<div class="modal"><h2>Nouvelle partie</h2><div class="opts">
  <select id="mode" onchange="modeChanged()">${[2, 3, 4, 5, 1].map(n => `<option value="${n}">${n === 1 ? "Solo" : n + " joueurs sur le même PC"}</option>`).join("")}</select>
  <div id="names" class="opts">${[1, 2, 3, 4, 5].map(i => `<div class="namerow" ${i > 2 ? "hidden" : ""}><button class="swatch" title="Choisir la couleur" style="background:${PALETTE[pcColors[i - 1]][1]}" onclick="pcColor(${i - 1})"></button><input id="n${i}" value="Joueur ${i}" maxlength="20"></div>`).join("")}</div>
  <label><input type="checkbox" id="prelude" checked> Avec les préludes</label>
  <label id="draftrow"><input type="checkbox" id="draft"> Draft des cartes (début et chaque génération)</label>
  <div id="setupbox" class="opts">${setupHTML()}</div>
  ${banButton()}
  <button class="primary" onclick="start()">Commencer</button><button onclick="loadWindow()">📂 Charger une partie</button><button onclick="location.href='/bluetooth'">📱 Jouer avec des téléphones (Bluetooth)</button>${cancel ? '<button onclick="render()">Annuler</button>' : ""}</div></div>`;
}
function modeChanged() {
  const n = +$("#mode").value;
  for (let i = 1; i <= 5; i++) $("#n" + i).parentElement.hidden = i > n;
  $("#setupbox").innerHTML = setupHTML();
}
function start() {
  const names = [1, 2, 3, 4, 5].slice(0, +$("#mode").value).map(i => $("#n" + i).value);
  seen = null; veil = false; clearTimeout(veilTimer); tab = "hand";
  api("new", {names, colors: pcColors.slice(0, names.length), prelude: $("#prelude").checked, draft: names.length + aiCount() > 1 && $("#draft").checked, banned: [...banned], ...setupBody()});
}
$("#zoom").onclick = () => zoom();
if (!window.MOBILE) api("state");
