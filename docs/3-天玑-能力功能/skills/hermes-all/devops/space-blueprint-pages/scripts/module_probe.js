// 盘/托盘里的件探针 —— 贴进 browser_console 执行 (页面模块作用域拿不到, 只能经 window.__S)
// 用法: 改 WIN 为要查的区域 (盘中心 ± 半宽), 返回 件数 / visible 数 / z 直方图 / 越界件
// 判据: 单峰 z=15 = 现行「件坐在盘面上」口径; 单峰 6/5 = 旧口径(埋进 10mm 板里)或旧页面缓存
(function (WIN) {
  var S = window.__S;
  if (!S || !S.scene) return 'no __S (页面没加载完 / 会话已回 about:blank, 先 navigate)';
  WIN = WIN || { x: 535, y: -297, hx: 210, hy: 210 };   // 默认: 桌面方盘 R_tab0
  var n = 0, vis = 0, mz = {}, par = { scene: 0, other: 0 }, far = [], sample = [];
  S.scene.traverse(function (o) {
    if (!(o.isGroup && o.children.length === 4 && o.children.every(function (c) { return c.isMesh; }))) return;  // 模块签名
    var v = o.getWorldPosition(o.position.clone());
    if (Math.abs(v.x - WIN.x) > WIN.hx || Math.abs(v.y - WIN.y) > WIN.hy) return;
    n++; if (o.visible) vis++;
    var z = Math.round(v.z); mz[z] = (mz[z] || 0) + 1;
    par[o.parent === S.scene ? 'scene' : 'other']++;
    if (sample.length < 4) sample.push([Math.round(v.x), Math.round(v.y), z]);
    if (v.z < -20 || v.z > 260) far.push([Math.round(v.x), Math.round(v.y), z]);
  });
  return JSON.stringify({ n: n, visible: vis, hidden: n - vis, zHist: mz, parent: par, sample: sample, nFar: far.length });
})(window.__WIN || null);
