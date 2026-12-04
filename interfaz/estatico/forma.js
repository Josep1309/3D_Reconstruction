// Pestaña «Forma ideal»: ajusta un plano, esfera, cilindro o caja a la nube de la pose y colorea
// cada punto por su desviación (procesamiento/formas.py, GET /api/forma_ideal y …/mapa).
"use strict";

const fi = { forma: "esfera", visor: null, nube: null, res: null, mapa: null, turno: 0, vista: "3d" };

async function cargarIdeal() {
  const info = infoPose(), clave = `${est.cat}/${est.pose}`;
  $("#fi-vacio").classList.toggle("oculto", !!info?.reconstruida);
  $("#fi-cuerpo").classList.toggle("oculto", !info?.reconstruida);
  if (!info?.reconstruida) return;
  if (fi.res && fi.res.clave !== clave) limpiarIdeal();  // otra pose: el resultado anterior no sirve
  if (!fi.visor) {
    try { fi.visor = new VisorNube($("#fi-lienzo")); }
    catch (err) { $("#fi-info3d").textContent = err.message; return; }
  }
  if (fi.nube !== clave) {
    fi.nube = clave;
    $("#fi-info3d").textContent = t("cargando");
    try {
      const r = await fetch(`/api/nube?cat=${est.cat}&pose=${est.pose}&max=600000&indices=1`);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `HTTP ${r.status}`);
      const buf = await r.arrayBuffer();
      if (fi.nube !== clave) return;
      fi.visor.cargar(buf, true);
      fi.visor.setColor("profundidad");
      $("#fi-info3d").textContent = t("md_n_puntos", { n: fi.visor.n.toLocaleString(locale()) });
    } catch (err) { fi.nube = null; $("#fi-info3d").textContent = t("error_x", { m: err.message }); return; }
  }
  const tex = $("#fi-textura"), src = `/api/imagen?cat=${est.cat}&pose=${est.pose}&tipo=textura&ancho=1280&v=${version("absoluta")}`;
  if (!tex.src.endsWith(src)) { tex.onload = () => pintarColoresIdeal(); tex.src = src; }
  pintarColoresIdeal();
}

function limpiarIdeal() {
  fi.res = null; fi.mapa = null; fi.turno++;
  $("#fi-resultado").classList.add("oculto");
  $("#fi-estado").textContent = "";
  fi.visor?.setColor("profundidad");
  const c = $("#fi-lienzo2d");
  c.getContext("2d").clearRect(0, 0, c.width, c.height);
  pintarLeyendaIdeal();
}

const numero = (sel) => {
  const v = parseFloat(String($(sel).value).replace(",", "."));
  return Number.isFinite(v) && v > 0 ? v : null;
};

function pintarCamposIdeal() {
  for (const b of $$("#fi-formas button")) b.classList.toggle("activo", b.dataset.forma === fi.forma);
  for (const c of $$(".fi-campo[data-para]")) c.classList.toggle("oculto", !c.dataset.para.split(" ").includes(fi.forma));
}

