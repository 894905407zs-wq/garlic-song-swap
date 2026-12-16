# 第三步：音频改词与局部嫁接（仅 Suno 走 APIMART）

画面母版完成后执行本步。**原曲不重唱**：整条原歌曲保留，仅用 APIMART Suno `replaceMusic` 重唱改动句并拼回原曲；窗口外与原曲逐样本一致，最终时长 = 原片 − 删除段。

## 1. 原片 ASR

```text
PYTHON scripts/launch.py lyric_changes.py transcribe SOURCE.mp4 --language en --output RUN/audio/source.words.json
PYTHON scripts/launch.py lyric_changes.py show --source-asr RUN/audio/source.words.json
```

西语源片传 `--language es`（原语言不变，绝不翻译）。固定使用本机 faster-whisper **`medium`** 模型（`small` 在唱歌音频上易幻听）。`show` 输出带词编号的停顿行。**注意**：对长音乐剧歌曲，Whisper 常将 `Resilia` 误听为 `resilient`、将 `dark amber` 误听为 `dark and blue`、将 `allicin` 误听为 `listen`、将 `S-allylcysteine` 误听为 `SLL cysteine`、将 `20 full months` 误听为 `24 months`，务必结合 `read_file` 亲听疑似产品段落原声与核对画面字幕！

## 2. Agent 写 `changes.json`

只改以下 6 类，其余一字不动：

| 改什么 | 示例 |
|---|---|
| 被推荐产品的品牌名 | `Resilia`（4 音节）→ **`NutriSecret`**（4 音节，完美对齐） |
| **服用量（每日/每次粒数）** | `two softgels` → **`three softgels`**；`two of these` → **`three of these`**；`two every morning` → **`three every morning`**（单音节 `two` → `three`，完美对齐） |
| 冲突粒数 / 总剂量 / 供应天数 | `60 softgels` → `180 softgels`；`30-day supply` / `one-month supply` → `60-day supply` / `two-month supply`；竞品冲突毫克数 → `2,050 milligrams` / `1,200 milligrams garlic extract` / `100 milligrams ubiquinol` |
| 冲突剂型 / 容器（仅当源片非软胶囊或非袋装时） | `drops` / `dropper` / `tincture` → `softgels`；`bottle` → `pouch` |
| NutriSecret 没有的其他点名成分 | 换为我方成分之一：`Aged Garlic` / `CoQ10 Ubiquinol` / `Olive Leaf` / `Black Seed Oil` / `Vitamin K2` |
| 买一/二/三送一等赠送促销 | 删掉该短语（不换别的优惠）；整句只有赠送促销就标 `deleted: true` |

**明确不改（用户已锁定的固定规则）**：
- **陈年大蒜发酵工艺与 `S-allylcysteine` 科普机制不改**：如 `aged for 20 full months in total darkness`、`fermented the full 20 months`、`the fermentation can't be rushed`、`allicin` 转化为 `S-allylcysteine` 等通用科普机制一律保留原唱！
- **`dark amber` 与包装颜色词不改**：如 `dark amber`、`a dark pouch`、`a white pouch` 一律保留原唱！
- **常规折扣、库存紧迫感与质保期不改**：如 `limited sale running right now`、`70% off`、`30-day money-back guarantee`、`link below`、`small American company` 一律保留原唱！
- **我方已含成分、血管功效机制与故事台词不改**：`Aged Odorless Garlic`、`CoQ10 Ubiquinol`、`Olive Leaf`、`Black Seed Oil`、`Vitamin K2 (MK-7)`、动脉/血流/胆固醇机制与人物剧情台词全部原样保留。
- **故事里别品牌/非目标产品**（如 `TRT`、`growth hormone`、`protein powder` 或主角以前买过没效果的牌子）标 `product_ref: "other_product"` 原样保留（画面同步不换）。

