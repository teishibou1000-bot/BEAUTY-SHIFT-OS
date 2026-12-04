(function () {
  const autosize = (t) => { t.style.height = "auto"; t.style.height = t.scrollHeight + 4 + "px"; };
  document.querySelectorAll("textarea.autosize").forEach((t) => {
    autosize(t);
    t.addEventListener("input", () => autosize(t));
  });

  const gen = document.getElementById("generate");
  if (gen) {
    gen.addEventListener("click", async () => {
      if (gen.dataset.has === "1" && !confirm("今の台本を作り直します。手で直した内容は上書きされます。よろしいですか？")) return;
      const msg = document.getElementById("gen-msg");
      gen.disabled = true;
      msg.textContent = "AIが台本を作っています…(1〜2分)";
      try {
        const r = await fetch(`/api/projects/${gen.dataset.pid}/script/generate`, { method: "POST" });
        const d = await r.json();
        if (!r.ok) throw new Error(d.error);
        location.reload();
      } catch (e) {
        msg.textContent = "失敗しました: " + e.message;
        gen.disabled = false;
      }
    });
  }

  const form = document.getElementById("script-form");
  if (!form) return;
  form.querySelectorAll(".f-narration").forEach((t) => {
    const est = t.closest(".section").querySelector(".est");
    t.addEventListener("input", () => (est.textContent = `約${Math.round(t.value.replace(/\s/g, "").length / 5)}秒`));
  });
  let dirty = false;
  form.addEventListener("input", () => { dirty = true; document.getElementById("save-msg").textContent = "未保存"; });
  window.addEventListener("beforeunload", (e) => { if (dirty) e.preventDefault(); });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = {
      youtube_title: form.youtube_title.value,
      thumbnail_text: form.thumbnail_text.value,
      description: form.description.value,
      hashtags: form.hashtags.value,
      sections: {},
      shorts: {},
    };
    form.querySelectorAll(".section").forEach((s) => {
      body.sections[s.dataset.sid] = {
        heading: s.querySelector(".f-heading").value,
        narration: s.querySelector(".f-narration").value,
        material_ids: [...s.querySelectorAll(".f-mat:checked")].map((c) => c.value),
      };
    });
    form.querySelectorAll(".short").forEach((s) => {
      body.shorts[s.dataset.i] = {
        title: s.querySelector(".f-title").value,
        hook: s.querySelector(".f-hook").value,
        caption: s.querySelector(".f-caption").value,
      };
    });
    const r = await fetch(`/api/projects/${form.dataset.pid}/script`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const msg = document.getElementById("save-msg");
    if (r.ok) { dirty = false; msg.textContent = "保存しました"; setTimeout(() => location.reload(), 500); }
    else msg.textContent = (await r.json()).error;
  });
})();
