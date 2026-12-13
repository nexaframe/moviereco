// Bewerten durch Wischen. Rechts = gut (8), links = nicht meins (3), hoch = großartig (10), runter = kenne ich nicht.
(() => {
  const root = document.getElementById("swipe");
  if (!root) return;
  const media = root.dataset.media;
  const deck = document.getElementById("deck");
  const done = document.getElementById("done");
  const count = document.getElementById("count");
  const undoBtn = document.getElementById("undo");
  const POSTER = "https://image.tmdb.org/t/p/w500";
  const ACTIONS = {
    gut: { action: "score", score: 8, label: "Gut", dx: 1, dy: 0 },
    super: { action: "score", score: 10, label: "Großartig", dx: 0, dy: -1 },
    nein: { action: "score", score: 3, label: "Nicht meins", dx: -1, dy: 0 },
    unbekannt: { action: "unbekannt", label: "Kenne ich nicht", dx: 0, dy: 1 },
  };
  let queue = JSON.parse(document.getElementById("queue").textContent);
  const seen = new Set(queue.map(t => t.id));
  let history = [];
  let loading = false;

  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  function cardHtml(t) {
    const rating = t.vote_count >= 50 ? `<span class="dot"></span>TMDB ${t.vote_average.toFixed(1).replace(".", ",")}` : "";
    const runtime = t.runtime ? `<span class="dot"></span>${t.runtime} Min` : "";
    const poster = t.poster_path ? `<img src="${POSTER}${t.poster_path}" alt="" draggable="false">` : `<div class="noimg"></div>`;
    const trailer = t.trailer ? `<a class="trailer" href="https://www.youtube.com/watch?v=${esc(t.trailer)}" target="_blank" rel="noopener">▶ Trailer</a>` : "";
    return `${poster}<div class="stamp"></div>
      <div class="info"><p class="kicker">Kennst du das?</p><h2>${esc(t.title)}</h2>
      <p class="meta">${t.year ?? ""}${runtime}${rating}</p><p class="overview">${esc(t.overview)}</p>${trailer}</div>`;
  }

  function render() {
    deck.innerHTML = "";
    queue.slice(0, 2).reverse().forEach((t, i, arr) => {
      const el = document.createElement("article");
      el.className = "swipe-card" + (i === arr.length - 1 ? " top" : " under");
      el.innerHTML = cardHtml(t);
      deck.appendChild(el);
    });
    queue.slice(2, 5).forEach(t => { if (t.poster_path) new Image().src = POSTER + t.poster_path; });
    done.hidden = queue.length > 0;
    document.getElementById("buttons").hidden = queue.length === 0;
    const top = deck.querySelector(".top");
    if (top) attachDrag(top);
    if (queue.length < 6) refill();
  }

  async function refill() {
    if (loading) return;
    loading = true;
    try {
      const r = await fetch(`/api/bewerten?media=${media}&exclude=${[...seen].join(",")}`);
      const more = (await r.json()).filter(t => !seen.has(t.id));
      more.forEach(t => seen.add(t.id));
      const wasEmpty = queue.length === 0;
      queue.push(...more);
      if (wasEmpty && more.length) render();
    } finally { loading = false; }
  }

  function send(t, key) {
    const a = ACTIONS[key];
    fetch("/api/bewerten", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title_id: t.id, action: a.action, score: a.score }) })
      .then(r => r.json()).then(d => { if (d.ok) count.textContent = `${d.n_rated} bewertet`; })
      .catch(() => { count.textContent = "Speichern fehlgeschlagen, bitte neu laden"; });
  }

  function decide(key) {
    const el = deck.querySelector(".top");
    if (!el || !queue.length) return;
    const a = ACTIONS[key];
    const t = queue.shift();
    history.push(t);
    undoBtn.hidden = false;
    send(t, key);
    el.style.transition = "transform .25s ease-out, opacity .25s";
    el.style.transform = `translate(${a.dx * 140}%, ${a.dy * 120}%) rotate(${a.dx * 18}deg)`;
    el.style.opacity = "0";
    setTimeout(render, 180);
  }

  function undo() {
    const t = history.pop();
    if (!t) return;
    fetch("/api/bewerten", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title_id: t.id, action: "undo" }) })
      .then(r => r.json()).then(d => { if (d.ok) count.textContent = `${d.n_rated} bewertet`; });
    queue.unshift(t);
    undoBtn.hidden = history.length === 0;
    render();
  }

  function attachDrag(el) {
    const stamp = el.querySelector(".stamp");
    let x0 = 0, y0 = 0, dx = 0, dy = 0, dragging = false;
    const which = () => (Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "gut" : "nein") : (dy < 0 ? "super" : "unbekannt"));
    el.addEventListener("pointerdown", e => {
      if (e.target.closest("a")) return;
      dragging = true; x0 = e.clientX; y0 = e.clientY; dx = dy = 0;
      el.setPointerCapture(e.pointerId); el.style.transition = "none";
    });
    el.addEventListener("pointermove", e => {
      if (!dragging) return;
      dx = e.clientX - x0; dy = e.clientY - y0;
      el.style.transform = `translate(${dx}px, ${dy}px) rotate(${dx / 20}deg)`;
      const dist = Math.max(Math.abs(dx), Math.abs(dy));
      stamp.textContent = dist > 30 ? ACTIONS[which()].label : "";
      stamp.className = "stamp " + (dist > 30 ? which() : "");
    });
    const end = () => {
      if (!dragging) return;
      dragging = false;
      const dist = Math.max(Math.abs(dx), Math.abs(dy));
      if (dist > 90) { decide(which()); return; }
      el.style.transition = "transform .2s"; el.style.transform = ""; stamp.textContent = ""; stamp.className = "stamp";
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
  }

  document.querySelectorAll("#buttons button").forEach(b => b.addEventListener("click", () => decide(b.dataset.act)));
  undoBtn.addEventListener("click", undo);
  document.addEventListener("keydown", e => {
    if (e.target.matches("input, textarea")) return;
    const map = { ArrowRight: "gut", ArrowLeft: "nein", ArrowUp: "super", ArrowDown: "unbekannt" };
    if (map[e.key]) { e.preventDefault(); decide(map[e.key]); }
    if (e.key === "Backspace") { e.preventDefault(); undo(); }
  });
  render();
})();
