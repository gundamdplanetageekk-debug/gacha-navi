(() => {
  const $ = (i) => document.getElementById(i), f = ["cn", "cp", "ck", "ct"].map($), out = $("cres");
  const q = new URLSearchParams(location.search);
  if (+q.get("n") > 0) f[0].value = +q.get("n");
  if (+q.get("p") > 0) f[1].value = +q.get("p");
  const clamp = (el, lo, hi) => Math.min(hi, Math.max(lo, Math.floor(+el.value || 0)));
  const yen = (v) => (Math.round(v / 100) * 100).toLocaleString("ja-JP") + "円";
  // p[k] = いまk種類持っている確率。1回まわすごとに更新する
  const step = (p, n) => p.map((v, k) => (v * k) / n + (k ? (p[k - 1] * (n - k + 1)) / n : 0));
  function run() {
    const n = clamp(f[0], 1, 40), price = clamp(f[1], 0, 100000), have = Math.min(n, clamp(f[2], 0, 40)), t = clamp(f[3], 0, 500);
    if (have >= n) { out.innerHTML = "<b>もう全種そろっています！</b>"; return; }
    let mean = 0; for (let i = 1; i <= n - have; i++) mean += n / i;
    let p = Array(n + 1).fill(0), at = 0, p50 = 0, p90 = 0; p[have] = 1;
    for (let i = 1; i <= 5000 && (!p90 || i <= t); i++) {
      p = step(p, n);
      if (i === t) at = p[n];
      if (!p50 && p[n] >= 0.5) p50 = i;
      if (!p90 && p[n] >= 0.9) p90 = i;
    }
    const pct = at > 0.999 ? "99.9%以上" : at > 0 && at < 0.001 ? "0.1%未満" : (at * 100).toFixed(1) + "%";
    const row = (a, b, c) => `<div><span>${a}</span><b>${b}</b><small>${c}</small></div>`;
    out.innerHTML = row("そろうまでの平均", mean.toFixed(1) + "回", price ? "約" + yen(mean * price) : "")
      + row(`あと${t}回でそろう確率`, pct, price ? yen(t * price) + "分" : "")
      + row("90%の確率でそろう回数", p90 + "回", price ? yen(p90 * price) + "（50%なら" + p50 + "回）" : "50%なら" + p50 + "回");
  }
  f.forEach((el) => el.addEventListener("input", run)); run();
})();
