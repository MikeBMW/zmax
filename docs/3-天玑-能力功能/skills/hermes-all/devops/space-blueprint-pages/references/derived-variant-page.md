# 从复合三视图页拆出单独变体页

适用: 页面已有多种颜色/型号变体(如 `/space/modred` 里绿/红/黄拉环)，用户要求把其中一种单独拉成独立三视图页(如 `/space/modyellow`)。

## 做法：派生父模板，不复制第二份几何/绘制代码
- 在父模块 `space_mod_page.py` 里 `YELLOW_HTML = MOD_HTML.replace(...)`，所有尺寸常量(`S`/`HS`)、四视图 `drawFront/drawTop/drawSide/drawIso`、颜色仍只有父模块一份；改父页自动同步。
- CSS 只注入覆盖规则(插在 `</style>` 前)：
  ```css
  body.yellowonly .wrap.gwrap, body.yellowonly .wrap.rwrap, body.yellowonly .sec.rsec{display:none}
  body.yellowonly .sec.ysec{display:block}
  body.yellowonly .wrap.ywrap{display:grid;height:calc(100vh - 110px);min-height:520px}
  ```
  父页的 `.sec.ysec`/`.wrap.ywrap` 默认是 `display:none`，必须显式覆盖显示；单独页只有一个 wrap，高度用整屏(`calc(100vh - …)`)，不要沿用两段页的半屏高度。
- JS 增加模式布尔(沿用 `ONLY_RED` 风格)：
  ```js
  const ONLY_YELLOW = /modyellow/.test(location.pathname) || Q.get('only')==='yellow';
  if(ONLY_YELLOW){ document.body.classList.add('yellowonly'); }
  ```
  并同步复制按钮的行清单：`const rows=(ONLY_YELLOW?[['yFr','ySd','yTp','yIs']]:(ONLY_RED?…:…)).map(...)`；否则“复制整图”会拿隐藏的绿/红画布。
- `.replace()` 同时改 `title`、`<h1>` 与不适用的说明文案(如把“红/黄拉环顶面平齐”改成“黄拉环顶面与本体上表面平齐”)。

## 路由、JSON 与清单
- `space_server.py` 加页面别名（`/space/modyellow`、`.html`、`/space/mod/yellow`）返回 `YELLOW_HTML`；JSON 路由返回 `dict(SPEC)` 并覆盖 `variant`、`ring_h_mm`。
- `space_index_page.ITEMS` 顶部置顶 `★` 条目；新页/JSON 200 并在 `space_resource_scan.py` 0 告警。
- 验收: 浏览器打开后只有目标变体四个面板可见、无裁切；`/space/modred` 原页仍显示红+黄两段且未受影响。
