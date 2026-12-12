# 单文件离线 HTML 导出 (three.js 场景页)

目标: 把在线 `/space/<p>` 场景页导成**双击就能打开**的 HTML —— 库、几何、规划数据全部内嵌, 断网/拷到别的机器也能看。验收口径是 `file://` 打开后画布有件、按钮能点、`js_errors` 为 0。

## 步骤

1. **取源**
   - `curl -s 'http://127.0.0.1:8888/space/<p>'` 拿页面 HTML(含内联 JS 与 import 语句)
   - 拉页面 fetch 的每个 JSON: `scene.json`、`plan.json`、`ik.json`, 以及各工序快照 `task/handover/fill/cart/unload` 与对应的 `*_ik.json`
   - 记下页面版本戳, 一并写进导出件的 `<title>` 与页面内文本, 方便确认拿到的是哪一版。
2. **库内联**
   - 读 `tools/three.module.js`(约 1.2 MB) → base64 → `data:text/javascript;base64,…`
   - 页面里 `import * as THREE from '/space/<p>/three.module.js'`(或 `'./three.module.js'`, 常配 `<base href>`)改指向这段 data URL; `file://` 下相对 import 一律 404。
3. **数据内嵌**
   - 一个 `const EMB={...}` 或若干 `<script id="emb-<name>" type="application/json">`
   - 生成时 `json.dumps(obj, separators=(',',':')).replace("</", "<\\/")` —— JSON 里出现 `</script>` 会当场截断整篇文档(内嵌的 URL/文案里就有)。
4. **fetch 拦截层**(放在所有页面脚本之前, 页面代码不动)
   ```js
   const _f = window.fetch;
   window.fetch = (u, o) => {
     const k = typeof u === 'string' ? u.split('?')[0].split('/').pop() : '';
     if (k in EMB) return Promise.resolve(new Response(JSON.stringify(EMB[k]),
       {status:200, headers:{'Content-Type':'application/json'}}));
     return _f(u, o);
   };
   ```
   带 query 的请求(如 `task.json?occ=&n=`)按去 query 后的文件名命中同一份快照。
5. **落盘交付**
   - 存到桌面这类他顺手的地方, 回复里给**绝对路径 + 文件大小 + 一句能/不能做什么**。

## 验收 (`file://`)

- `browser_navigate file:///home/<user>/Desktop/<name>.html`
- `browser_console`: `js_errors` 0; 件数 `visible+hidden` 守恒且等于在线页; 按钮/清单条数对得上
- 点一个**纯前端**按钮(摆盘/清空)跑几秒, 读状态行有步号推进 —— 只看"画出来了"不算过

## 坑

- `three.module.js` 1.2 MB → base64 1.6 MB, 整份 HTML 3–4 MB 属正常, 不是导出失败。
- 页面若用 `<base href>` 处理资源, 内联后要一并改成 data URL; 留着 `<base>` 会让相对 fetch 走到不存在的目录。
- 内嵌快照会随场景/规划改动过期: 每次改场景或规划后重新导出, 别拿旧文件反复交付。
- 服务端现算的功能(按实时垛层的换盘、按视觉占位的补盘)离线只能复现第一遍; 交付时主动讲清, 别让他点第二次才发现垛层错。
