// Theme Studio - Mods tab: changes to the phone's own software (MMI) and settings for SDK apps.
//   1. The App manager's main-menu entry (Air Strike's row): icon and name, kept in this theme (MMIRes).
//   2. Main-menu entries that open an SDK app instead of the stock app (tools/build_mmi_mods.py ->
//      flashtest/stepA4_mods.sh; the App manager's launchers, NOTES.md).
//   3. Calendar+ tags (names and colours) -> TAGS.TXT for E:\APPS\CALPLUS\.
// Uses el, $, IC, head, api, toast, imageUrl, ensureInfo, uploadImage, textFor, saveText, updateTheme,
// render, draw and S from app.js.
"use strict";

const APPMGR = { icon: "0:1215", big: "0:1246", text: [0, 4537], menu_id: 0x1c };

async function renderMods(c) {
  const t = S.theme;
  const st = await api(`/api/theme/${encodeURIComponent(t.name)}/mods`);
  await ensureInfo([APPMGR.icon, APPMGR.big]);
  const mods = st.mods;
  const custom = !!(t.images[APPMGR.icon] || t.images[APPMGR.big]);
  const label = textFor(`${APPMGR.text[0]}:${APPMGR.text[1]}`, S.lang, (S.meta.sim.apps.find(a => a.app === APPMGR.menu_id) || { label: [] }).label[S.lang] || "Air Strike");

  // ---- 1. App manager entry ----
  const pick = () => new Promise(res => { const i = el("input", { type: "file", accept: "image/*" }); i.onchange = () => res(i.files[0]); i.click(); });
  const icons = el("div", { class: "mods-icons" },
    [APPMGR.icon, APPMGR.big].map(k => el("figure", {}, el("img", { src: imageUrl(k) || "", alt: k, class: k === APPMGR.icon ? "i76" : "i160" }),
      el("figcaption", {}, k === APPMGR.icon ? "grid 76×76" : "big 160×160"))));
  const labelIn = el("input", { type: "text", value: label, maxlength: 20, "aria-label": "Menu name" });
  const appmgr = el("div", { class: "card" },
    el("h3", {}, IC("application_view_icons"), "Apps (App manager) in the main menu"),
    el("p", { class: "hint" }, "The App manager uses the main-menu row of Air Strike (menu entry 0x1c). Its icon and name are images 1215 / 1246 and text 4537 in the resource partition, so they are part of this theme and go to the phone with Build & flash."),
    icons,
    el("div", { class: "row mods-row" },
      el("button", { class: "primary", onclick: async () => { updateTheme(await api(`/api/theme/${t.name}/appmgr/default`, { method: "POST" })); toast("Apps icon and name added to the theme"); render(); draw(); } }, IC("tick"), "Use the Apps icon and name"),
      el("button", { onclick: async () => { const f = await pick(); if (!f) return; await uploadImage(APPMGR.icon, f); await uploadImage(APPMGR.big, f); } }, IC("picture_edit"), "Upload an icon…"),
      custom ? el("button", { class: "danger", onclick: async () => { for (const k of [APPMGR.icon, APPMGR.big]) { const [m, i] = k.split(":"); updateTheme(await api(`/api/theme/${t.name}/image/${m}/${i}`, { method: "DELETE" })); } render(); draw(); } }, IC("arrow_undo"), "Stock icon") : null),
    el("div", { class: "notice mods-next" }, IC("information", 32),
      el("span", {}, "The icon and name are saved in the theme \u201c", t.name, "\u201d. They reach the phone with the theme, not with \u201cBuild MMI mods\u201d: ",
        el("b", {}, "Build tab \u2192 Build theme"), ", then ", el("code", {}, "flashtest/step4_theme.sh " + t.name), "."),
      el("button", { onclick: () => setView("build") }, IC("compile"), "Go to Build")),
    el("div", { class: "row mods-row" }, el("label", {}, "Name in the menu (all languages): "), labelIn,
      el("button", { onclick: async () => {
        for (let l = 0; l < S.meta.langs.length; l++) await saveText(APPMGR.text[0], APPMGR.text[1], l, labelIn.value);
        toast("Name saved"); render(); draw();
      } }, IC("diskette"), "Save name")));

  // ---- 2. menu entries -> apps ----
  const apps = S.meta.sim.apps.filter(a => a.app !== APPMGR.menu_id && !a.stk);
  const sel = {};
  const rows = apps.map(a => {
    const cur = mods.redirects["0x" + a.app.toString(16)] || "";
    const s = el("select", { "aria-label": "Opens" }, el("option", { value: "" }, "the stock app"),
      st.apps.map(f => el("option", { value: f }, f)));
    s.value = cur;
    sel[a.app] = s;
    return el("tr", {}, el("td", {}, el("img", { src: imageUrl(a.key) || "", width: 24, height: 24, alt: "" })),
      el("td", {}, textFor(a.text_key, S.lang, a.label[S.lang] || a.label[0])), el("td", { class: "mono" }, "0x" + a.app.toString(16)), el("td", {}, s));
  });
  const logBox = el("pre", { class: "log", hidden: true });
  const save = async () => {
    const redirects = {};
    for (const [id, s] of Object.entries(sel)) if (s.value) redirects["0x" + (+id).toString(16)] = s.value;
    return api(`/api/theme/${t.name}/mods`, { method: "PUT", body: JSON.stringify({ redirects, tags: mods.tags }) });
  };
  const menu = el("div", { class: "card" },
    el("h3", {}, IC("wrench"), "Main-menu entries that open an app"),
    el("p", { class: "hint" }, "Point a stock menu entry at one of your SDK apps (from sdk/apps; copy its .APP to E:\\APPS on the card). Example: Calendar → CALPLUS.APP. This changes the phone's MMI program (the App manager's block and the menu tables), so it is built and flashed separately from the theme: run flashtest/stepA1_read_mmi.sh, Build here, then flashtest/stepA4_mods.sh. Undo everything: flashtest/stepA0_undo_sdk.sh. Show or hide entries in the Menu icons tab."),
    st.installed ? null : el("div", { class: "notice" }, IC("error", 32), "The App manager is not installed on the phone yet (flashtest/stepA2_sdk_hello.sh)."),
    el("table", { class: "mods-table" }, el("tbody", {}, rows)),
    el("div", { class: "row mods-row" },
      el("button", { onclick: async () => { try { await save(); toast("Saved"); } catch (e) { toast(e.message); } } }, IC("diskette"), "Save"),
      el("button", { class: "primary", onclick: async () => {
        try {
          await save();
          const r = await api(`/api/theme/${t.name}/mods/build`, { method: "POST" });
          logBox.hidden = false;
          logBox.textContent = r.log + (r.ok ? "\n\nNext: flashtest/stepA4_mods.sh (writes " + r.plan.blocks.join(", ") + "), then copy the apps to E:\\APPS." : "");
          toast(r.ok ? "Built" : "Build failed");
        } catch (e) { toast(e.message); }
      } }, IC("compile"), "Build MMI mods")),
    st.plan ? el("p", { class: "hint" }, "Last build: ", JSON.stringify(st.plan.redirects), " → blocks ", st.plan.blocks.join(", ")) : null,
    logBox);

  // ---- 3. Calendar+ tags ----
  const tagRows = mods.tags.map((tg, i) => {
    const n = el("input", { type: "text", value: tg[0], maxlength: 11, "aria-label": `Tag ${i + 1} name` });
    const col = el("input", { type: "color", value: tg[1], "aria-label": `Tag ${i + 1} colour` });
    const upd = () => { mods.tags[i] = [n.value.replace(/\s+/g, "_"), col.value]; };
    n.addEventListener("input", upd); col.addEventListener("input", upd);
    return el("div", { class: "mods-tag" }, el("span", { class: "mono" }, String(i + 1)), col, n);
  });
  const tags = el("div", { class: "card" },
    el("h3", {}, IC("color_wheel"), "Calendar+ tags"),
    el("p", { class: "hint" }, "Six tags (plus None) for Calendar+ (sdk/apps/calplus). Save, download TAGS.TXT and copy it to E:\\APPS\\CALPLUS\\ on the memory card; Calendar+ reads it when it starts. Names without spaces."),
    el("div", { class: "mods-tags" }, tagRows),
    el("div", { class: "row mods-row" },
      el("button", { onclick: async () => { try { await save(); toast("Tags saved"); } catch (e) { toast(e.message); } } }, IC("diskette"), "Save tags"),
      el("a", { class: "button", href: `/api/theme/${encodeURIComponent(t.name)}/mods/TAGS.TXT`, download: "TAGS.TXT",
        onclick: async () => { try { await save(); } catch (e) { toast(e.message); } } }, IC("download"), "Download TAGS.TXT")));

  c.replaceChildren(head("wrench", "Mods"),
    el("p", { class: "lead" }, "Changes beyond the theme: the App manager's menu entry, stock menu entries that open SDK apps, and settings for SDK apps."),
    el("div", { class: "body mods" }, appmgr, menu, tags));
}
window.renderMods = renderMods;
