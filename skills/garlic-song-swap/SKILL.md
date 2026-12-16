---
name: 音乐剧-resilia大蒜换NutriSecret大蒜
description: "音乐剧-resilia大蒜换NutriSecret大蒜（原 garlic-song-swap，Antigravity 原生零 Gemini 版）：把英语或西语的竞品陈年无味大蒜软胶囊音乐剧广告（如 Resilia Aged Odorless Garlic）换成 NutriSecret® Aged Odorless Garlic（180 Softgels，60-Day Supply，每份 3 粒含 2,050 mg 四合一活性复合物 + 180 mcg 维生素 K2 MK-7）成片。所有视觉与音频识别/审片步骤均由当前 Antigravity Agent 直接用 read_file 看视频/帧板与听音轨执行（零外部 Gemini/Flash/Aiberm）；非整数帧率或 VFR 原片在 init 时静默无损音轨转为严格 30fps CFR 后一并全量执行；每段原片去字幕作参考，agent 写五段式提示词，视频生成固定只走 100x 渠道 `100x-minimax-h3`（`standard` / `768P` / `9:16`），禁用外部 APIMART 视频生成，有穿帮只重做那一个镜头；纯掌心/指尖 2 粒软胶囊且无竞品袋/无品牌字的特写镜头直接保留原片，其余需要换画面的软胶囊/倒粒镜头统一换成 3 粒半透明宝石红色软胶囊；原曲不重唱，仅 Suno replaceMusic 走 APIMART 只把品牌名（Resilia → NutriSecret）、服用量（two softgels / two of these → three softgels / three of these）、冲突粒数/总剂量/供应天数、冲突剂型与非我方成分句嫁接回原曲（20 个月发酵工艺与 S-allylcysteine 科普机制、dark amber、包装颜色词、常规折扣与质保期不改）；原时间轴回剪，生成段与保留镜头均按原片字体/字号/黑描边/逐词彩色高亮/固定基线像素级重画改词字幕，漂浮水印盖 NUTRISECRET；每批任务终审后必须交付单页三栏 Range HTTP 批量审片看板（`compare_board.py --runs ... --serve`，无首页跳转，左侧批量视频导览 + 顶部实时词级改词对照条 + 右侧跟随播放自动跳转与逐段意见输入框 + 一键复制全部意见）。触发词：音乐剧-resilia大蒜换NutriSecret大蒜、garlic-song-swap、Resilia 大蒜换 NutriSecret、大蒜音乐剧换品、陈年大蒜换品。"
metadata:
  version: "1.1.0"
---

# 音乐剧-resilia大蒜换NutriSecret大蒜（Antigravity 原生版）

全链路：**原片（非整数帧静默无损转 30fps CFR）→ 原生识别竞品包装与成分画面 → 100x MiniMax H3 换画面 → APIMART Suno 改词嫁接回原曲 → 原时间轴回剪（补字幕 + 改冲突字幕 + 漂浮水印盖 NUTRISECRET）→ 看听接缝终审 → 交付。**

## 运行入口

- 插件根目录：`$SKILL = $HOME/.gemini/config/plugins/garlic-song-swap/skills/garlic-song-swap`
- 所有生产脚本统一通过隔离 Python 与 `launch.py` 调用：`"$SKILL/.venv/bin/python" "$SKILL/scripts/launch.py" SCRIPT.py 参数…`
- **默认零外部 Gemini / Flash / Aiberm 模式**（`scripts/agent_native.py` 默认开启）：所有原需外部多模态模型的步骤均由当前 Antigravity Agent 直接用 `read_file` 看视频/帧板与听音轨完成：
  1. **时间码竞品识别**（`gemini_detect.py`）：生成 1 秒/格烧码扫看帧板与 `timecoded.mp4`，Agent 亲自看完后写候选 JSON 并 `--import-candidates` 导入绑定。
  2. **成分画面识别**（`ingredient_detect.py`）：Agent 看帧板/原片列出非我方成分画面，用 `--import-findings` 导入并自动对照我方 5 种核心成分（大蒜提取物、橄榄叶、黑种草籽油、还原型辅酶 Q10 Ubiquinol、维生素 K2 MK-7，含大蒜发酵与 S-allylcysteine 通用科普画面）过滤。
  3. **单段画面事实提取**（`analyze_video_gemini.py --stage reverse`）：**第一遍扫片与帧级锁边用帧板；锁边拆子段后，用 `--prepare-native` 输出片段与参考图路径，Agent 必须直接用 `read_file` 原生观看每个子段的完整原片视频 `clip.mp4`**（不靠拼图帧板盲猜动态、光影与细节），看清后写出 `shots[]` 事实 JSON 并 `--import-facts` 绑定缓存；生成后审片同样用 `read_file` 原生观看成片 MP4。
  4. **漂浮水印复核与音频选优**：水印优先走扫描检测，由 Agent 用 `read_file` 查看放大图确认；音频选优与终审由 Agent 直接 `read_file` 听 WAV/MP4 并配合本机 Whisper `medium` 双重核验。