```json
{"competitor_brand":"Resilia",
 "competitor_words":["Resilia","two softgels","two of these","60 softgels","one-month supply"],
 "style":"emotional contemporary R&B storytelling, soulful male lead vocal",
 "changes":[
  {"id":"C1","w":[1020,1030],"lyric":"I've been taking two of these every morning since I was 32",
   "revised":"I've been taking three of these every morning since I was 32","product_ref":"target"},
  {"id":"C2","w":[1840,1850],"lyric":"two softgels of Resilia every morning",
   "revised":"three softgels of NutriSecret every morning","product_ref":"target"}]}
```

- `w` 为 `show` 中首尾词编号（含）；`lyric` 填实际唱的原词（修正 ASR 误听如 `resilient` → `Resilia`）；句内有改有不改时整句写进上下文。
- 改词尽量与原句音节数对齐（`Resilia` → `NutriSecret` 4 对 4、`two` → `three` 1 对 1），便于 Suno 贴合原旋律节拍。

```text
PYTHON scripts/launch.py lyric_changes.py build --source-asr RUN/audio/source.words.json --changes RUN/audio/changes.json --output RUN/audio/lyrics-map.json
```

`build` 会校验：target 句无竞品词残留、含竞品品牌句已换为 `NutriSecret`、`other_product` 未被改动、词编号不越界重叠，并列出 `unlisted_competitor_words` 供逐条核查补漏或排除误报。

## 3. Suno 局部嫁接（APIMART）

```text
PYTHON scripts/launch.py suno_graft.py plan --lyrics-map RUN/audio/lyrics-map.json --source-asr RUN/audio/source.words.json --source-media SOURCE.mp4 --fps FPS --output RUN/audio/graft/graft-plan.json
PYTHON scripts/launch.py suno_graft.py run --plan RUN/audio/graft/graft-plan.json --output-dir RUN/audio/graft --allow-submit
PYTHON scripts/launch.py suno_graft.py select ...   # 仅当 run 报 needs_listen
PYTHON scripts/launch.py suno_graft.py assemble --plan RUN/audio/graft/graft-plan.json --ledger RUN/audio/graft/graft-ledger.json --output RUN/audio/final-song.wav --report RUN/audio/graft/graft-report.json
```

- **plan**：每个改动句一个窗口（首词前 0.2s 到末词后 0.3s，间隔 <1s 合并）；**`prompt` 与 `infill_lyrics` 只写新词**。整句删除的促销不进 Suno，记为帧对齐本地删除段。
- **超 8 分钟长片规则**：APIMART Suno `uploadTask` 存在约 8 分钟（480 秒）单段时长上限（超长音频常返回泛化的 `content_policy_violation`）。Resilia 大蒜音乐剧常见 10～20 分钟长片：先通查 `source.words.json` 确认改动区间无脏话/真违规词，再切出覆盖全部改动窗口的 `<480s` 无损 WAV 分段分别 `uploadTask` + `replaceMusic`，最后将所有通过窗口按原片时间轴样本级拼回完整全长母带（绝不借此绕过真实内容安全审查）。
- **run 与选优**：每个窗口 Suno 返回 2 条候选，两条均用本机 `medium` 听写并由当前 Agent 直接用 `read_file` 听音核验，挑改动词最全、品牌名 `NutriSecret` 与 `three` 清晰可辨的一条。仅在清楚唱出旧词（如 `Resilia` 或 `two`）时付费重提（首次 + 最多 3 次）；停在 `needs_listen` 时由 Agent 直接用 `read_file` 听两条候选后执行 `suno_graft.py select --basis "听到的内容"`，不付费盲重提。未改动词轻微含糊不算失败。
- **assemble**：用上下文互相关对齐做 0.12s 等功率交叉淡化，整段混音拼回不分轨，音量匹配 ±3 dB。句内删促销变短的窗口记录 `window_shrink`，回剪时自动对齐到镜头切点。无改动句时直接输出原曲并写 `graft-report.json`。

## 4. 登记

按 `next` 模板登记 `audio-gate-v5`（`source_asr`、`changes`、`lyrics_map`、`graft_report`、`final_audio`）。极个别实在唱不清又不愿继续付费的窗口可记入 `accepted_unclear_windows` 并如实告知用户。
