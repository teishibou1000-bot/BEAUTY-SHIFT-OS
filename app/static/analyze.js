(function () {
  const btn = document.getElementById("analyze-all");
  if (btn) {
    btn.addEventListener("click", async () => {
      const pid = btn.dataset.pid;
      const ids = btn.dataset.ids.split(",").filter(Boolean);
      const msg = document.getElementById("analyze-msg");
      if (!ids.length) { msg.textContent = "未解析の素材はありません"; return; }
      btn.disabled = true;
      let ok = 0;
      const errors = [];
      for (let i = 0; i < ids.length; i++) {
        msg.textContent = `解析中… ${i + 1}/${ids.length}`;
        const r = await fetch(`/api/projects/${pid}/materials/${ids[i]}/analyze`, { method: "POST" });
        if (r.ok) ok++;
        else errors.push((await r.json()).error);
      }
      msg.textContent = `${ok}/${ids.length}件を解析しました` + (errors.length ? `(失敗: ${errors[0]})` : "");
      btn.disabled = false;
      if (ok) setTimeout(() => location.reload(), 800);
    });
  }

  // 人による修正(選んだらすぐ保存)
  document.querySelectorAll(".tile[data-mid]").forEach((tile) => {
    const send = async (body) => {
      const r = await fetch(`/api/projects/${tile.dataset.pid}/materials/${tile.dataset.mid}/update`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      tile.classList.toggle("saved", r.ok);
      if (!r.ok) alert((await r.json()).error);
    };
    const c = tile.querySelector(".fix-category");
    const s = tile.querySelector(".fix-step");
    const x = tile.querySelector(".fix-excluded");
    c && c.addEventListener("change", () => send({ category: c.value }));
    s && s.addEventListener("change", () => s.value && send({ process_step: s.value }));
    x && x.addEventListener("change", () => send({ excluded: x.checked }));
  });
})();