## 执行步骤

1. 先读 [执行入口](references/production-workflow.md) 和 [固定资产](references/fixed-assets.md)。每条原片一个独立 run；已有 run 先查 `next`，**只按 `production-run.json` 决定下一步**。
2. 按固定顺序推进，到哪步读哪份文档：

| 步骤 | 做什么 | 交给下一步 |
|---|---|---|
| 1. [识别](references/source-product-detection.md) | `init`（非整数帧/VFR 静默无损转 30fps CFR）→ 烧码 → Agent 看 1 秒扫看帧板与烧码视频做竞品召回（`--import-candidates`）+ 成分识别（`--import-findings`）→ 局部外扩复核、逐帧锁边 | 锁定的替换区间 |
| 2. [换画面](references/visual-replacement.md) | 按切镜拆子段 → 去字幕参考片（≤19 MB）→ Agent 用 `read_file` 看片写画面事实（`--import-facts`）→ 按 [产品与动作](references/product-rules.md) 出骨架写五段式 → 100x `100x-minimax-h3`（`standard`/`768P`）生成 → 切点对齐 → 看帧板/成片只找穿帮 → 穿帮只重做那一镜 → `visual-review.json` → 渲染母版 | 视觉母版 |
| 3. [改词嫁接](references/audio-workflow.md) | 原片 `medium` 听写 → agent 写 `changes.json` → `lyric_changes.py build` → `suno_graft.py` plan/run/assemble（>8 分钟长片确认无违规词后切 `<8min` 无损段上传再回拼全长母带） | 原时间轴嫁接音频 |
| 4. [回剪](references/hard-recut.md) | 母版沿用原时间轴，只剪删除段，混入嫁接音频，生成段按原片字幕时间轴重画字幕，保留镜头冲突字幕改词，漂浮水印盖 `NUTRISECRET` | 成片 |
| 5. [交付](references/production-workflow.md) | Agent 直接看听全部编辑接缝与改词句（配合 `medium` 听写核验），写 `final-check-v3`，`deliver`，**必跑** `compare_board.py --runs ... --serve` 起单页三栏批量审片看板 | 最终 MP4 + 单页三栏审片看板 |

## 核心验收标准

- **非整数帧率 / VFR 自动规范化**：遇到 `29.97fps`、`23.976fps` 或 VFR 原片不再阻塞询问——`production_orchestrator.py init` 自动静默以无损音轨（`-c:a copy` / 无损 `alac`）转为严格 `30fps` CFR（`RUN/normalized-source-cfr30.mp4`）后一并全量执行。整数 CFR（如 `24fps`）直接沿用原帧率。
- **识别**：只用包内固定锚点图（Resilia Aged Odorless Garlic 自立袋）与规则；**纯掌心/指尖托着 2 粒软胶囊且画面无竞品袋/无品牌字/无滴管的特写镜头直接原片保留**；手机商品页**整镜头重新生成**，不贴屏；故事里别品牌产品（如 TRT/蛋白粉等）不换、唱词不改；替换区间对齐镜头切点；烧码副本只供检测，其余一律用无时间码原片。
- **产品形态与动作**：严格按 [产品与动作](references/product-rules.md)（竞品袋/瓶换 **1 袋 NutriSecret 红棕/砖红配米白正面自立拉链袋**；所有进入换画面的软胶囊/倒粒/袋前摆粒镜头统一改为 **3 粒半透明宝石红色椭圆形软胶囊**，挂 `softgels-hand.png`；**画面里不撕袋**；袋子正面朝镜头，不给背面成分表特写；画面只有 1 袋产品，多袋陈列只放 1 袋；不写勺子/滴管/厘米数/"与原袋大小一致"）。自封袋默认给无手正反图（`pouch-views.png`）+ 手持比例图（`pouch-hand-scale.png`）两张；纯无手桌面静物袋若引出多余手可改单给 `pouch_views_only`。
- **视频生成**：**固定只走 100x 渠道**（`--channel x100`，默认 **`100x-minimax-h3`** / **`standard`** / **`768P`** / `9:16` / `reference` 模式；单段参考视频 ≤19 MB；4～15 整数秒；**禁用外部 APIMART 视频生成**）。参考视频保留竞品不抹，只上传实拍产品图；五段式必须按 `prompt_skeleton.py` 骨架写完整，**每个有自封袋或软胶囊的镜头必写「大小参照：」**（先比人脸再比最近实际物件，禁止拿竞品做参照）。每段一次付费生成；穿帮只重做那一镜再接回，同一处最多 3 次；道具旧品牌字用 `brand_text_fix.py` 改字。
- **只找穿帮**：只拦明显比例失调、背面/侧面当正面、Resilia 竞品残留、手凭空出现、袋子飘在空中或画面撕袋、双面拼图被照搬成两袋等硬伤；比例差不多、自然透视、小字轻微乱码不算瑕疵。修不掉的如实记进 `known_defects`。
- **改词与 Suno 嫁接**：
  - **必改**：
    - 品牌名：`Resilia`（4 音节）→ **`NutriSecret`**（4 音节，完美对齐）；
    - **服用量**：`two softgels` / `two of these` / `two every morning` → **`three softgels`** / **`three of these`** / **`three every morning`**（单音节 `two` → `three` 完美对拍）；
    - **冲突粒数 / 总剂量 / 供应天数**：如 `60 softgels` → `180 softgels`、`30-day / one-month supply` → `60-day / two-month supply`、竞品冲突毫克数 → `2,050 milligrams` / `1,200 milligrams garlic extract` / `100 milligrams ubiquinol`；
    - 非软胶囊/非袋装时的形态与用法词（如 `drops`/`bottle` → `softgels`/`pouch`）；
    - NutriSecret 不含的**其他**点名成分；
    - 买 X 送 Y 等赠送促销（直接删掉）。
  - **不改（用户已锁定的固定规则）**：
    - **发酵工艺与 `S-allylcysteine` 科普机制不改**：如 `aged for 20 full months in total darkness`、`fermentation`、`allicin` 转化为 `S-allylcysteine` 等通用科普机制一律保留原唱；
    - **`dark amber` 与包装颜色词不改**：如 `dark amber`、`dark pouch`、`white pouch`、`red pouch` 一律保留原唱；
    - **常规折扣与质保期不改**：如 `limited sale`、`70% off`、`30-day money-back guarantee`、`link below` 一律保留原唱；
    - 我方已含成分（`Aged Odorless Garlic`、`CoQ10 Ubiquinol`、`Olive Leaf`、`Black Seed Oil`、`Vitamin K2 MK-7`）、血管功效机制与故事台词全部原样保留；保持原语言不翻译。
  - **只有 Suno 唱词嫁接走 APIMART**，只重唱改动句（prompt 与 infill_lyrics 只写新词），整段混音拼回不分轨；2 条候选都听写并用 `read_file` 核听选优，品牌名 `NutriSecret` 与 `three` 必须清晰可辨；仅清楚唱旧词时重提（首次 + 最多 3 次），未改动词含糊不重提。
