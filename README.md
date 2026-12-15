# Raylion TikTok 数据看板（密码访问）

页面：`docs/index.html`（GitHub Pages）。内容用 AES-256-GCM 加密（PBKDF2-SHA256 150k），不同密码打开不同版本：内部版（全部品牌，含消耗和余额）和三个客户版（单品牌，不含任何金额）。

- `build.py`：读取 `raw/`（不提交）里的数据，生成加密后的 `docs/index.html`。密码只通过环境变量传入，不进仓库。
- `state/posts.json`：合同期内见过的视频（公开信息），让发布进度不受 TikTok 60 天数据窗口限制。
- 数据由定时任务每小时更新并提交。
