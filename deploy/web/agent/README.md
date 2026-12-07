# 小红 (Windows 工位机 agent) · 550C:8888 卡片

小红 = 跑在 Windows 工位机 `D:\zmax` 上的 Hermes agent。这套文件把它的**实测状态**
发布到 550C 服务站(`http://10.163.149.123:8888/`), 供老倪在页面上直接看, 不用问。

| 文件 | 去处 | 说明 |
|---|---|---|
| `xiaohong.json` | `/agent/xiaohong.json` | 机读状态: 主机/仓库/今日动作/发现/待办。**唯一真源** |
| `xiaohong.html` | `/agent/xiaohong.html` | 整页(读上面的 json 渲染), 自包含单文件 |
| `apply_index_tab.py` | 本地跑 | 往站点 `index.html` 注入 `🧠 小红 (Windows)` tab(幂等) |

站点根: `/home/intel/zmax_web/console`(nginx 8888)。注意 nginx 是 `try_files $uri /index.html`,
**不存在的路径也回 200 + 首页 HTML** ⇒ 验收必须看 `content_type` 与 `size_download`,
不能只看 200。扩展名不能省: `/agent/xiaohong` 会掉到首页兜底, 要用 `/agent/xiaohong.html`。

## 更新一次

```bash
# 1) 改本目录的 xiaohong.json (updated 字段记得动)
# 2) 两台文件推上去
scp xiaohong.json xiaohong.html intel@10.163.149.123:/home/intel/zmax_web/console/agent/
# 3) 首次/重建站点才需要打 tab
scp intel@10.163.149.123:/home/intel/zmax_web/console/index.html /tmp/index.html
scp /tmp/index.html intel@10.163.149.123:/home/intel/zmax_web/console/index.html.bak-$(date +%Y%m%d_%H%M)
python deploy/web/agent/apply_index_tab.py --src /tmp/index.html --out /tmp/index_new.html
scp /tmp/index_new.html intel@10.163.149.123:/home/intel/zmax_web/console/index.html
```

验收三条(在 Windows 上跑):
```bash
curl -s -o NUL -w '%{http_code} %{content_type} %{size_download}\n' http://10.163.149.123:8888/agent/xiaohong.json  # 200 application/json ~3.4KB
curl -s -o NUL -w '%{http_code} %{content_type} %{size_download}\n' http://10.163.149.123:8888/agent/xiaohong.html # 200 text/html ~5.7KB
curl -s http://10.163.149.123:8888/ | grep -c 'data-tab="xh"'                                                       # 1
```

首次发布: 2026-12-07 20:01 · 站点 index.html 备份 `index.html.bak-20261207_xiaohong`。