- **回剪与像素级原样补字幕**：原时间轴只剪删除段不变速；生成段（`caption_render.py`）与保留镜头改词（`caption_fix.py`）均自动像素级识别并拟合原片字幕样式——同时支持①**黑描边 + 逐词彩色高亮型**（如 TikTok/CapCut 窄粗体大写 `Anton 49px` + 4px 纯黑描边 + 青色 `#3ADDEE` 逐词高亮，按像素 IoU 自动匹配字体/字号/描边厚度/全大写/逐帧高亮词索引并无损映射到改词新词）、②**黑描边固定基线型**（如 `Helvetica Neue Medium 24px` + 2px 纯黑描边 + 柔影，自动救回亮背景与 ASR 漏听词并保留引号/连字符/百分号）、③**卡拉 OK 圆角色块高亮型**；全片锁死统一居中与基线、按 `lyrics-map.json` 用改词后的新词补字幕（如 `TWO SOFT GELS` → `THREE SOFT GELS`、`OF RESILIA` → `OF NUTRISECRET`）；若原片带漂浮水印则盖白色 `NUTRISECRET`（无水印原片跳过盖印），袋面印刷不算水印。
- **单页三栏批量审片看板必交付（每批必出，禁止首页跳转）**：凡单条或批量任务完成终审交付，**必须**启动 `scripts/compare_board.py --runs RUN1 RUN2 ... --serve --port <空闲端口>`（单条用 `--run RUN --serve`）产出统一单页三栏 Range HTTP 对比看板——**左侧栏**批量视频竖排无刷新切换、**顶部中栏**随播放与跳转实时展示当前段/Suno 改词窗词级改词对照（无需滑动页面）、**中部主区**双播帧同步与「仅连播替换段」、**右侧栏**替换段与纯改词窗随播放自动跳转高亮并内置逐段意见输入框（持久化至 `localStorage` 与 `board_feedback.json`）及「一键复制全部修改意见」。

## 并行、复用与故障原则

- **服务分工**：视觉/音频分析与审片 = 当前 Antigravity 原生看听（零外部 Gemini/Flash/Aiberm）；视频生成 = **仅 100x**；唱词嫁接 = **仅 APIMART Suno**。见 [API与凭据](references/api-and-credentials.md)。首次上传与付费需用户授权，已授权范围不反复询问。
- **并发隔离**：按本机 CPU 预算并发独立推进（为系统预留约 4 核），每条独立推进、独立重试与交付，单条异常不阻塞其余。
- **幂等与诚实汇报**：成功产物未变直接复用；远端已建任务只恢复查询/下载；POST 结果不明严禁盲目重复付费；接口错误、余额与权限问题如实报告；修改已完成阶段用该条 `resume`，不重建其他视频任务。
