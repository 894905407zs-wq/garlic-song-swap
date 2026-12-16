# 音乐剧-resilia大蒜换NutriSecret大蒜（Antigravity 插件）

把英语或西语的竞品陈年无味大蒜软胶囊音乐剧广告（如 Resilia Aged Odorless Garlic）换成 **NutriSecret® Aged Odorless Garlic（180 Softgels，60-Day Supply，每份 3 粒含 2,150 mg 四合一活性复合物 + 180 mcg 维生素 K2 MK-7）** 成片。识别、看片、写五段式提示词由 Antigravity Agent 原生完成（零外部 Gemini 调用），视频生成走 100x `100x-minimax-h3`（`standard` / `768P` / `9:16`），改词嫁接走 APIMART Suno，并内置像素级原样补改词字幕与单页三栏同步对比看板。

完整流程见 [SKILL.md](skills/garlic-song-swap/SKILL.md)。

## 一键安装

需要先装好 Antigravity 和 Git。在终端运行下面一条命令即可安装（无需重启）：

macOS / Linux：

```bash
git clone https://github.com/894905407zs-wq/garlic-song-swap.git ~/.gemini/config/plugins/garlic-song-swap
```

Windows（PowerShell）：

```powershell
git clone https://github.com/894905407zs-wq/garlic-song-swap.git "$env:USERPROFILE\.gemini\config\plugins\garlic-song-swap"
```

安装后可在 Antigravity 的 Customizations 页面看到 **音乐剧-resilia大蒜换NutriSecret大蒜**，在对话中直接说“用 音乐剧-resilia大蒜换NutriSecret大蒜 处理这条原片”即可调用。

## 更新与卸载

更新到最新版：

```bash
git -C ~/.gemini/config/plugins/garlic-song-swap pull
```

卸载：在 Antigravity 的 Customizations 页面卸载，或直接删除 `~/.gemini/config/plugins/garlic-song-swap` 文件夹。

## 内置参考图与资产（随仓库完整附带，开箱即用）

仓库已完整内置所有产品参考图、竞品检测锚点与字体（位于 `skills/garlic-song-swap/assets/`，并由 `assets/manifest.json` SHA256 校验保护）：

| 资产路径 | 用途 |
|---|---|
| `assets/product/pouch-views.png` | 无手正面 + 背面高清拼接参考图（180 粒深红棕配米白自立袋） |
| `assets/product/pouch-hand-scale.png` | 实拍真手持袋正反面比例参考图 |
| `assets/product/softgels-hand.png` | 掌心半透明宝石红色椭球软胶囊外观与大小参考图（目标粒数按每份 3 粒生成） |
| `assets/nutrisecret-product-detail-page.png` | 手机屏幕下单详情页参考图 |
| `assets/nutrisecret-formula.png` | 产品成分表参考图 |
| `assets/detection/resilia-anchor.png`、`assets/competitors/resilia-pouch-source.jpg` | Resilia 大蒜竞品袋检测锚点（仅用于识别与残留质检，绝不送入生成） |
| `assets/fonts/Anton-Regular.ttf`、`assets/fonts/LiberationSans-Bold.ttf` | 字幕像素拟合、烧时间码与审计字体 |
| `assets/product-profile.json`、`assets/manifest.json` | 产品规则与资产完整性清单 |

## 首次使用前准备

安装命令放好了全部技能代码与内置参考图。首次跑片前在本机初始化运行环境（密钥、虚拟环境与模型缓存不随仓库分发）：

| 需要什么 | 用途 | 怎么准备 |
|---|---|---|
| Python 3.10 或更新 | 运行脚本 | 运行一次 `python3 scripts/bootstrap.py`，自动建私有 `.venv` 并准备依赖、FFmpeg 与 Whisper 模型 |
| Node.js | 100x 客户端 | 自行安装 |
| 100x MCP 插件和账号 | 视频生成（付费） | 按 [kezd088/100x-mcp](https://github.com/kezd088/100x-mcp) 安装并登录（默认 `~/.codex/plugin-sources/100x-mcp`，或设 `X100_PLUGIN`） |
| APIMART 密钥 | Suno 改词嫁接（付费） | 运行 `scripts/credentials.py set apimart` 存入系统钥匙串 |

初始化命令（在 `skills/garlic-song-swap` 目录下运行）：

macOS / Linux：

```bash
python3 scripts/bootstrap.py --non-interactive --skip-credentials
python3 scripts/credentials.py set apimart
.venv/bin/python scripts/launch.py workflow.py doctor
```

Windows（PowerShell）：

```powershell
py -3 scripts\bootstrap.py --non-interactive --skip-credentials
py -3 scripts\credentials.py set apimart
.venv\Scripts\python.exe scripts\launch.py workflow.py doctor
```

详见 [portable-setup.md](skills/garlic-song-swap/references/portable-setup.md)、[api-and-credentials.md](skills/garlic-song-swap/references/api-and-credentials.md) 与 [THIRD_PARTY_NOTICES.md](skills/garlic-song-swap/THIRD_PARTY_NOTICES.md)。
