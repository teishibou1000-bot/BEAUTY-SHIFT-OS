(function () {
  const cards = document.querySelectorAll(".rec");
  if (!cards.length) return;
  const canRecord = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  if (!canRecord) {
    document.getElementById("rec-support").hidden = false;
    cards.forEach((c) => (c.querySelector(".rec-controls").hidden = true));
  }

  // iPhoneのSafariは audio/mp4、Chromeは audio/webm
  const mime = ["audio/mp4", "audio/webm;codecs=opus", "audio/webm"].find(
    (t) => window.MediaRecorder && MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t)) || "";
  let stream = null;
  let active = null; // 録音中のカード

  async function getStream() {
    if (!stream) stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true } });
    return stream;
  }

  async function upload(card, blob) {
    const msg = card.querySelector(".msg");
    const type = (blob.type || "audio/mp4").split(";")[0];
    msg.textContent = "保存中…";
    const r = await fetch(`/api/projects/${card.dataset.pid}/narration/${card.dataset.sid}`, {
      method: "POST", headers: { "Content-Type": type }, body: blob });
    const d = await r.json();
    if (!r.ok) { msg.textContent = "保存できませんでした: " + d.error; return false; }
    msg.textContent = "";
    const st = card.querySelector(".rec-state");
    st.textContent = `録音済み ${d.duration}秒`;
    st.classList.add("ok");
    let saved = card.querySelector("audio.saved");
    if (!saved) {
      saved = document.createElement("audio");
      saved.className = "saved"; saved.controls = true;
      card.querySelector(".prompter").after(saved);
    }
    saved.src = d.url;
    card.querySelector(".rec-review").hidden = true;
    return true;
  }

  cards.forEach((card) => {
    const btn = card.querySelector(".rec-btn");
    const timer = card.querySelector(".timer");
    const review = card.querySelector(".rec-review");
    const take = card.querySelector("audio.take");
    let rec = null, chunks = [], blob = null, t0 = 0, tick = null;

    btn.addEventListener("click", async () => {
      if (rec && rec.state === "recording") { rec.stop(); return; }
      if (active && active !== card) { alert("他のセクションを録音中です"); return; }
      try {
        const s = await getStream();
        rec = new MediaRecorder(s, mime ? { mimeType: mime } : undefined);
      } catch (e) {
        card.querySelector(".msg").textContent = "マイクを使えませんでした。Safariの設定でマイクを許可してください";
        return;
      }
      chunks = [];
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = () => {
        clearInterval(tick);
        active = null;
        card.classList.remove("recording");
        btn.textContent = "● 録音";
        blob = new Blob(chunks, { type: rec.mimeType || mime || "audio/mp4" });
        take.src = URL.createObjectURL(blob);
        review.hidden = false;
      };
      rec.start(1000);
      active = card;
      card.classList.add("recording");
      btn.textContent = "■ 停止";
      review.hidden = true;
      t0 = Date.now();
      timer.textContent = "0秒";
      tick = setInterval(() => (timer.textContent = `${Math.round((Date.now() - t0) / 1000)}秒`), 500);
    });

    card.querySelector(".save-btn").addEventListener("click", () => blob && upload(card, blob));
    card.querySelector(".retry-btn").addEventListener("click", () => { review.hidden = true; btn.click(); });
    card.querySelector(".file-btn").addEventListener("change", (e) => {
      const f = e.target.files[0];
      if (f) upload(card, f);
    });
  });
})();
