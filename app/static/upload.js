(function () {
  const form = document.getElementById("upload-form");
  if (!form) return;
  const pid = form.dataset.pid;
  const msg = document.getElementById("message");
  const list = document.getElementById("progress");
  const btn = document.getElementById("submit");

  function put(upload, file, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open(upload.method, upload.url);
      Object.entries(upload.headers || {}).forEach(([k, v]) => xhr.setRequestHeader(k, v));
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
      xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error("HTTP " + xhr.status)));
      xhr.onerror = () => reject(new Error("通信エラー"));
      xhr.send(file);
    });
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const files = Array.from(document.getElementById("files").files);
    msg.textContent = "";
    list.innerHTML = "";
    if (!files.length) { msg.textContent = "ファイルを選んでください"; return; }
    if (!document.getElementById("consent").checked) {
      msg.textContent = "公開同意を確認した素材だけアップロードできます"; return;
    }
    btn.disabled = true;
    try {
      const res = await fetch(`/api/projects/${pid}/uploads`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          files: files.map((f) => ({ name: f.name, size: f.size, type: f.type })),
          category_hint: document.getElementById("category").value,
          customer_code: document.getElementById("customer").value,
          consent: { confirmed: true, note: document.getElementById("consent-note").value },
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "開始できませんでした");

      let done = 0;
      for (let i = 0; i < data.items.length; i++) {
        const item = data.items[i];
        const li = document.createElement("li");
        li.textContent = `${item.name}: 0%`;
        list.appendChild(li);
        try {
          await put(item.upload, files[i], (p) => (li.textContent = `${item.name}: ${Math.round(p * 100)}%`));
          const c = await fetch(`/api/projects/${pid}/materials/${item.material_id}/complete`, { method: "POST" });
          if (!c.ok) throw new Error((await c.json()).error);
          li.textContent = `${item.name}: 完了`;
          done++;
        } catch (err) {
          li.textContent = `${item.name}: 失敗(${err.message})`;
          li.className = "error";
        }
      }
      msg.textContent = `${done}/${data.items.length}件アップロードしました`;
      if (done) setTimeout(() => location.reload(), 800);
    } catch (err) {
      msg.textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  });
})();
