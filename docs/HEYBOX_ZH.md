# 小黑盒工坊小程序：乌托邦整合包 Wiki（操作说明）

## 产品定位

- **名称建议**：`乌托邦整合包Wiki`（已写入 `heybox-miniprogram/package.json#heybox.name`，请在开放平台同步改掉「我的小程序」展示名——以版本资料为准）。
- **形态**：超级全面的**离线信息检索 / Wiki 浏览**（分类入口 + 全文搜索 + 任务长文详情 + 物品交叉跳转）。
- **不做**：小程序内 AI Agent / 对话问答（平台生产环境页面 `connect-src 'none'`，业务请求受限；本项目刻意不做聊天）。

## 官方开发链路（摘要）

文档：https://docs.xiaoheihe.cn/hb_sdk/

1. Node.js ≥ 22.20  
2. `npx @heybox/hb-sdk@latest create …` 或本仓库已脚手架好的 `heybox-miniprogram/`  
3. `hb-sdk login` → `hb-sdk remote bind <miniProgramId>`  
4. `hb-sdk dev` 浏览器 Mock → 真机扫码验收  
5. `hb-sdk remote deploy` 构建上传提审；审核通过后可自动/手动发布  

关键约束：

- 展示名 / 图标 200×200 / 封面 / `category` / `platforms` 写在 `package.json#heybox`
- Web 产物预算约 **100 MiB** 量级（图片计入预算）；知识 JSON 需控制体积
- **正式包禁止页面直连外网** → 知识必须打进 `public/data/`

## 你的开放平台信息

| 项 | 值 |
|----|-----|
| 控制台 | https://open.xiaoheihe.cn |
| 当前名称 | 我的小程序（未发布）→ 请用新版本资料改为 **乌托邦整合包Wiki** |
| mini_program_id | `01a226a1-6a0c-75c9-888b-ca3c01438dab` |
| 所有者 | zhk_567 |

## 本地步骤（PowerShell）

> 平台 CSP 为 `connect-src 'none'`，**禁止任何 fetch**（包括本地 JSON）。  
> 导出后 Vite 会把 `src/data` **内联进 HTML**（`window.__PACKLORE_DATA__`），不要再用 `./data/*.json` 去请求。

```powershell
# 1) 导出整合包知识到小程序 src/data
Set-Location -LiteralPath "F:\commercial\杂\packlore"
$env:PACKLORE_PACK_ROOT = "E:\游戏\MC\.minecraft\instances\乌托邦探险之旅-3.5.2\.minecraft"
python ingest\export_heybox.py

# 2) 安装并绑定
Set-Location -LiteralPath "F:\commercial\杂\packlore\heybox-miniprogram"
npm install
npx hb-sdk login
npx hb-sdk remote bind 01a226a1-6a0c-75c9-888b-ca3c01438dab

# 3) 本地调试（需登录+绑定）——请打开调试台地址，不要只开 5173
npm run dev
# 调试台：http://127.0.0.1:5174/?mini_url=http://127.0.0.1:5173/
```

### 白名单内测

开放平台 → 该小程序 → **内测白名单** → 输入 heybox ID → 添加。  
成员可在审核/未发布阶段扫码体验（你账号已是所有者）。

### 提交新版本

1. 确认 `package.json` 的 `version` 为合法 SemVer（如 `0.1.0`）  
2. 确认 `heybox.name` / `icon` / `coverImages` / `category: tool`  
3. 执行：

```powershell
npm run deploy -- --release-note "离线Wiki：任务分组、搜索、物品交叉引用、KubeJS说明"
```

或在 `hb-sdk dev` 调试台右上角「上传发布」。  
审核通过后，若未勾选自动发布，再在控制台或 `hb-sdk remote release <version>` 发布。

## 导出了什么数据

`python ingest/export_heybox.py` → `heybox-miniprogram/src/data/`（Vite 内联；也可 `--also-public`）：

| 文件 | 内容 |
|------|------|
| `meta.json` | 统计 + `icons` / `icons_missing_hidden` |
| `wiki_entries.json` | 全量词条（含无图标条目，供深链） |
| `wiki_browse.json` / `wiki_search.json` | 浏览与搜索（已剔除无真实图标条目） |
| `wiki_icons.json` | 物品贴图 base64 |
| `missing_icons.json` | 剔除清单（id / title / reason / timestamp） |

仅补图标（可断点续跑）：`python ingest/rebuild_heybox_icons.py`（或 `ingest/patch_wiki_pix.py`）。

将已有平面方块图标补渲为等距 3D（可断点续跑，不重跑全量）：`python ingest/upgrade_heybox_iso_icons.py`。  
抽查单 id：`python ingest/upgrade_heybox_iso_icons.py --only betternether:nether_ruby_block --only minecraft:diamond_block`。

### 无图标条目策略

- 尽量解析 jar 贴图、模型 `layer0`/`particle`、变体父材料回退（如 `acacia_planks_attic_roof` → 金合欢木板贴图）。
- 仍失败：从首页 / 浏览 / 普通搜索隐藏；`wiki_entries` 保留，`#/e/<kind>/<id>` 深链可用；精确 id 搜索仍可命中。
- 记录见 `docs/MISSING_ICONS.md` 与本机 `data/wiki/missing_icons.json`。

**注意**：导出内容含整合包文案，默认 **gitignore 不提交** `src/data` / `public/data` 大文件；公开 GitHub 的 PackLore 仓库请勿上传整包版权资产。小程序提审包是你本机构建产物，与开源仓库分离。

## 局限

- 无实时游戏状态、无 JEI 全量动态配方图（可后续再扩导出）  
- 无 AI 总结；答案即原文检索  
- 正式环境不能 `fetch` 你的私人 CDN（除非申请并获批 `network` 权限与域名）  
- 包体过大时需砍 lang/配方，优先保留任务 Wiki  

## 与 PackLore 桌面版关系

- 桌面：`python -m app.main` 可选用 LLM RAG  
- 小黑盒：仅 Wiki 浏览 + 搜索  
- 抽取管道共用 `ingest/`