async function compararIdeal() {
  if (!est.pose) return;
  const turno = ++fi.turno, clave = `${est.cat}/${est.pose}`;
  const q = new URLSearchParams({ cat: est.cat, pose: est.pose, forma: fi.forma, k: $("#fi-k").value,
    principal: $("#fi-principal").checked ? "1" : "0", tol: String(numero("#fi-tol") ?? 0) });
  if (["esfera", "cilindro"].includes(fi.forma) && numero("#fi-diametro")) q.set("diametro", numero("#fi-diametro"));
  if (fi.forma === "caja") {
    const lados = String($("#fi-lados").value).replace(/,(?=\d)/g, ".").split(/[^\d.]+/).map(parseFloat).filter((x) => x > 0);
    if (lados.length) q.set("lados", lados.slice(0, 3).join(","));
  }
  $("#fi-comparar").disabled = true;
  $("#fi-estado").textContent = t("fi_calculando");
  try {
    const res = await api(`/api/forma_ideal?${q}`);
    const r = await fetch(`/api/forma_ideal/mapa?${q}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `HTTP ${r.status}`);
    const buf = await r.arrayBuffer();
    if (turno !== fi.turno) return;
    const [alto, ancho] = new Uint32Array(buf, 0, 2);
    fi.mapa = { alto, ancho, d: new Float32Array(buf, 8, alto * ancho), atip: new Uint8Array(buf, 8 + alto * ancho * 4, alto * ancho) };
    fi.res = { ...res, clave };
    $("#fi-estado").textContent = "";
    pintarResultadoIdeal();
    pintarColoresIdeal();
  } catch (err) {
    if (turno === fi.turno) $("#fi-estado").textContent = t("error_x", { m: err.message });
  } finally { $("#fi-comparar").disabled = false; }
}

function limiteIdeal() { return numero("#fi-escala") ?? fi.res?.escala_mm ?? 1; }

function pintarLeyendaIdeal() {
  const hay = !!fi.res, lim = limiteIdeal();
  $(".fi-leyenda").classList.toggle("oculto", !hay);
  if (!hay) return;
  $("#fi-ley-min").textContent = `−${fmt(lim, 2)} mm`;
  $("#fi-ley-max").textContent = `+${fmt(lim, 2)} mm`;
}

// Colores de la nube 3D y del mapa 2D según la desviación de cada punto
function pintarColoresIdeal() {
  pintarLeyendaIdeal();
  if (!fi.res || !fi.mapa || fi.res.clave !== `${est.cat}/${est.pose}`) return;
  const lim = limiteIdeal(), { d, atip, alto, ancho } = fi.mapa;
  const v = fi.visor;
  if (v?.n && v.indices) {
    const val = new Float32Array(v.n);
    for (let i = 0; i < v.n; i++) {
      const k = v.indices[i];
      val[i] = atip[k] ? Infinity : d[k];
    }
    v.setValores(val, lim);
  }
  // Mapa 2D recortado a la pieza (con margen), sobre la textura atenuada
  let f0 = alto, f1 = -1, c0 = ancho, c1 = -1;
  for (let f = 0; f < alto; f++) {
    for (let col = 0; col < ancho; col++) {
      if (!Number.isNaN(d[f * ancho + col])) { if (f < f0) f0 = f; if (f > f1) f1 = f; if (col < c0) c0 = col; if (col > c1) c1 = col; }
    }
  }
  if (f1 < 0) return pintarHistogramaIdeal();
  const margen = Math.round(0.06 * Math.max(f1 - f0, c1 - c0)) + 4;
  f0 = Math.max(0, f0 - margen); c0 = Math.max(0, c0 - margen);
  f1 = Math.min(alto - 1, f1 + margen); c1 = Math.min(ancho - 1, c1 + margen);
  const w = c1 - c0 + 1, h = f1 - f0 + 1;
  fi.recorte = { f0, c0, w, h };
  const c = $("#fi-lienzo2d");
  c.width = w; c.height = h;
  c.style.aspectRatio = `${w} / ${h}`;
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#1c1b19"; ctx.fillRect(0, 0, w, h);
  const tex = $("#fi-textura");
  if (tex.complete && tex.naturalWidth) {
    ctx.globalAlpha = 0.55;
    const ex = tex.naturalWidth / ancho, ey = tex.naturalHeight / alto;
    ctx.drawImage(tex, c0 * ex, f0 * ey, w * ex, h * ey, 0, 0, w, h);
    ctx.globalAlpha = 1;
  }
  const img = ctx.getImageData(0, 0, w, h), px = img.data;
  for (let f = 0; f < h; f++) {
    for (let col = 0; col < w; col++) {
      const k = (f + f0) * ancho + col + c0, x = d[k];
      if (Number.isNaN(x)) continue;  // sin punto: se ve la textura
      const cc = divergente(atip[k] ? Infinity : x / lim), o = (f * w + col) * 4;
      px[o] = cc[0] * 255; px[o + 1] = cc[1] * 255; px[o + 2] = cc[2] * 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  pintarHistogramaIdeal();
}

function filaTabla(tabla, nombre, valor, titulo) {
  const tr = tabla.insertRow();
  const th = document.createElement("th"); th.textContent = nombre; tr.appendChild(th);
  const td = tr.insertCell(); td.textContent = valor;
  if (titulo) tr.title = titulo;
}

function pintarResultadoIdeal() {
  const r = fi.res, p = r.parametros, e = r.estadisticas;
  $("#fi-resultado").classList.remove("oculto");
  const tp = $("#fi-parametros"), te = $("#fi-estadisticas");
  tp.innerHTML = ""; te.innerHTML = "";
  const v3 = (v, dec = 3) => `(${v.map((x) => fmt(x, dec)).join(", ")})`;
  if (r.forma === "plano") {
    const inc = Math.acos(Math.min(1, Math.abs(p.normal[2]))) * 180 / Math.PI;
    filaTabla(tp, t("fi_normal"), v3(p.normal));
    filaTabla(tp, t("fi_inclinacion"), `${fmt(inc, 2)}°`, t("fi_inclinacion_t"));
  } else if (r.forma === "esfera" || r.forma === "cilindro") {
    filaTabla(tp, t("fi_diam_ajustado"), `${fmt(p.diametro_mm, 3)} mm`);
    if (p.diametro_nominal_mm) filaTabla(tp, t("fi_diam_nominal"), `${fmt(p.diametro_nominal_mm, 3)} mm · ${t("fi_fijo")}`);
    if (r.forma === "esfera") filaTabla(tp, t("fi_centro"), `${v3(p.centro, 2)} mm`);
    else {
      filaTabla(tp, t("fi_eje"), v3(p.eje));
      filaTabla(tp, t("fi_largo_visible"), `${fmt(p.largo_visible, 2)} mm`);
    }
  } else if (r.forma === "caja") {
    filaTabla(tp, t("fi_caras"), String(p.caras_visibles));
    if (p.angulos_deg.length) filaTabla(tp, t("fi_angulos"), p.angulos_deg.map((a) => `${fmt(a, 2)}°`).join(" · "), t("fi_angulos_t"));
    filaTabla(tp, t("fi_planitud_caras"), p.planitud_caras_mm.map((x) => fmt(x, 3)).join(" · ") + " mm");
    const ext = [...p.extension_mm].sort((a, b) => b - a);
    filaTabla(tp, t("fi_extension"), ext.map((x) => fmt(x, 2)).join(" × ") + " mm", t("fi_extension_t"));
    if (p.lados_nominales_mm) {
      const dif = p.lados_nominales_mm.map((n, i) => (ext[i] != null ? ext[i] - n : null));
      filaTabla(tp, t("fi_lados_nom"), p.lados_nominales_mm.map((x) => fmt(x, 2)).join(" × ") + " mm");
      filaTabla(tp, t("fi_dif_lados"), dif.map((x) => (x == null ? "—" : (x >= 0 ? "+" : "") + fmt(x, 2))).join(" · ") + " mm");
    }
  }
  if (!e?.n) return;
  filaTabla(te, t("fi_rms"), `${fmt(e.rms_mm, 3)} mm`, t("fi_rms_t"));
  filaTabla(te, t("fi_media"), `${e.media_mm >= 0 ? "+" : ""}${fmt(e.media_mm, 3)} mm`);
  filaTabla(te, "σ", `${fmt(e.sigma_mm, 3)} mm`);
  filaTabla(te, t("fi_p5_p95"), `${fmt(e.p05_mm, 3)} … ${fmt(e.p95_mm, 3)} mm`);
  filaTabla(te, t("fi_pv"), `${fmt(e.pv_mm, 3)} mm`, t("fi_pv_t"));
  filaTabla(te, t("fi_max"), `${fmt(e.max_abs_mm, 3)} mm`);
  if (e.dentro_tol != null) filaTabla(te, t("fi_dentro", { t: fmt(r.tolerancia_mm, 2) }), `${fmt(100 * e.dentro_tol, 1)} %`);
  filaTabla(te, t("fi_puntos"), t("fi_puntos_v", { u: e.n.toLocaleString(locale()), a: r.atipicos.toLocaleString(locale()) }));
  const todos = r.estadisticas_todos;
  $("#fi-nota").textContent = r.atipicos && todos?.n
    ? t("fi_nota_todos", { r: fmt(todos.rms_mm, 3), pv: fmt(todos.pv_mm, 3) }) : "";
}

function pintarHistogramaIdeal() {
  const svg = $("#fi-hist"), h = fi.res?.histograma;
  svg.innerHTML = "";
  if (!h) return;
  const n = h.conteos.length, max = Math.max(...h.conteos, 1), lim = limiteIdeal();
  const W = 300, H = 100, ancho = W / n;
  const ns = "http://www.w3.org/2000/svg";
  h.conteos.forEach((c, i) => {
    const centro = h.desde + (i + 0.5) * (h.hasta - h.desde) / n;
    const col = divergente(centro / lim).map((x) => Math.round(x * 255));
    const r = document.createElementNS(ns, "rect");
    const alto = H * c / max;
    r.setAttribute("x", i * ancho); r.setAttribute("y", H - alto); r.setAttribute("width", Math.max(ancho - 0.5, 0.5)); r.setAttribute("height", alto);
    r.setAttribute("fill", `rgb(${col})`); r.setAttribute("stroke", "rgba(0,0,0,.25)"); r.setAttribute("stroke-width", "0.3");
    svg.appendChild(r);
  });
  const cero = document.createElementNS(ns, "line");
  const x0 = W * (0 - h.desde) / (h.hasta - h.desde);
  cero.setAttribute("x1", x0); cero.setAttribute("x2", x0); cero.setAttribute("y1", 0); cero.setAttribute("y2", H);
  cero.setAttribute("stroke", "currentColor"); cero.setAttribute("stroke-dasharray", "2 2");
  svg.appendChild(cero);
  for (const [x, txt, ancla] of [[0, `${fmt(h.desde, 2)}`, "start"], [W, `+${fmt(h.hasta, 2)} mm`, "end"]]) {
    const tx = document.createElementNS(ns, "text");
    tx.setAttribute("x", x); tx.setAttribute("y", 109); tx.setAttribute("text-anchor", ancla); tx.setAttribute("font-size", "9");
    tx.setAttribute("fill", "currentColor"); tx.textContent = txt;
    svg.appendChild(tx);
  }
}

function mostrarVistaIdeal(vista) {
  fi.vista = vista;
  for (const b of $$("#fi-vista button")) b.classList.toggle("activo", b.dataset.vista === vista);
  $("#fi-3d").classList.toggle("oculto", vista !== "3d");
  $("#fi-mapa").classList.toggle("oculto", vista !== "mapa");
  $(".fi-ctl3d").classList.toggle("oculto", vista !== "3d");
  if (vista === "3d") fi.visor?.dibujar();
}

function iniciarIdeal() {
  for (const b of $$("#fi-formas button")) b.addEventListener("click", () => { fi.forma = b.dataset.forma; pintarCamposIdeal(); });
  $("#fi-comparar").addEventListener("click", compararIdeal);
  for (const id of ["#fi-diametro", "#fi-lados", "#fi-tol"]) {
    $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") compararIdeal(); });
  }
  $("#fi-escala").addEventListener("input", pintarColoresIdeal);
  for (const b of $$("#fi-vista button")) b.addEventListener("click", () => mostrarVistaIdeal(b.dataset.vista));
  $("#fi-tam").addEventListener("input", (e) => fi.visor?.setTamano(+e.target.value));
  $("#fi-vista-inicial").addEventListener("click", () => fi.visor?.reiniciar());
  enlazarVistas($("#fi-vistas"), () => fi.visor);
  // valor bajo el cursor en el mapa
  $("#fi-lienzo2d").addEventListener("mousemove", (e) => {
    if (!fi.mapa) return;
    const c = e.currentTarget, rc = c.getBoundingClientRect(), r = fi.recorte;
    if (!r) return;
    const col = r.c0 + Math.floor((e.clientX - rc.left) / rc.width * r.w), fil = r.f0 + Math.floor((e.clientY - rc.top) / rc.height * r.h);
    const k = fil * fi.mapa.ancho + col, x = fi.mapa.d[k];
    $("#fi-lectura").textContent = Number.isNaN(x) || x === undefined ? "" :
      (fi.mapa.atip[k] ? `${t("fi_atipico")} · ` : "") + `${x >= 0 ? "+" : ""}${fmt(x, 3)} mm`;
  });
  pintarCamposIdeal();
  pintarLeyendaIdeal();
}
