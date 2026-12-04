(function () {
  const box = document.getElementById("render-box");
  if (box) {
    const pid = box.dataset.pid;
    const btn = document.getElementById("start");
    const step = document.getElementById("step");

    const poll = async () => {
      const r = await fetch(`/api/projects/${pid}/render`);
      const d = await r.json();
      if (d.state === "running") {
        step.textContent = d.step || "編集中…";
        setTimeout(poll, 3000);
      } else if (d.state === "done") {
        step.textContent = "完了しました";
        location.reload();
      } else if (d.state === "error") {
        step.innerHTML = "";
        const e = document.createElement("span");
        e.className = "error";
        e.textContent = "失敗: " + d.error;
        step.appendChild(e);
        btn.disabled = false;
        btn.textContent = "もう一度編集する";
      }
    };
    if (box.dataset.state === "running") setTimeout(poll, 2000);

    btn.addEventListener("click", async () => {
      btn.disabled = true;
      btn.textContent = "編集中…";
      step.textContent = "開始しています";
      const r = await fetch(`/api/projects/${pid}/render`, { method: "POST" });
      if (!r.ok) {
        step.textContent = (await r.json()).error;
        btn.disabled = false;
        return;
      }
      setTimeout(poll, 1500);
    });

    const bgm = document.getElementById("bgm");
    bgm && bgm.addEventListener("change", async () => {
      const f = bgm.files[0];
      if (!f) return;
      const m = document.getElementById("bgm-msg");
      m.textContent = " アップロード中…";
      const r = await fetch(`/api/projects/${pid}/bgm`, {
        method: "POST", headers: { "Content-Type": (f.type || "audio/mpeg").split(";")[0] }, body: f });
      m.textContent = r.ok ? " 設定しました(次の編集から反映)" : " " + (await r.json()).error;
    });
  }

  document.querySelectorAll(".copy").forEach((b) => {
    b.addEventListener("click", async () => {
      const t = b.parentElement.querySelector(".copy-text").innerText.trim();
      try { await navigator.clipboard.writeText(t); b.textContent = "コピーしました"; }
      catch { b.textContent = "長押しで選択してください"; }
      setTimeout(() => (b.textContent = "コピー"), 1500);
    });
  });

  const review = document.getElementById("review");
  if (review) {
    const pid = review.dataset.pid;
    const ap = document.getElementById("approved");
    const posted = document.getElementById("posted");
    const send = async (body) => {
      const r = await fetch(`/api/projects/${pid}/review`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const d = await r.json();
      document.getElementById("review-msg").textContent = r.ok ? `ステータス: ${d.status}` : d.error;
      return r.ok;
    };
    ap.addEventListener("change", async () => {
      await send({ approved: ap.checked });
      if (posted.textContent.trim() !== "投稿済み") posted.disabled = !ap.checked;
    });
    posted.addEventListener("click", async () => {
      if (await send({ posted: true })) { posted.textContent = "投稿済み"; posted.disabled = true; }
    });
  }
})();
