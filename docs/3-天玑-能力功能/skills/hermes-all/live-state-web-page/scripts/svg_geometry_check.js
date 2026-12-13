// SVG 架构图几何自检 — 在页面里用 browser_console 跑, 不要靠截图目测。
// 用法: 打开目标页 → browser_console(expression = 本文件) → 要求 innerHits / ov / oob 全为空数组。
// 原理: 每条 path 按 3px 步长采样, 点落在任何节点框内部 = 连线穿框; 文本两两比包围盒 = 重叠/越界。
(() => {
  try {
    const svg = document.querySelector('svg');
    const vb = svg.viewBox.baseVal;
    const boxes = [...svg.querySelectorAll('rect')]
      .filter(r => r.classList.contains('b') || r.classList.contains('m'))   // b=节点框 m=模块框
      .map(r => { const b = r.getBBox(); return { x: b.x, y: b.y, w: b.width, h: b.height }; });

    const paths = [...svg.querySelectorAll('path')];
    const inner = {};
    paths.forEach((p, i) => {
      const L = p.getTotalLength();
      for (let d = 0; d <= L; d += 3) {
        const pt = p.getPointAtLength(d);
        for (let j = 0; j < boxes.length; j++) {
          const b = boxes[j], pad = 1.5;                                   // pad: 允许贴着边框起止
          if (pt.x > b.x + pad && pt.x < b.x + b.w - pad &&
              pt.y > b.y + pad && pt.y < b.y + b.h - pad) { inner[i] = 1; break; }
        }
      }
    });

    const texts = [...svg.querySelectorAll('text')].map(t => {
      const b = t.getBBox();
      return { txt: (t.textContent || '').slice(0, 18), x: b.x, y: b.y, r: b.x + b.width, bo: b.y + b.height };
    });
    const oob = texts.filter(t => t.r > vb.width - 3 || t.bo > vb.height - 3 || t.x < 1 || t.y < 1);
    const ov = [];
    for (let a = 0; a < texts.length; a++) for (let b = a + 1; b < texts.length; b++) {
      const A = texts[a], B = texts[b];
      if (A.x < B.r && B.x < A.r && A.y < B.bo && B.y < A.bo) ov.push([A.txt, B.txt]);
    }
    // 注意: 节点框内部的标签文字本来就该在框里 -> 只查 text-vs-text, 不查 text-vs-box
    return JSON.stringify({
      viewBox: [vb.width, vb.height], boxes: boxes.length, paths: paths.length,
      innerHits: Object.keys(inner).map(Number),      // 期望 []
      textOverlaps: ov.slice(0, 10),                   // 期望 []
      textOutOfBounds: oob.map(t => t.txt)             // 期望 []
    });
  } catch (e) { return 'ERR ' + e.message; }
})()
