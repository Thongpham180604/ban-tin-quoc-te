/* Bản Tin Quốc Tế — ứng dụng web tĩnh, không thư viện ngoài, không theo dõi. */
(() => {
  "use strict";

  // ------------------------------------------------------------ tiện ích
  const $ = (s, r = document) => r.querySelector(s);
  const TZ = "Asia/Ho_Chi_Minh";
  const PAGE = 20;
  const DAY = 86400000;

  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v == null || v === false) continue;
        if (k === "class") el.className = v;
        else if (k === "text") el.textContent = v;
        else if (k === "style") for (const [p, val] of Object.entries(v)) el.style.setProperty(p, val);
        else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
        else el.setAttribute(k, v === true ? "" : v);
      }
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  const svgUse = (id, cls = "ic") => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("class", cls);
    s.setAttribute("aria-hidden", "true");
    const u = document.createElementNS("http://www.w3.org/2000/svg", "use");
    u.setAttribute("href", "#" + id);
    s.append(u);
    return s;
  };
  const unaccent = (s) => (s || "").replace(/đ/g, "d").replace(/Đ/g, "D").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const slug = (s) => unaccent(s).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : null);

  const fmtTime = new Intl.DateTimeFormat("vi-VN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false });
  const fmtDate = new Intl.DateTimeFormat("vi-VN", { timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric" });
  const fmtDay = new Intl.DateTimeFormat("vi-VN", { timeZone: TZ, weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const ymdVN = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
  const time = (iso) => fmtTime.format(new Date(iso));
  const dateTime = (iso) => `${fmtTime.format(new Date(iso))} ${fmtDate.format(new Date(iso))}`;
  function rel(iso) {
    const m = Math.round((Date.now() - new Date(iso)) / 60000);
    if (m < 1) return "vừa xong";
    if (m < 60) return `${m} phút trước`;
    const hr = Math.round(m / 60);
    if (hr < 24) return `${hr} giờ trước`;
    return dateTime(iso);
  }
  const readMins = (words) => Math.max(1, Math.round(words / 220));

  const store = {
    get(k, d) { try { const v = localStorage.getItem("btqt:" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("btqt:" + k, JSON.stringify(v)); return true; } catch (e) { return false; } },
  };
  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => (t.hidden = true), 2600);
  }

  // ------------------------------------------------------------ trạng thái
  const S = {
    cfg: null,
    cat: new Map(), // tên -> {ten, ma, mau}
    catBySlug: new Map(),
    country: new Map(), // mã -> {ma, ten, co}
    latest: [],
    capNhat: null,
    days: new Map(), // "YYYY/MM/DD" -> cards
    avail: { days: new Set(), months: new Set() }, // file dữ liệu đang có (data/manifest.json)
    articles: new Map(),
    settings: Object.assign({ theme: "auto", size: "m", font: "serif", showLink: null, dimRead: true, favC: [], favT: [] }, store.get("settings", {})),
    saved: store.get("saved", []), // [{id,p,tieuDe,nguon,quocGia,theLoai,thoiGianGoc}]
    read: new Set(store.get("read", [])),
  };
  const saveSettings = () => store.set("settings", S.settings);

  async function getJSON(url, fresh = false) {
    const r = await fetch(url, { cache: fresh ? "no-cache" : "default" });
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }

  const catOf = (name) => S.cat.get(name) || { ten: name || "Khác", ma: slug(name || "khac"), mau: "#6b7280" };
  const countryOf = (code) => S.country.get(code) || { ma: code, ten: code, co: "🏳️" };
  const kindLabel = (c) => c.loaiBai || "Tin";

  // ------------------------------------------------------------ dữ liệu theo ngày
  async function loadDay(p) {
    if (S.days.has(p)) return S.days.get(p);
    let cards = [];
    if (S.avail.days.has(p)) { try { cards = await getJSON(`data/${p}.json`); } catch (e) { cards = []; } }
    S.days.set(p, cards);
    return cards;
  }
  const utcPath = (d) => `${d.getUTCFullYear()}/${String(d.getUTCMonth() + 1).padStart(2, "0")}/${String(d.getUTCDate()).padStart(2, "0")}`;
  async function loadRange(fromMs, toMs) {
    const paths = [];
    for (let t = fromMs - DAY; t <= toMs + DAY; t += DAY) paths.push(utcPath(new Date(t)));
    const lists = await Promise.all([...new Set(paths)].map(loadDay));
    const map = new Map();
    for (const c of S.latest) map.set(c.id, c);
    for (const l of lists) for (const c of l) if (!map.has(c.id)) map.set(c.id, c);
    return [...map.values()].filter((c) => { const t = Date.parse(c.thoiGianGoc); return t >= fromMs && t <= toMs; });
  }

  // ------------------------------------------------------------ điều hướng (bộ lọc trên URL)
  function route() {
    const q = new URLSearchParams(location.search);
    const list = (k) => (q.get(k) || "").split(",").map((s) => s.trim()).filter(Boolean);
    return {
      bai: q.get("bai"), p: q.get("p"), trang: q.get("trang"), tim: q.get("tim"),
      tl: list("tl"), qg: list("qg").map((s) => s.toUpperCase()), loai: list("loai"),
      tg: q.get("tg") || "", ngay: q.get("ngay") || "",
    };
  }
  function urlFor(r) {
    const q = new URLSearchParams();
    if (r.tl && r.tl.length) q.set("tl", r.tl.join(","));
    if (r.qg && r.qg.length) q.set("qg", r.qg.map((s) => s.toLowerCase()).join(","));
    if (r.tg) q.set("tg", r.tg);
    if (r.ngay) q.set("ngay", r.ngay);
    if (r.loai && r.loai.length) q.set("loai", r.loai.join(","));
    if (r.tim) q.set("tim", r.tim);
    const s = q.toString();
    return s ? "?" + s : "./";
  }
  const hasFilter = (r) => r.tl.length || r.qg.length || r.loai.length || r.tg || r.ngay;
  function go(url, replace = false) {
    const scroll = window.scrollY;
    history[replace ? "replaceState" : "pushState"]({ scroll: replace ? scroll : 0 }, "", url);
    render(true);
  }
  function toggleIn(arr, v) { return arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]; }

  // ------------------------------------------------------------ thẻ bài
  function artBlock(c, cls) {
    const cat = catOf(c.theLoai);
    const art = h("div", { class: "art " + (cls || ""), style: { "--c": cat.mau }, "aria-hidden": "true" });
    art.append(svgUse("c-" + (document.getElementById("c-" + cat.ma) ? cat.ma : "khac"), ""));
    art.append(h("span", { class: "flagbig", text: countryOf(c.quocGia).co }));
    return art;
  }
  const articleHref = (c) => `?bai=${encodeURIComponent(c.id)}&p=${encodeURIComponent(c.p)}`;
  function kicker(c) {
    const cat = catOf(c.theLoai);
    return h("span", { class: "kicker cat-ink", style: { "--c": cat.mau } }, h("span", { class: "dot" }), cat.ten);
  }
  function badges(c, groupSize) {
    const out = [];
    if (c.loaiBai === "Bình luận") out.push(h("span", { class: "badge opinion", text: "Bình luận" }));
    else if (c.loaiBai === "Phân tích") out.push(h("span", { class: "badge opinion", text: "Phân tích" }));
    if (c.nhanNguon) out.push(h("span", { class: "badge state", text: c.nhanNguon }));
    if (c.canKiemTra) out.push(h("span", { class: "badge check", text: "Cần kiểm tra" }));
    if (c.cheDo === "goc") out.push(h("span", { class: "badge raw", text: "Chưa dịch" }));
    if (c.cheDo === "dich-may") out.push(h("span", { class: "badge raw", text: "Dịch máy" }));
    if (groupSize > 1) out.push(h("span", { class: "badge multi" }, svgUse("i-layers"), `${groupSize} nguồn`));
    return out;
  }
  function metaLine(c) {
    const co = countryOf(c.quocGia);
    return h("div", { class: "meta" },
      h("span", null, `${co.co} ${c.nguon}`), h("span", { class: "sep" }),
      h("time", { datetime: c.thoiGianGoc, title: dateTime(c.thoiGianGoc) }, rel(c.thoiGianGoc)));
  }
  function readCls(c) { return S.read.has(c.id) ? " is-read" : ""; }
  function card(c, groups) {
    const g = groups ? groups.get(c.suKienId) : null;
    return h("article", { class: "card" + readCls(c) },
      artBlock(c),
      h("div", { class: "card-body" },
        h("div", { class: "meta" }, kicker(c), ...badges(c, g ? g.size : 0)),
        h("h3", null, h("a", { class: "stretch", href: articleHref(c), "data-nav": "article" }, c.tieuDe)),
        c.sapo ? h("p", null, c.sapo) : null,
        metaLine(c)));
  }
  function rowItem(c, groups) {
    const g = groups ? groups.get(c.suKienId) : null;
    const today = ymdVN(new Date()) === ymdVN(new Date(c.thoiGianGoc));
    return h("article", { class: "row-item" + readCls(c) },
      h("time", { datetime: c.thoiGianGoc }, time(c.thoiGianGoc), h("small", null, today ? "hôm nay" : fmtDate.format(new Date(c.thoiGianGoc)).slice(0, 5))),
      h("div", null,
        h("div", { class: "meta" }, kicker(c), ...badges(c, g ? g.size : 0)),
        h("h3", null, h("a", { class: "stretch", href: articleHref(c), "data-nav": "article" }, c.tieuDe)),
        c.sapo ? h("p", null, c.sapo) : null,
        h("div", { class: "meta" }, h("span", null, `${countryOf(c.quocGia).co} ${c.nguon}`))));
  }

  // nhóm sự kiện
  function eventGroups(cards) {
    const m = new Map();
    for (const c of cards) {
      const k = c.suKienId || c.id;
      if (!m.has(k)) m.set(k, { id: k, items: [], countries: new Set(), sources: new Set(), size: 0 });
      const g = m.get(k);
      g.items.push(c); g.countries.add(c.quocGia); g.sources.add(c.nguon); g.size = g.items.length;
    }
    return m;
  }
  function coverage(g) {
    const flags = [...g.countries].map((q) => h("span", { title: countryOf(q).ten, text: countryOf(q).co }));
    const counts = {};
    for (const it of g.items) counts[it.quocGia] = (counts[it.quocGia] || 0) + 1;
    const palette = ["#e8412b", "#0b8f8f", "#ffb703", "#2f6fde", "#8a2be2", "#1e8449", "#d35400", "#af2475", "#5d6d7e"];
    const bar = h("div", { class: "cov-bar", role: "img", "aria-label": `Đưa tin bởi ${g.sources.size} nguồn từ ${g.countries.size} quốc gia` });
    Object.entries(counts).forEach(([q, n], i) => bar.append(h("i", { style: { width: (100 * n / g.size) + "%", background: palette[i % palette.length] }, title: `${countryOf(q).ten}: ${n}` })));
    return h("div", { class: "coverage" }, h("span", { class: "flags" }, flags),
      h("span", null, `${g.sources.size} nguồn từ ${g.countries.size} quốc gia`), bar);
  }

  // sắp theo sở thích
  function prefScore(c) {
    let s = 0;
    if (S.settings.favC.includes(c.quocGia)) s += 1;
    if (S.settings.favT.includes(catOf(c.theLoai).ma)) s += 1;
    return s;
  }

  // ------------------------------------------------------------ trang chủ
  function renderHome(main) {
    const cards = S.latest;
    if (!cards.length) {
      main.append(h("div", { class: "empty" }, h("strong", null, "Chưa có tin"), "Hệ thống sẽ cập nhật tin mới trong lượt chạy kế tiếp (mỗi giờ, phút 17)."));
      return;
    }
    const groups = eventGroups(cards);
    const day = Date.now() - DAY;
    const recent = cards.filter((c) => Date.parse(c.thoiGianGoc) >= day);
    const base = recent.length >= 6 ? recent : cards;

    // Tin nổi bật: sự kiện được nhiều quốc gia đưa tin nhất trong 24 giờ
    const g24 = eventGroups(base);
    const ranked = [...g24.values()].map((g) => {
      const lead = [...g.items].sort((a, b) => (a.cheDo === "ai" ? 0 : 1) - (b.cheDo === "ai" ? 0 : 1) || (b.sapo || "").length - (a.sapo || "").length)[0];
      const age = (Date.now() - Date.parse(lead.thoiGianGoc)) / 3600000;
      return { g, lead, score: g.countries.size * 3 + g.sources.size + prefScore(lead) * 1.5 - age / 12 };
    }).sort((a, b) => b.score - a.score);
    const top = ranked.slice(0, 5);
    const used = new Set(top.flatMap((t) => t.g.items.map((i) => i.id)));
    if (top.length) {
      const [first, ...rest] = top;
      const L = first.lead;
      const hero = h("article", { class: "hero" + readCls(L) }, artBlock(L),
        h("div", { class: "hero-body" },
          h("div", { class: "meta" }, kicker(L), ...badges(L, 0)),
          h("h3", null, h("a", { class: "stretch", href: articleHref(L), "data-nav": "article" }, L.tieuDe)),
          L.sapo ? h("p", { class: "sapo" }, L.sapo) : null,
          first.g.size > 1 ? coverage(first.g) : metaLine(L)));
      const side = h("div", { class: "side-stack" }, rest.map(({ g, lead }) => h("article", { class: "mini" + readCls(lead) }, artBlock(lead),
        h("div", null, kicker(lead),
          h("h4", null, h("a", { class: "stretch", href: articleHref(lead), "data-nav": "article" }, lead.tieuDe)),
          h("div", { class: "meta" }, g.size > 1 ? h("span", { class: "badge multi" }, svgUse("i-layers"), `${g.size} nguồn · ${g.countries.size} nước`) : h("span", null, `${countryOf(lead.quocGia).co} ${lead.nguon}`))))));
      main.append(h("section", { class: "section", "aria-labelledby": "h-top" },
        h("div", { class: "sec-head" }, h("h2", { id: "h-top" }, "Tin nổi bật"), h("span", { class: "sub" }, "sự kiện được nhiều nước đưa tin nhất 24 giờ qua")),
        h("div", { class: "hero-grid" }, hero, side)));
    }

    // Bản tin nhanh
    const brief = h("details", { class: "brief section", open: store.get("briefOpen", false) });
    brief.addEventListener("toggle", () => store.set("briefOpen", brief.open));
    const bgrid = h("div", { class: "brief-grid" });
    const fillBrief = () => { if (bgrid.childElementCount) return; for (const t of S.cfg.theLoai) {
      const items = base.filter((c) => c.theLoai === t.ten).slice(0, 5);
      if (!items.length) continue;
      bgrid.append(h("div", { class: "brief-block", style: { "--c": t.mau } },
        h("h3", { class: "cat-ink", style: { "--c": t.mau } }, h("a", { href: urlFor({ tl: [t.ma] }), "data-nav": "list" }, t.ten)),
        h("ul", null, items.map((c) => h("li", null, h("a", { href: articleHref(c), "data-nav": "article" }, c.tieuDe))))));
    } };
    if (brief.open) fillBrief();
    brief.addEventListener("toggle", () => { if (brief.open) fillBrief(); });
    brief.append(h("summary", null, svgUse("i-bolt"), h("h2", null, "Bản tin nhanh"), h("span", { class: "muted" }, "đọc trong 2 phút"), h("span", { class: "toggle" }, "Mở / thu gọn")), bgrid);
    main.append(brief);

    // Mới nhất (dòng thời gian, tự tải thêm khi cuộn)
    const newest = cards.filter((c) => !used.has(c.id));
    const tl = h("div", { class: "timeline" });
    const sec = h("section", { class: "section", "aria-labelledby": "h-new" },
      h("div", { class: "sec-head" }, h("h2", { id: "h-new" }, "Mới nhất"), h("span", { class: "sub" }, `${cards.length} tin trong 48 giờ`),
        h("a", { class: "more", href: urlFor({ tg: "homnay" }), "data-nav": "list" }, "Xem theo bộ lọc →")), tl);
    main.append(sec);
    infinite(tl, newest, groups, rowItem, 12, 30);

    // Theo thể loại
    const catOrder = [...S.cfg.theLoai].sort((a, b) => (S.settings.favT.includes(b.ma) ? 1 : 0) - (S.settings.favT.includes(a.ma) ? 1 : 0));
    for (const t of catOrder) {
      const items = cards.filter((c) => c.theLoai === t.ten).slice(0, 6);
      if (items.length < 2) continue;
      main.append(lazy(330, () => h("section", { class: "section", "aria-label": t.ten },
        h("div", { class: "sec-head", style: { "border-color": t.mau } },
          h("h2", null, t.ten), h("a", { class: "more", href: urlFor({ tl: [t.ma] }), "data-nav": "list" }, "Tất cả →")),
        h("div", { class: "hscroll" }, items.map((c) => card(c, groups))))));
    }

    // Hôm nay ở…
    main.append(lazy(900, () => {
    const cgrid = h("div", { class: "country-grid" });
    const countries = [...S.cfg.quocGia].sort((a, b) => (S.settings.favC.includes(b.ma) ? 1 : 0) - (S.settings.favC.includes(a.ma) ? 1 : 0));
    for (const q of countries) {
      const items = base.filter((c) => c.quocGia === q.ma);
      cgrid.append(h("section", { class: "country" },
        h("header", null, h("span", { class: "flag", text: q.co }), h("strong", null, q.ten), h("span", { class: "count", title: "số tin 24 giờ" }, items.length)),
        items.length ? h("ol", null, items.slice(0, 3).map((c) => h("li", null, h("a", { href: articleHref(c), "data-nav": "article" }, c.tieuDe))))
          : h("p", { class: "muted" }, "Chưa có tin mới."),
        h("a", { class: "go", href: urlFor({ qg: [q.ma], tg: "homnay" }), "data-nav": "list" }, `Tin ${q.ten} hôm nay →`)));
    }
    return h("section", { class: "section", "aria-labelledby": "h-cty" },
      h("div", { class: "sec-head" }, h("h2", { id: "h-cty" }, "Hôm nay ở…"), h("span", { class: "sub" }, "9 quốc gia")), cgrid);
    }));
  }

  // dựng chậm các khối phía dưới để trang nhẹ (ít phần tử DOM lúc đầu)
  let lazyObs = [];
  function lazy(minH, build) {
    const ph = h("div", { class: "lazy", style: { "min-height": minH + "px" } });
    const ob = new IntersectionObserver((es) => {
      if (es.some((e) => e.isIntersecting)) { ob.disconnect(); ph.replaceWith(build()); }
    }, { rootMargin: "700px 0px" });
    ob.observe(ph);
    lazyObs.push(ob);
    return ph;
  }

  // cuộn vô hạn
  let io = null;
  function infinite(container, items, groups, builder, first = PAGE, max = Infinity, onEnd) {
    let shown = 0;
    const sentinel = h("div", { class: "sentinel" });
    const more = () => {
      const limit = Math.min(items.length, max);
      const next = items.slice(shown, Math.min(shown + (shown ? PAGE : first), limit));
      container.append(...next.map((c) => builder(c, groups)));
      shown += next.length;
      if (shown >= limit) {
        if (io) io.unobserve(sentinel);
        sentinel.remove();
        if (onEnd) onEnd(container);
      }
    };
    more();
    if (shown < Math.min(items.length, max)) {
      container.after(sentinel);
      if (io) io.disconnect();
      io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) more(); }, { rootMargin: "800px 0px" });
      io.observe(sentinel);
    } else if (onEnd) onEnd(container);
  }

  // ------------------------------------------------------------ danh sách theo bộ lọc
  async function renderList(main, r) {
    const now = Date.now();
    let cards, label = "48 giờ qua", older = false;
    if (r.ngay) {
      const start = Date.parse(r.ngay + "T00:00:00+07:00");
      cards = await loadRange(start, start + DAY - 1);
      label = "ngày " + fmtDate.format(new Date(start + 3600000));
    } else if (r.tg === "1gio") { cards = S.latest.filter((c) => Date.parse(c.thoiGianGoc) >= now - 3600000); label = "1 giờ qua"; }
    else if (r.tg === "homnay") { const today = ymdVN(new Date()); cards = S.latest.filter((c) => ymdVN(new Date(c.thoiGianGoc)) === today); label = "hôm nay"; }
    else if (r.tg === "7ngay") { cards = await loadRange(now - 7 * DAY, now); label = "7 ngày qua"; }
    else { cards = S.latest; older = true; }

    const match = (c) => (!r.tl.length || r.tl.includes(catOf(c.theLoai).ma)) &&
      (!r.qg.length || r.qg.includes(c.quocGia)) && (!r.loai.length || r.loai.includes(slug(kindLabel(c))));
    let list = cards.filter(match).sort((a, b) => b.thoiGianGoc.localeCompare(a.thoiGianGoc));

    const parts = [];
    r.tl.forEach((m) => parts.push({ text: (S.catBySlug.get(m) || { ten: m }).ten, rm: { ...r, tl: r.tl.filter((x) => x !== m) } }));
    r.qg.forEach((q) => parts.push({ text: `${countryOf(q).co} ${countryOf(q).ten}`, rm: { ...r, qg: r.qg.filter((x) => x !== q) } }));
    if (r.tg || r.ngay) parts.push({ text: label[0].toUpperCase() + label.slice(1), rm: { ...r, tg: "", ngay: "" } });
    r.loai.forEach((l) => parts.push({ text: { tin: "Tin", "phan-tich": "Phân tích", "binh-luan": "Bình luận" }[l] || l, rm: { ...r, loai: r.loai.filter((x) => x !== l) } }));
    const title = parts.length ? parts.map((p) => p.text).join(" + ") : "Tất cả tin";
    document.title = `${title} · ${S.cfg.tenWeb}`;
    const count = h("span", { class: "result-count" }, `${list.length} tin · ${label}`);
    main.append(h("div", { class: "filterbar" }, h("h1", null, title),
      parts.map((p) => h("span", { class: "fchip" }, p.text, h("button", { "aria-label": "Bỏ lọc " + p.text, onclick: () => go(urlFor(p.rm)) }, svgUse("i-x")))),
      parts.length > 1 ? h("button", { class: "clear-all", onclick: () => go("./") }, "Xóa tất cả") : null, count));

    const groups = eventGroups(S.latest);
    const grid = h("div", { class: "timeline" });
    main.append(grid);
    if (!list.length && !older) {
      grid.append(h("div", { class: "empty" }, h("strong", null, "Không có tin phù hợp"), "Thử bỏ bớt bộ lọc hoặc chọn khoảng thời gian dài hơn."));
      return;
    }
    // không chọn thời gian: cuộn hết 48 giờ thì nạp dần các ngày cũ hơn (tối đa 30 ngày)
    let back = 2;
    const loadOlder = async (container) => {
      if (!older || back > 30) return;
      const btn = h("button", { class: "btn load-more" }, "Tải tin cũ hơn");
      container.after(btn);
      btn.addEventListener("click", async () => {
        btn.disabled = true; btn.textContent = "Đang tải…";
        const t = now - back * DAY;
        const extra = (await loadRange(t - DAY, t)).filter(match).filter((c) => !list.some((x) => x.id === c.id))
          .sort((a, b) => b.thoiGianGoc.localeCompare(a.thoiGianGoc));
        back += 2;
        btn.remove();
        list = list.concat(extra);
        count.textContent = `${list.length} tin`;
        if (extra.length) infinite(container, extra, groups, rowItem, PAGE, Infinity, loadOlder);
        else if (back <= 30) loadOlder(container);
      });
    };
    if (!list.length) grid.append(h("div", { class: "empty" }, h("strong", null, "Không có tin trong 48 giờ"), "Bấm nút dưới để xem tin cũ hơn."));
    infinite(grid, list, groups, rowItem, PAGE, Infinity, loadOlder);
  }

  // ------------------------------------------------------------ trang bài
  let speaking = false;
  async function renderArticle(main, r) {
    const id = r.bai;
    const p = (r.p || "").replace(/[^0-9/]/g, "");
    let a = S.articles.get(id);
    let expired = false;
    const tooOld = p && p.replace(/\//g, "-") < ymdVN(new Date(Date.now() - (S.cfg.giuChiTietNgay || 90) * DAY));
    if (!a && tooOld) {
      a = (await loadDay(p)).find((c) => c.id === id);
      expired = !!a;
    }
    if (!a && !tooOld) {
      try { a = await getJSON(`data/bai/${p}/${encodeURIComponent(id)}.json`); S.articles.set(id, a); }
      catch (e) {
        const cards = p ? await loadDay(p) : [];
        a = S.latest.find((c) => c.id === id) || cards.find((c) => c.id === id);
        expired = !!a;
      }
    }
    if (!a) {
      main.append(h("div", { class: "empty" }, h("strong", null, "Không tìm thấy bài"), "Bài có thể đã bị xóa hoặc đường dẫn không đúng. ", h("a", { href: "./", "data-nav": "home" }, "Về trang chủ")));
      return;
    }
    markRead(a.id);
    const cat = catOf(a.theLoai);
    const co = countryOf(a.quocGia);
    document.title = `${a.tieuDe} · ${S.cfg.tenWeb}`;
    const words = (a.noiDung || []).join(" ").split(/\s+/).length;
    const isSaved = S.saved.some((s) => s.id === a.id);
    const art = h("article", { class: "article", style: { "--c": cat.mau } });
    art.append(
      h("nav", { class: "crumbs", "aria-label": "Điều hướng" },
        h("button", { onclick: () => (history.state ? history.back() : go("./")) }, svgUse("i-back"), "Quay lại"),
        h("span", null, "/"), h("a", { href: urlFor({ tl: [cat.ma] }), "data-nav": "list" }, cat.ten),
        h("span", null, "/"), h("a", { href: urlFor({ qg: [a.quocGia] }), "data-nav": "list" }, `${co.co} ${co.ten}`)),
      artBlock(a, "banner"),
      h("div", { class: "meta" }, kicker(a), h("span", { class: "sep" }), h("span", null, `${co.co} ${co.ten}`), h("span", { class: "sep" }), h("span", null, kindLabel(a))),
      h("h1", null, a.tieuDe),
      a.sapo ? h("p", { class: "lede" }, a.sapo) : null,
      h("div", { class: "badges" }, badges(a, 0)),
      h("div", { class: "byline" },
        h("span", null, "Nguồn: ", h("strong", null, a.nguon)),
        h("span", null, svgUse("i-clock"), " Đăng gốc ", h("time", { datetime: a.thoiGianGoc }, `${dateTime(a.thoiGianGoc)} (giờ Việt Nam)`)),
        words > 30 ? h("span", null, `${readMins(words)} phút đọc`) : null));

    const btnSave = h("button", { class: "btn" + (isSaved ? " on" : ""), "aria-pressed": String(isSaved), onclick: () => {
      const on = toggleSave(a);
      btnSave.classList.toggle("on", on); btnSave.setAttribute("aria-pressed", String(on));
      btnSave.lastChild.textContent = on ? "Đã lưu" : "Lưu bài";
    } }, svgUse("i-bookmark"), h("span", null, isSaved ? "Đã lưu" : "Lưu bài"));
    const shareUrl = location.href;
    const text = [a.tieuDe, "", a.sapo, "", ...(a.noiDung || []), "", `Nguồn: ${a.nguon}, ${dateTime(a.thoiGianGoc)}`].join("\n");
    const actions = h("div", { class: "actions" }, btnSave,
      h("button", { class: "btn", onclick: async () => {
        if (navigator.share) { try { await navigator.share({ title: a.tieuDe, url: shareUrl }); } catch (e) { /* người dùng hủy */ } }
        else { await copy(shareUrl); toast("Đã sao chép đường dẫn"); }
      } }, svgUse("i-share"), "Chia sẻ"),
      h("button", { class: "btn", onclick: async () => { await copy(text); toast("Đã sao chép nội dung"); } }, svgUse("i-copy"), "Sao chép"));
    if ("speechSynthesis" in window && (a.noiDung || []).length) {
      const b = h("button", { class: "btn", onclick: () => {
        if (speaking) { speechSynthesis.cancel(); speaking = false; b.replaceChildren(svgUse("i-speak"), "Nghe bài"); return; }
        const u = new SpeechSynthesisUtterance([a.tieuDe, a.sapo, ...(a.noiDung || [])].join(". "));
        u.lang = "vi-VN";
        const v = speechSynthesis.getVoices().find((x) => /^vi/i.test(x.lang));
        if (v) u.voice = v;
        u.rate = 1.02;
        u.onend = () => { speaking = false; b.replaceChildren(svgUse("i-speak"), "Nghe bài"); };
        speechSynthesis.speak(u); speaking = true;
        b.replaceChildren(svgUse("i-stop"), "Dừng đọc");
      } }, svgUse("i-speak"), "Nghe bài");
      actions.append(b);
    }
    if (S.cfg.repoBaoLoi) {
      const body = `**Bài:** ${a.tieuDe}\n**Mã bài:** ${a.id}\n**Nguồn:** ${a.nguon} (${a.quocGia})\n**Link gốc:** ${a.link || ""}\n**Trang:** ${shareUrl}\n\n**Lỗi phát hiện (mô tả ngắn):**\n\n`;
      const href = `https://github.com/${S.cfg.repoBaoLoi}/issues/new?labels=bao-loi-dich&title=${encodeURIComponent("[Lỗi dịch] " + a.tieuDe.slice(0, 80))}&body=${encodeURIComponent(body)}`;
      actions.append(h("a", { class: "btn ghost", href, target: "_blank", rel: "noopener noreferrer" }, svgUse("i-flag"), "Báo lỗi dịch"));
    }
    art.append(actions);

    if (expired) art.append(h("p", { class: "note" }, "Bài đã quá thời hạn lưu trữ chi tiết; chỉ còn tiêu đề và tóm tắt."));
    if (a.canKiemTra) art.append(h("p", { class: "note warn" }, "Cần kiểm tra: hệ thống tự động phát hiện một số con số hoặc tên riêng không khớp với bài gốc. Hãy đối chiếu với nguồn trước khi trích dẫn."));
    if (a.cheDo === "goc") art.append(h("p", { class: "note" }, "Bài chưa được dịch (AI đang tắt hoặc chưa cấu hình). Hiển thị tiêu đề và phần mô tả do nguồn cung cấp."));
    if (a.cheDo === "dich-may") art.append(h("p", { class: "note" }, "Dịch máy: tiêu đề và phần mô tả được dịch tự động, chưa qua AI tóm lược."));
    if (a.nhanNguon) art.append(h("p", { class: "note" }, `${a.nguon} là cơ quan truyền thông nhà nước. Nội dung phản ánh quan điểm của nguồn; xem mục "Cùng sự kiện" để so sánh góc nhìn.`));

    if ((a.diemChinh || []).length > 1) art.append(h("aside", { class: "keypoints cat-ink", style: { "--c": cat.mau } }, h("h2", null, "Điểm chính"), h("ul", null, a.diemChinh.map((d) => h("li", null, d)))));
    if ((a.noiDung || []).length) art.append(h("div", { class: "body" }, a.noiDung.map((p) => h("p", null, p))));
    if (a.chiMoTa && a.cheDo === "ai") art.append(h("p", { class: "note" }, "Tóm lược từ phần mô tả của nguồn."));
    if ((a.soLieu || []).length) art.append(h("table", { class: "datatable" }, h("caption", null, "Số liệu"),
      h("tbody", null, a.soLieu.map((s) => h("tr", null, h("th", { scope: "row" }, s.giaTri), h("td", null, s.yNghia))))));
    const ents = [...(a.nhanVat || []), ...(a.diaDanh || [])];
    if (ents.length) art.append(h("div", { class: "entities", "aria-label": "Nhân vật và địa danh" }, ents.slice(0, 12).map((e) => h("a", { href: `?tim=${encodeURIComponent(e)}`, "data-nav": "search" }, e))));
    if ((a.the || []).length) art.append(h("div", { class: "entities", "aria-label": "Thẻ" }, a.the.map((t) => h("a", { href: `?tim=${encodeURIComponent(t)}`, "data-nav": "search" }, "#" + t))));

    const showLink = S.settings.showLink == null ? S.cfg.hienLinkMacDinh : S.settings.showLink;
    const link = safeUrl(a.link);
    art.append(h("section", { class: "source-box" }, h("h2", null, "Nguồn"),
      h("p", null, h("strong", null, a.nguon), ` · ${co.ten} · đăng lúc ${dateTime(a.thoiGianGoc)} (giờ Việt Nam)`, a.thoiGianCapNhat ? ` · cập nhật lên web ${dateTime(a.thoiGianCapNhat)}` : ""),
      showLink && link ? h("p", null, h("a", { class: "src-link", href: link, target: "_blank", rel: "noopener noreferrer nofollow" }, link)) : null,
      h("p", { class: "muted" }, "Bản tóm lược do AI dịch và viết lại từ nguồn trên; có thể có sai sót.")));

    // cùng sự kiện
    const pool = new Map();
    for (const c of S.latest) pool.set(c.id, c);
    for (const c of (S.days.get(a.p) || [])) pool.set(c.id, c);
    const same = [...pool.values()].filter((c) => c.suKienId && c.suKienId === a.suKienId && c.id !== a.id);
    if (same.length) {
      const countries = new Set(same.map((c) => c.quocGia).concat(a.quocGia));
      art.append(h("section", { class: "related" },
        h("div", { class: "sec-head" }, h("h2", null, "Cùng sự kiện"), h("span", { class: "sub" }, `${same.length + 1} nguồn từ ${countries.size} quốc gia — so sánh góc nhìn`)),
        h("div", { class: "compare" }, same.slice(0, 12).map((c) => h("article", { class: "persp" + readCls(c) },
          h("span", { class: "flag", text: countryOf(c.quocGia).co }),
          h("div", null, h("div", { class: "meta" }, h("strong", null, c.nguon), ...badges(c, 0), h("span", { class: "sep" }), h("span", null, rel(c.thoiGianGoc))),
            h("h3", null, h("a", { class: "stretch", href: articleHref(c), "data-nav": "article" }, c.tieuDe)),
            c.sapo ? h("p", null, c.sapo) : null))))));
    }
    const more = S.latest.filter((c) => c.theLoai === a.theLoai && c.id !== a.id && !same.includes(c)).slice(0, 4);
    if (more.length) art.append(h("section", { class: "related" }, h("div", { class: "sec-head" }, h("h2", null, "Cùng thể loại"),
      h("a", { class: "more", href: urlFor({ tl: [cat.ma] }), "data-nav": "list" }, "Tất cả →")), h("div", { class: "grid" }, more.map((c) => card(c)))));
    main.append(art);
    $("#progress").hidden = false;
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); }
    catch (e) { const t = h("textarea", { style: { position: "fixed", opacity: "0" } }); t.value = text; document.body.append(t); t.select(); document.execCommand("copy"); t.remove(); }
  }
  function markRead(id) {
    if (S.read.has(id)) return;
    S.read.add(id);
    store.set("read", [...S.read].slice(-1500));
  }
  function toggleSave(a) {
    const i = S.saved.findIndex((s) => s.id === a.id);
    if (i >= 0) S.saved.splice(i, 1);
    else S.saved.unshift({ id: a.id, p: a.p, tieuDe: a.tieuDe, sapo: a.sapo, nguon: a.nguon, quocGia: a.quocGia, theLoai: a.theLoai, thoiGianGoc: a.thoiGianGoc, loaiBai: a.loaiBai, nhanNguon: a.nhanNguon });
    store.set("saved", S.saved);
    updateSavedCount();
    // lưu sẵn bài để đọc offline
    if (i < 0 && "caches" in window) caches.open("btqt-data").then((c) => c.add(`data/bai/${a.p}/${a.id}.json`)).catch(() => {});
    toast(i >= 0 ? "Đã bỏ lưu" : "Đã lưu bài để đọc sau");
    return i < 0;
  }
  const updateSavedCount = () => { $("#saved-count").textContent = S.saved.length || ""; };

  // ------------------------------------------------------------ tìm kiếm
  const searchIdx = new Map();
  async function loadSearch(months) {
    const now = new Date();
    const keys = [];
    for (let i = 0; i < months; i++) {
      const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - i, 1));
      keys.push(`${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`);
    }
    await Promise.all(keys.map(async (k) => {
      if (!searchIdx.has(k) && !S.avail.months.has(k)) searchIdx.set(k, []);
      if (!searchIdx.has(k)) { try { searchIdx.set(k, await getJSON(`data/search-${k}.json`)); } catch (e) { searchIdx.set(k, []); } }
    }));
    return keys.flatMap((k) => searchIdx.get(k));
  }
  async function renderSearch(main, r, months = 2) {
    const q = r.tim.trim();
    document.title = `Tìm: ${q} · ${S.cfg.tenWeb}`;
    $("#search-input").value = q;
    const terms = unaccent(q).split(/\s+/).filter(Boolean);
    const all = await loadSearch(months);
    const since = months <= 2 ? Date.now() - 30 * DAY : 0;
    const seen = new Set();
    const hits = all.filter((e) => {
      if (seen.has(e.id) || Date.parse(e.d) < since) return false;
      const ok = terms.every((t) => e.k.includes(t));
      if (ok) seen.add(e.id);
      return ok;
    }).map((e) => {
      const tt = unaccent(e.t);
      const score = terms.reduce((s, t) => s + (tt.includes(t) ? 3 : 1), 0) + (Date.parse(e.d) / 1e12);
      return { e, score };
    }).sort((a, b) => b.score - a.score);
    main.append(h("div", { class: "filterbar" }, h("h1", null, `Kết quả cho “${q}”`),
      h("span", { class: "result-count" }, `${hits.length} tin · ${months <= 2 ? "30 ngày qua" : months + " tháng qua"}`)));
    const list = h("div", { class: "timeline" });
    main.append(list);
    const latestMap = new Map(S.latest.map((c) => [c.id, c]));
    const cards = hits.map(({ e }) => latestMap.get(e.id) || { id: e.id, p: e.p, tieuDe: e.t, thoiGianGoc: e.d, quocGia: e.qg, theLoai: e.tl, nguon: e.n, sapo: "" });
    if (!cards.length) list.append(h("div", { class: "empty" }, h("strong", null, "Không tìm thấy"), "Thử từ khóa khác, gõ không dấu cũng được."));
    infinite(list, cards, null, rowItem);
    if (months <= 2) main.append(h("button", { class: "btn load-more", onclick: () => { main.replaceChildren(); renderSearch(main, r, 12); } }, "Tìm xa hơn (12 tháng)"));
  }

  // ------------------------------------------------------------ trang tĩnh
  async function renderPage(main, name) {
    const page = h("div", { class: "page" });
    main.append(page);
    const P = (t) => h("p", null, t);
    const titles = { "gioi-thieu": "Giới thiệu", nguon: "Danh sách nguồn", "phuong-phap": "Phương pháp", "quyen-rieng-tu": "Chính sách quyền riêng tư", "trang-thai": "Trạng thái hệ thống", "da-luu": "Bài đã lưu" };
    document.title = `${titles[name] || "Trang"} · ${S.cfg.tenWeb}`;
    page.append(h("h1", null, titles[name] || "Không tìm thấy trang"));
    if (name === "gioi-thieu") {
      page.append(P(`${S.cfg.tenWeb} tổng hợp tin từ các báo uy tín của 9 quốc gia: Việt Nam, Mỹ, Anh, Pháp, Nga, Trung Quốc, Nhật Bản, Hàn Quốc và Úc. Mỗi bài là bản tóm lược bằng tiếng Việt, đủ các ý chính và số liệu, ghi rõ báo nguồn và thời gian đăng gốc.`),
        P("Web tự cập nhật mỗi giờ. Các bài cùng một sự kiện từ nhiều nước được gom lại để bạn so sánh góc nhìn. Tin từ cơ quan truyền thông nhà nước được gắn nhãn riêng."),
        P("Không có tài khoản, không quảng cáo, không theo dõi. Mọi tùy chỉnh chỉ lưu trên trình duyệt của bạn."));
    } else if (name === "phuong-phap") {
      page.append(h("h2", null, "Thu thập"), P("Mỗi giờ (phút 17), hệ thống đọc các feed RSS/Atom công khai của từng báo, tôn trọng robots.txt, không vượt tường phí, không giả dạng trình duyệt. Chỉ lấy tin trong 48 giờ; bài đã xử lý được nhận diện theo đường dẫn chuẩn hóa và mã băm tiêu đề để không dịch lại."),
        h("h2", null, "Dịch và tóm lược"), P("Mô hình AI (Gemini của Google hoặc Claude của Anthropic, tùy cấu hình) đọc phần nội dung mà feed cung cấp (thường là đoạn mô tả, trừ khi điều khoản của báo cho phép dùng toàn văn) và viết bản tóm lược tiếng Việt. AI chỉ được diễn đạt lại nội dung có trong bài, không thêm nhận định. Trích dẫn ngắn được đặt trong ngoặc kép và ghi rõ người nói. Thuật ngữ được dịch thống nhất theo bảng thuật ngữ."),
        h("h2", null, "Kiểm tra tự động"), P("Mọi con số trong bản tiếng Việt được đối chiếu với bài gốc (có tính các cách viết số khác nhau và đơn vị nghìn/triệu/tỷ). Tên người, tổ chức, địa danh cũng được đối chiếu. Nếu không khớp, AI được yêu cầu sửa một lần; vẫn không khớp thì bài được gắn nhãn “Cần kiểm tra”. Hệ thống còn kiểm tra định dạng, độ dài và việc sót tiếng nước ngoài chưa dịch."),
        h("h2", null, "Phân loại và gộp sự kiện"), P("AI phân loại bài theo nội dung; nếu độ tin cậy thấp thì dùng chuyên mục gốc của feed. Bài ý kiến được gắn nhãn “Bình luận”. Các bài có cùng từ khóa sự kiện và nhân vật được gom thành một nhóm “N nguồn từ M quốc gia”."),
        h("h2", null, "Giới hạn"), P("Bản tóm lược có thể có sai sót. Khi cần trích dẫn chính xác, hãy đối chiếu với bài gốc ở mục “Nguồn” cuối mỗi bài."));
    } else if (name === "quyen-rieng-tu") {
      page.append(P("Web không có tài khoản người dùng, không đặt cookie, không dùng quảng cáo, không có script theo dõi hay đo lường của bên thứ ba. Phông chữ được nhúng sẵn, không tải từ máy chủ khác."),
        P("Các tùy chỉnh (chủ đề màu, cỡ chữ, yêu thích, bài đã lưu, bài đã đọc) chỉ lưu trong bộ nhớ trình duyệt (localStorage) trên máy của bạn. Bạn có thể xuất, nhập hoặc xóa trong Cài đặt."),
        P("Trang được phục vụ bởi GitHub Pages; GitHub có thể ghi nhật ký truy cập kỹ thuật theo chính sách của họ."));
    } else if (name === "nguon") {
      let src = [];
      try { src = await getJSON("sources.json"); } catch (e) { /* bỏ qua */ }
      const errs = new Set(((await getJSON("data/stats.json").catch(() => ({}))).luotChayGanNhat || {}).nguonLoi?.map((e) => e.url) || []);
      const label = { tu_nhan: "Tư nhân", cong_cong: "Công cộng", nha_nuoc: "Truyền thông nhà nước" };
      page.append(P("Tin được lấy qua RSS/Atom công khai. Nguồn tắt là nguồn dự phòng hoặc chưa dùng được."));
      for (const q of S.cfg.quocGia) {
        const rows = src.filter((s) => s.quoc_gia === q.ma);
        if (!rows.length) continue;
        page.append(h("h2", null, `${q.co} ${q.ten}`), h("div", { class: "table-wrap" }, h("table", null,
          h("thead", null, h("tr", null, ["Báo", "Loại", "Ngôn ngữ", "Dùng", "Tình trạng"].map((t) => h("th", null, t)))),
          h("tbody", null, rows.map((s) => h("tr", null, h("td", null, s.ten), h("td", null, label[s.loai_nguon] || s.loai_nguon),
            h("td", null, s.ngon_ngu), h("td", null, s.toan_van ? "Toàn văn" : "Phần mô tả"),
            h("td", { class: s.bat === false ? "muted" : errs.has(s.url) ? "err" : "ok" }, s.bat === false ? "Tắt" : errs.has(s.url) ? "Lỗi lượt gần nhất" : "Hoạt động")))))));
      }
    } else if (name === "trang-thai") {
      let st;
      try { st = await getJSON("data/stats.json", true); } catch (e) { page.append(P("Chưa có thống kê.")); return; }
      const run = st.luotChayGanNhat || {};
      const today = Object.entries(st.theoNgay || {}).sort().pop() || ["", {}];
      page.append(h("div", { class: "kpis" },
        kpi(dateTime(st.capNhat), "lần cập nhật gần nhất"), kpi(run.giay + " giây", "thời gian lượt chạy"),
        kpi(today[1].soBai ?? 0, "bài đăng hôm nay (UTC)"), kpi("$" + (today[1].chiPhiUSD ?? 0).toFixed(3), `chi phí AI hôm nay (trần $${st.tranChiPhiNgayUSD})`),
        kpi(run.cheDo === "ai" ? "Bật" : "Tắt", "dịch bằng AI"), kpi((run.nguonLoi || []).length, "nguồn lỗi lượt gần nhất")));
      if (st.vuotTranChiPhi) page.append(h("p", { class: "note warn" }, "Đã chạm trần chi phí ngày: tạm dừng dịch tới hết ngày (giờ UTC)."));
      if (run.canhBao) page.append(h("p", { class: "note warn" }, run.canhBao));
      page.append(h("h2", null, "Theo ngày"), h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, ["Ngày (UTC)", "Bài", "Lỗi", "Lượt có bài mới", "Gọi AI", "Chi phí (USD)"].map((t) => h("th", null, t)))),
        h("tbody", null, Object.entries(st.theoNgay || {}).sort().reverse().map(([d, v]) => h("tr", null, h("td", null, d), h("td", null, v.soBai), h("td", null, v.baiLoi), h("td", null, v.soLuot), h("td", null, v.soGoiAI), h("td", null, v.chiPhiUSD.toFixed(4))))))));
      page.append(h("h2", null, "Các lượt chạy gần đây"), h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, ["Thời gian", "Giây", "Thu được", "Mới", "Đăng", "Lỗi", "Chi phí"].map((t) => h("th", null, t)))),
        h("tbody", null, (st.lichSuLuotChay || []).slice(0, 24).map((x) => h("tr", null, h("td", null, dateTime(x.thoiGian)), h("td", null, x.giay), h("td", null, x.baiThuDuoc), h("td", null, x.baiMoiCanXuLy), h("td", null, x.baiDang), h("td", null, x.baiLoi), h("td", null, "$" + x.chiPhiUSD)))))));
      if ((run.nguonLoi || []).length) page.append(h("h2", null, "Nguồn lỗi lượt gần nhất"), h("ul", null, run.nguonLoi.map((e) => h("li", null, `${e.nguon} [${e.quocGia}]: ${e.loi}`))));
    } else if (name === "da-luu") {
      if (!S.saved.length) { page.append(h("div", { class: "empty" }, h("strong", null, "Chưa có bài nào"), "Bấm “Lưu bài” trong trang bài để đọc sau.")); return; }
      page.append(h("div", { class: "timeline" }, S.saved.map((c) => rowItem(c))));
    } else page.append(P("Trang không tồn tại."));
  }
  const kpi = (v, l) => h("div", { class: "kpi" }, h("b", null, String(v)), h("span", null, l));

  // ------------------------------------------------------------ mục lục
  function renderSidebar(r) {
    const day = Date.now() - DAY;
    const recent = S.latest.filter((c) => Date.parse(c.thoiGianGoc) >= day);
    const cntC = {}, cntT = {};
    for (const c of recent) { cntC[c.quocGia] = (cntC[c.quocGia] || 0) + 1; const m = catOf(c.theLoai).ma; cntT[m] = (cntT[m] || 0) + 1; }
    const isHome = !r.bai && !r.trang && !r.tim;
    const base = isHome ? { ...r } : { tl: [], qg: [], loai: [], tg: "", ngay: "" };
    $("#facet-country").replaceChildren(...S.cfg.quocGia.map((q) => h("li", null, h("button", {
      "aria-pressed": String(isHome && r.qg.includes(q.ma)), title: `${cntC[q.ma] || 0} tin mới trong 24 giờ`,
      onclick: () => { go(urlFor({ ...base, qg: toggleIn(base.qg, q.ma) })); closeMenu(); },
    }, h("span", { class: "flag", text: q.co }), q.ten, h("span", { class: "count" }, cntC[q.ma] || 0)))));
    $("#facet-category").replaceChildren(...S.cfg.theLoai.map((t) => h("li", null, h("button", {
      "aria-pressed": String(isHome && r.tl.includes(t.ma)), style: { "--c": t.mau }, title: `${cntT[t.ma] || 0} tin mới trong 24 giờ`,
      onclick: () => { go(urlFor({ ...base, tl: toggleIn(base.tl, t.ma) })); closeMenu(); },
    }, h("span", { class: "dot" }), t.ten, h("span", { class: "count" }, cntT[t.ma] || 0)))));
    const times = [["1gio", "1 giờ qua"], ["homnay", "Hôm nay"], ["7ngay", "7 ngày"]];
    $("#time-chips").replaceChildren(...times.map(([v, l]) => h("button", { class: "chip", "aria-pressed": String(isHome && r.tg === v),
      onclick: () => { go(urlFor({ ...base, tg: base.tg === v ? "" : v, ngay: "" })); closeMenu(); } }, l)));
    const di = $("#date-input");
    di.value = isHome ? r.ngay : "";
    di.max = ymdVN(new Date());
    const types = [["tin", "Tin"], ["phan-tich", "Phân tích"], ["binh-luan", "Bình luận"]];
    $("#type-chips").replaceChildren(...types.map(([v, l]) => h("button", { class: "chip", "aria-pressed": String(isHome && r.loai.includes(v)),
      onclick: () => { go(urlFor({ ...base, loai: toggleIn(base.loai, v) })); closeMenu(); } }, l)));
    document.querySelectorAll(".side-link").forEach((a) => a.classList.toggle("on",
      (a.dataset.nav === "home" && isHome && !hasFilter(r)) || (a.getAttribute("href") === "?trang=da-luu" && r.trang === "da-luu")));
  }

  // ------------------------------------------------------------ vẽ trang
  let renderSeq = 0;
  async function render(scrollTop) {
    const seq = ++renderSeq;
    const r = route();
    const main = $("#main");
    if (speaking) { speechSynthesis.cancel(); speaking = false; }
    if (io) { io.disconnect(); io = null; }
    lazyObs.forEach((o) => o.disconnect()); lazyObs = [];
    document.querySelectorAll(".sentinel, .load-more").forEach((e) => e.remove());
    $("#progress").hidden = true;
    renderSidebar(r);
    const frag = h("div");
    document.title = S.cfg.tenWeb;
    if (r.bai) await renderArticle(frag, r);
    else if (r.trang) await renderPage(frag, r.trang);
    else if (r.tim) await renderSearch(frag, r);
    else if (hasFilter(r)) await renderList(frag, r);
    else renderHome(frag);
    if (seq !== renderSeq) return;
    main.replaceChildren(...frag.childNodes);
    // các phần tử chờ (sentinel) đã được gắn vào frag -> chuyển theo
    document.documentElement.classList.toggle("dim-off", !S.settings.dimRead);
    if (scrollTop) window.scrollTo(0, history.state && history.state.scroll ? history.state.scroll : 0);
    if (r.bai || r.trang) main.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------ cập nhật mới (mỗi 15 phút)
  function setUpdated() {
    if (!S.capNhat) return;
    const s1 = $("#updated"), s2 = $("#updated-m");
    s1.replaceChildren("Cập nhật lúc ", h("b", null, time(S.capNhat)));
    s2.replaceChildren(h("b", null, time(S.capNhat)));
    s1.title = s2.title = dateTime(S.capNhat);
  }
  let pending = null;
  async function checkNew() {
    try {
      const [d, man] = await Promise.all([getJSON("data/latest.json", true), getJSON("data/manifest.json", true).catch(() => null)]);
      if (man) S.avail = { days: new Set(man.ngay || []), months: new Set(man.timKiem || []) };
      if (d.capNhat && d.capNhat !== S.capNhat) {
        const known = new Set(S.latest.map((c) => c.id));
        const n = d.bai.filter((c) => !known.has(c.id)).length;
        pending = d;
        if (n > 0) {
          const pill = $("#new-pill");
          pill.textContent = `Có ${n} tin mới – bấm để xem`;
          pill.hidden = false;
        } else applyLatest(d);
      }
    } catch (e) { /* mất mạng: thử lại lần sau */ }
  }
  function applyLatest(d) {
    S.latest = d.bai || [];
    S.capNhat = d.capNhat;
    setUpdated();
  }

  // ------------------------------------------------------------ cài đặt
  function applySettings() {
    const d = document.documentElement;
    let t = S.settings.theme;
    if (t === "auto") t = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    d.dataset.theme = t;
    d.dataset.size = S.settings.size;
    d.dataset.font = S.settings.font;
    d.classList.toggle("dim-off", !S.settings.dimRead);
    $("#btn-theme").replaceChildren(svgUse(t === "dark" ? "i-sun" : "i-moon"));
    const meta = document.querySelectorAll('meta[name="theme-color"]');
    const col = getComputedStyle(d).getPropertyValue("--paper").trim();
    meta.forEach((m) => m.setAttribute("content", col));
  }
  function openSettings() {
    const f = $("#settings-form");
    f.theme.value = S.settings.theme;
    f.size.value = S.settings.size;
    f.font.value = S.settings.font;
    f.showLink.checked = S.settings.showLink == null ? S.cfg.hienLinkMacDinh : S.settings.showLink;
    f.dimRead.checked = S.settings.dimRead;
    $("#fav-countries").replaceChildren(...S.cfg.quocGia.map((q) => h("label", null, h("input", { type: "checkbox", name: "favC", value: q.ma, checked: S.settings.favC.includes(q.ma) }), `${q.co} ${q.ten}`)));
    $("#fav-categories").replaceChildren(...S.cfg.theLoai.map((t) => h("label", null, h("input", { type: "checkbox", name: "favT", value: t.ma, checked: S.settings.favT.includes(t.ma) }), t.ten)));
    $("#settings").showModal();
  }
  function bindSettings() {
    const f = $("#settings-form");
    f.addEventListener("change", (e) => {
      const n = e.target.name;
      if (["theme", "size", "font"].includes(n)) S.settings[n] = e.target.value;
      else if (n === "showLink" || n === "dimRead") S.settings[n] = e.target.checked;
      else if (n === "favC" || n === "favT") S.settings[n] = [...f.querySelectorAll(`input[name=${n}]:checked`)].map((i) => i.value);
      saveSettings();
      applySettings();
    });
    $("#settings").addEventListener("close", () => render(false));
    $("#btn-export").addEventListener("click", () => {
      const blob = new Blob([JSON.stringify({ phienBan: 1, settings: S.settings, saved: S.saved, read: [...S.read] }, null, 1)], { type: "application/json" });
      const a = h("a", { href: URL.createObjectURL(blob), download: "ban-tin-cai-dat.json" });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    });
    $("#import-file").addEventListener("change", async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      try {
        const d = JSON.parse(await file.text());
        if (d && typeof d.settings === "object") { S.settings = Object.assign(S.settings, d.settings); saveSettings(); }
        if (Array.isArray(d.saved)) { S.saved = d.saved.filter((x) => x && typeof x.id === "string").slice(0, 500); store.set("saved", S.saved); }
        if (Array.isArray(d.read)) { S.read = new Set(d.read.filter((x) => typeof x === "string")); store.set("read", [...S.read]); }
        applySettings(); updateSavedCount(); openSettings(); toast("Đã nhập cài đặt");
      } catch (err) { toast("File không hợp lệ"); }
      e.target.value = "";
    });
    $("#btn-clear-read").addEventListener("click", () => { S.read.clear(); store.set("read", []); toast("Đã xóa lịch sử đã đọc"); });
    $("#btn-offline").addEventListener("click", prefetchOffline);
  }
  async function prefetchOffline() {
    if (!("caches" in window)) { toast("Trình duyệt không hỗ trợ"); return; }
    const st = $("#offline-status");
    const urls = S.latest.map((c) => `data/bai/${c.p}/${c.id}.json`);
    const cache = await caches.open("btqt-data");
    let done = 0;
    const worker = async () => {
      while (urls.length) {
        const u = urls.shift();
        try { if (!(await cache.match(u))) await cache.add(u); } catch (e) { /* bỏ qua */ }
        done++;
        if (done % 10 === 0) st.textContent = `Đã tải ${done} bài…`;
      }
    };
    st.textContent = "Đang tải…";
    await Promise.all([worker(), worker(), worker(), worker()]);
    st.textContent = `Xong: ${done} bài sẵn sàng đọc offline.`;
  }

  // ------------------------------------------------------------ menu, tìm kiếm, phím tắt
  function openMenu() { $("#sidebar").classList.add("open"); $("#scrim").hidden = false; $("#btn-menu").setAttribute("aria-expanded", "true"); $("#btn-close-menu").focus(); }
  function closeMenu() { $("#sidebar").classList.remove("open"); $("#scrim").hidden = true; $("#btn-menu").setAttribute("aria-expanded", "false"); }

  function bindUI() {
    document.addEventListener("click", (e) => {
      const a = e.target.closest("a[href]");
      if (!a || a.target === "_blank" || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
      const url = new URL(a.href, location.href);
      if (url.origin !== location.origin || url.pathname !== location.pathname) return;
      e.preventDefault();
      closeMenu();
      if (url.search === location.search) { window.scrollTo({ top: 0, behavior: "smooth" }); return; }
      history.replaceState({ ...(history.state || {}), scroll: window.scrollY }, "");
      go(url.search || "./");
    });
    window.addEventListener("popstate", () => render(true));
    $("#btn-menu").addEventListener("click", openMenu);
    $("#btn-close-menu").addEventListener("click", closeMenu);
    $("#scrim").addEventListener("click", closeMenu);
    $("#btn-settings").addEventListener("click", openSettings);
    $("#btn-theme").addEventListener("click", () => {
      const cur = document.documentElement.dataset.theme;
      S.settings.theme = cur === "dark" ? "light" : "dark";
      saveSettings(); applySettings();
    });
    const sizes = ["s", "m", "l", "xl"];
    $("#btn-font").addEventListener("click", () => {
      S.settings.size = sizes[(sizes.indexOf(S.settings.size) + 1) % sizes.length];
      saveSettings(); applySettings();
      toast("Cỡ chữ: " + { s: "Nhỏ", m: "Vừa", l: "Lớn", xl: "Rất lớn" }[S.settings.size]);
    });
    const form = $("#search-form"), input = $("#search-input");
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = input.value.trim();
      if (q) { go("?tim=" + encodeURIComponent(q)); input.blur(); form.classList.remove("open"); }
    });
    $("#btn-search-mobile").addEventListener("click", () => { form.classList.add("open"); input.focus(); });
    input.addEventListener("blur", () => setTimeout(() => form.classList.remove("open"), 150));
    $("#date-input").addEventListener("change", (e) => {
      const r = route();
      const base = (!r.bai && !r.trang && !r.tim) ? r : { tl: [], qg: [], loai: [] };
      go(urlFor({ ...base, tg: "", ngay: e.target.value }));
      closeMenu();
    });
    document.addEventListener("keydown", (e) => {
      const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
      if (e.key === "/" && !typing) { e.preventDefault(); if (innerWidth < 1024) form.classList.add("open"); input.focus(); }
      else if (e.key === "Escape") { closeMenu(); if (typing) input.blur(); }
    });
    $("#new-pill").addEventListener("click", () => {
      $("#new-pill").hidden = true;
      if (pending) applyLatest(pending);
      pending = null;
      render(true);
    });
    const toTop = $("#to-top");
    toTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
    let ticking = false;
    window.addEventListener("scroll", () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        toTop.hidden = window.scrollY < 900;
        const pr = $("#progress");
        if (!pr.hidden) {
          const max = document.documentElement.scrollHeight - innerHeight;
          pr.style.transform = `scaleX(${max > 0 ? Math.min(1, window.scrollY / max) : 0})`;
        }
      });
    }, { passive: true });
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (S.settings.theme === "auto") applySettings(); });
  }

  // ------------------------------------------------------------ khởi động
  async function init() {
    try {
      const [cfg, latest, man] = await Promise.all([getJSON("config.json"), getJSON("data/latest.json").catch(() => ({ bai: [] })),
        getJSON("data/manifest.json").catch(() => ({}))]);
      S.cfg = cfg;
      S.avail = { days: new Set(man.ngay || []), months: new Set(man.timKiem || []) };
      for (const t of cfg.theLoai) { S.cat.set(t.ten, t); S.catBySlug.set(t.ma, t); }
      for (const q of cfg.quocGia) S.country.set(q.ma, q);
      $("#brand-name").textContent = cfg.tenWeb;
      applyLatest(latest);
    } catch (e) {
      $("#main").replaceChildren(h("div", { class: "empty" }, h("strong", null, "Không tải được dữ liệu"), "Kiểm tra kết nối mạng rồi tải lại trang."));
      return;
    }
    $("#today-line").textContent = fmtDay.format(new Date());
    applySettings();
    bindUI();
    bindSettings();
    updateSavedCount();
    await render(false);
    setInterval(checkNew, 15 * 60 * 1000);
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkNew(); });
    if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
    // tải sẵn vài bài mới nhất khi rảnh để đọc offline
    const conn = navigator.connection;
    if ("caches" in window && !(conn && (conn.saveData || /2g/.test(conn.effectiveType || "")))) {
      (window.requestIdleCallback || ((f) => setTimeout(f, 3000)))(async () => {
        const cache = await caches.open("btqt-data");
        for (const c of S.latest.slice(0, 30)) { const u = `data/bai/${c.p}/${c.id}.json`; try { if (!(await cache.match(u))) await cache.add(u); } catch (e) { break; } }
      });
    }
  }
  init();
})();
