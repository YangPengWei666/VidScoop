# VidScoop — AI 短视频导演组：技能包 + 拉片工具

[![CI](https://github.com/YangPengWei666/VidScoop/actions/workflows/ci.yml/badge.svg)](https://github.com/YangPengWei666/VidScoop/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

> 一套在真实频道上跑出来的 AI 短视频制作流程：导演组技能（给 Agent 用）+ 本地拉片/质检 CLI（给人和脚本用）。
> Local-first video storyboard & QC CLI (not a downloader) + an AI short-video director's crew of agent skills. English: [README.en.md](README.en.md)

![Storyboard example](docs/example/storyboard.png)

*上图：`vidscoop analyze` 对合成示例片的输出（6 镜、平均 2.0s/镜、30 cuts/min），完整示例见 [docs/example](docs/example/README.md)。*

**v0.2 新增**（v0.1 的浏览器扩展+视频转笔记保留，见下文）：

## 1. 拉片工具（本地、零 API key）

需要系统装好 ffmpeg / ffprobe（`vidscoop doctor` 可自检）。

```bash
pip install .            # PyPI 发布后可用 uvx vidscoop / pipx install vidscoop
vidscoop doctor
vidscoop analyze 参考片.mp4 -o teardown/ --srt 参考片.srt
vidscoop check 成片.mp4 --srt 成片.srt
```

- `analyze`：自动切镜、每镜关键帧（`--frames-per-shot 3` 出首/中/尾三帧）、台词按镜头对齐、节奏指标（平均镜长、cuts/min、最长镜），导出故事板 `report.html`、给笔记的 `report.md`、给 Agent/脚本读的 `shots.json` / `shots.csv`
- `check`：发布前质检——响度 LUFS/真峰值、长静默、黑帧、冻结帧、字幕闪现/重叠/语速/超长行（安全区粗检）、画幅；不合格退出码为 1，可进 CI

示例输出：

```text
$ vidscoop analyze demo.mp4 -o teardown/ --srt demo.srt
6 shots, avg 2.0s/shot, 30.0 cuts/min -> teardown/report.html
$ vidscoop check demo.mp4 --srt demo.srt
loudness: -22.75 LUFS, true peak -18.67 dBTP
  FAIL loudness -22.75 LUFS, target -14.0±2
NOT READY
```

### SRT 字幕（`--srt`）

**支持的格式**

- UTF-8 文件（可带 BOM），换行符支持 LF、CRLF 和 CR。序号可省略、重复或乱序；字幕之间可有多个空行，也可不留空行。
- 时间行示例：`100:02:03,004 --> 100:02:04.500`。使用 ASCII 数字：小时 1–9 位，分和秒各两位（`00`–`59`），毫秒固定三位，前面用逗号或小数点。`-->` 两侧的空格可省略。

**解析与质检保证**

- `parse_srt(text: str)` 对相同字符串始终返回相同结果，不因格式错误抛异常。每个有效时间行生成一条字幕，按文件顺序返回；没有有效时间行则返回 `[]`。
- 起止时间均为有限、非负的秒数。保留空字幕、重叠、倒序以及时长为零或负数的字幕，不自动排序或调整时间。
- 正文逐行去掉首尾空白，再用一个空格连接。保留行内空格、数字、普通箭头、HTML 标签、中文和 emoji。配对的代理码元合并为对应字符，孤立的替换为 `U+FFFD`；NUL 保留并在 JSON 中转义。
- `check` 按解析后的文件顺序从 1 编号，不使用原序号。结束时间不晚于开始时间报 `bad_duration`，开始时间早于上一条的开始时间报 `out_of_order`。只要与文件中排在它前面的任一条字幕有重叠，就报一次 `overlap`；仅首尾相接不算重叠。
- `analyze` 按字幕中点归入一个镜头，镜内保留文件顺序。中点恰在切点时归后一个镜头，最后一个镜头包含终点；中点落在镜头范围外或间隙内则不分配。

**已知限制**

- CLI 不猜测编码；非 UTF-8 文件可能在解析前就解码失败。只有完整匹配的时间行才会开启新字幕，不支持行尾附加定位参数。无效时间行在正文中按文字保留，在字幕外忽略。
- 空行结束当前字幕。若两条字幕间没有空行，下一条时间行正上方的纯数字行会被当作序号。要保留 `42` 这样的纯数字台词，请在其后留一个空行。
- 不还原原始排版，也不渲染标签；语速和行宽检查使用合并后的文本，标签也计入统计。
### `check`：平台预设

用可选参数 `--platform` 指定目标画幅和最低分辨率。它可以和响度预设 `--preset` 一起使用：

```bash
vidscoop check 成片.mp4 --platform vertical --preset broadcast --srt 成片.srt
```

| `--platform` | 宽高比 | 最低分辨率（宽 × 高，像素） |
|---|---|---|
| `vertical` | 9:16 | 720x1280 |
| `horizontal` | 16:9 | 1280x720 |
| `square` | 1:1 | 1080x1080 |

宽高比偏离目标超过 ±2% 时质检失败（`FAIL`）；宽或高低于最低值只会触发警告（`WARN`）。
`vertical` 还会收紧字幕行宽限制。检查使用编码宽高，不考虑播放时的旋转元数据。
### 批量质检一季视频

```bash
vidscoop check-batch episodes/
vidscoop check-batch episodes/ --recursive --pattern 'episode-*.mp4' --preset streaming --json
```

默认只检查指定目录下的 `*.mp4`，使用 `web` 响度预设。加 `--recursive` 可检查子目录。
命令会跳过名称以 `.` 开头的文件和目录，同一文件只检查一次。若 `episode-01.mp4` 旁有
`episode-01.srt`，会自动检查字幕；没有字幕文件也能质检。

表格最多显示 20 行，超出时优先显示质检不合格（`FAIL`）和处理出错（`ERROR`）的文件。
损坏的文件或匹配到的非视频文件记为 `ERROR`，其余文件继续检查。汇总统计覆盖整个批次，
`--json` 输出所有文件的结果。警告不计入问题数，也不影响通过。

退出码：`0` 表示至少匹配一个文件且全部通过；`1` 表示有 `FAIL`、`ERROR` 或未匹配到文件；
`2` 表示命令参数有误或目录无效。
### 单图故事板（可选）

```bash
vidscoop analyze demo.mp4 -o teardown/ --contact-sheet
```

除常规报告外，这条命令还会生成 `teardown/contact-sheet.jpg`。网格按时间顺序排列每个镜头提取的第一张关键帧，并标注镜号和镜头起始时间（如 `#3 00:04.00`）。每格 320×320 像素，画面等比缩放，空白处补黑。6 个镜头排成 3 列 2 行（960×640 像素）。

网格最多 6 列、16 行，只收录前 96 个有关键帧的镜头。超出时会提示截断，常规报告仍包含全部镜头。如果 ffmpeg 缺少 `drawtext` 或可用字体，工具会导出无标签的网格并给出警告。使用 `--json` 时，`contact_sheet` 返回图片路径；未请求或导出失败时为 `null`，导出失败的原因见 `warnings`。

## 2. 导演组技能包（Agent Skills）

`skills/` 下 7 个技能，兼容 Claude Code / Codex 等支持 SKILL.md 的 Agent：

| 技能 | 干什么 |
|---|---|
| ai-video-director | 总导演：锁简报、分阶段、验收门禁 |
| ai-video-scriptwriter | 选题变节拍表剧本 |
| ai-video-storyboard | 节拍表变分镜表 |
| ai-video-art-director | 风格锚点、角色/场景锁定 |
| video-deconstruction | 参考片逐镜拆解+反推提示词 |
| series-pipeline | 连载系列流水线（固定主持/格式/节奏） |
| episode-qa | 发布前质检门禁 |

安装：`npx skills add YangPengWei666/VidScoop`（或手动把 `skills/` 拷进你的 Agent 技能目录；只装一个加 `--skill <name>`）。

这套流程来自真实生产：一档英文中国民间故事连载、一档中文情感文案连载、一个 AI 短剧学习账号。原则就三条：先小样后批量、出错先诊断再修、交片前自己完整看一遍。

## FAQ

- **切镜漏检/误检？** `--threshold` 调低出更多镜（0.2-0.3），调高更少。等亮度硬切是已知局限。
- **没有字幕文件？** `--srt` 可选，不带也能切镜出故事板；台词对齐需要 srt。
- **check 退出码 1 是崩了吗？** 不是，是质检不合格，FAIL 行写了原因；WARN 不拦发布。
- **要 API key 吗？** CLI 不要，纯本地 ffmpeg。v0.1 转笔记功能需要自备 key，见下文。

路线图见 [ROADMAP.md](ROADMAP.md)，变更记录见 [CHANGELOG.md](CHANGELOG.md)。

---

# VidScoop（视频捞取器）

> 浏览器里看到好视频，点一下，它变成你笔记库里的一篇 Markdown。
> 全程免费 API，零服务器，数据只在你自己电脑上。

**当前状态：v0.1，能用，但别期待精致。**

---

## 先把话说在前头

### 这个项目门槛不低

**它不是一个装完就能用的软件。** 你需要：

1. 自己的电脑上装好 Python、ffmpeg、yt-dlp
2. 自己去两个网站注册账号、申请 API Key（其中一个要能上国际网）
3. 手动加载浏览器扩展、绑定扩展 ID

整个过程大约 30 分钟，中间任何一步出错都要自己排查。

**如果你看到这里觉得麻烦 —— 那就对了，请直接用市面上的付费工具。** 花钱买省事，比在这里折腾划算。

### 这个项目体验也糙

作者做它，是为了解决自己「看到好视频记不住」的问题，做完就一直用着。至于界面好不好看、动效精不精致、图标有没有设计感——**没花心思，也不打算花心思**。

你可能会遇到：

- 悬浮按钮的位置和大小不一定顺眼
- 进度条动效谈不上精致
- 偶尔有小毛病，刷新页面才恢复
- 不同网站表现不完全一致

**能接受「工具能用就行」——欢迎用。期待打磨精良的产品——会让你失望。**

作者把这套东西开源，是想让愿意动手的人少踩几个坑（尤其是 API 那部分），不是想做产品。

---

## 它是什么

一个 Chrome/Edge 扩展 + 本地 Python 助手：

```
你在视频页点悬浮按钮
   ↓
本地助手接管：yt-dlp 抓取 → 语音转写 → AI 整理 → AI 摘要
   ↓
一篇带 frontmatter 的 Markdown 笔记，写进你指定的文件夹
```

- **支持平台**：B站、YouTube
- **输出**：纯 Markdown 文件 + 自定义保存路径。Obsidian 用户直接可用，Notion/VS Code/文件夹党同样能用，**不绑定任何笔记软件**
- **成本**：全链路免费额度，见下文

## 为什么强调"全免费"

同类工具几乎都要求你自备付费 ASR/LLM key（阿里百炼、豆包、OpenAI…）。本项目实测跑通了一条**零成本链路**，全部使用厂商免费额度：

| 环节 | 模型 | 免费情况 | 实测速度 |
|---|---|---|---|
| 语音转写 | 硅基流动 SenseVoiceSmall | 永久免费 | 20 分钟音频约 25 秒 |
| 逐字稿整理 | Groq gpt-oss-120b | 免费额度（14400 次/天） | 约 6 秒 / 2800 字 |
| 摘要 | 同上 | 同上 | 约 4 秒 |

> 实测：5500 字的 B站长视频，从点击到笔记落盘 **55 秒**。
> （对比：用智谱 glm-4-flash 做同样的活，需要 3 分钟——速度差 10 倍，我们替你踩过了。）

## 天下没有免费的午餐（诚实声明）

免费额度的代价，你需要知道：

1. **要自己注册 2-3 个平台拿 key**（约 20 分钟，下文有步骤）
2. 免费档有并发/限流，高峰期偶尔要重试
3. 免费模型质量够用但不如付费旗舰（摘要偶尔平铺直叙）
4. 各家免费政策**随时可能调整**，本项目会跟进，但不承诺

如果你不想折腾：本项目不适合你，用付费 ASR 服务更省心。

## 前置依赖

| 依赖 | 版本 | 安装 |
|---|---|---|
| Windows | 10/11 | （macOS/Linux 理论可行，作者未测试） |
| Python | 3.10+ | python.org，**安装时勾选 Add to PATH** |
| Google Chrome 或 Edge | 最新版 | — |
| ffmpeg | 任意新版 | `winget install ffmpeg` |
| yt-dlp | 最新稳定 | `pip install -U yt-dlp` |

## 第一步：获取 API Key（一次性，约 20 分钟）

> **为什么必须自己申请**：这个工具要调转写和 AI 服务，用的是各家厂商的免费额度。免费额度绑定在你自己的账号上，所以必须你自己去注册拿 Key——作者没法替你申请，也没法把自己的给你。

### 1. Groq（必填）

1. 打开 https://console.groq.com/keys
2. 用邮箱或 Google 账号注册（**需要能访问国际网络**）
3. 登录后点 **Create Key**
4. 复制那串以 `gsk_` 开头的字符，**关掉页面后就看不到了，请立刻粘贴保存**

免费额度：每天 14400 次请求，个人用绰绰有余。

### 2. 硅基流动（必填）

1. 打开 https://cloud.siliconflow.cn/account/ak
2. 注册（需要**手机号实名**）
3. 登录后进「API 密钥」页面，点「新建 API 密钥」
4. 复制那串以 `sk-` 开头的字符

免费额度：`SenseVoiceSmall` 转写模型永久免费。

### 3. 智谱（选填）

1. 打开 https://open.bigmodel.cn/
2. 注册后进「API Keys」页面创建
3. 复制 Key

作用：作为备用渠道，Groq 挂了会自动切过来。不填也能用。

---

## 第二步：配置（两种方式，任选一种）

### 方式 A：配置向导（推荐，新手用这个）

双击 **`配置向导.bat`**，按屏幕提示粘贴 Key 和保存路径，回车即可。

向导会：
- 检查 Key 格式对不对
- 自动生成 `.env` 配置文件
- 验证配置是否可用

**不用手动编辑任何文件。**

### 方式 B：手动编辑（老手用）

1. 把 `.env.example` 复制一份，改名为 `.env`（**注意前面有个点**）
2. 用记事本打开 `.env`，填两个必填项：

```env
GROQ_API_KEY=gsk_你的key
SILICONFLOW_API_KEY=sk-你的key
VAULT_DIR=D:/我的笔记
```

3. 保存

> **常见错误**：
> - 文件名写成 `.env.txt` —— 要确认扩展名是 `.env`
> - Windows 路径用了反斜杠 —— 要写成 `D:/我的笔记` 而不是 `D:\我的笔记`
> - Key 前后带了空格 —— 复制时注意别多选空格


## 第三步：安装（4 个动作，按顺序来）

1. **下载本项目**：页面上方 Code → Download ZIP，解压到任意文件夹

2. **双击 `安装本地助手.bat`** —— 首次会自动创建 Python 环境、装依赖、注册本地助手（约 1-2 分钟，需要联网）

3. **双击 `配置向导.bat`** —— 按提示粘贴两个 Key 和保存路径

4. **加载扩展**：
   - 浏览器打开 `chrome://extensions`
   - 右上角打开「开发者模式」
   - 点「加载已解压的扩展程序」
   - 选择本项目里的 `extension` 文件夹
   - 加载后复制卡片上的 **扩展 ID**（32 位字母）
   - 双击 `绑定扩展ID.bat`，粘贴 ID，回车

> **为什么不上 Chrome 商店**：本项目需要本地 Python 助手配合，商店审核规则对此不友好；且目标用户本就需动手配 key，手动加载不构成额外门槛。
> **注意**：开发者模式加载的扩展，Chrome 会周期性弹确认，点「保持启用」即可。

### 装好了怎么检查

- 浏览器工具栏能看到蓝青色的图标
- B站/YouTube 视频页右侧能看到悬浮按钮
- 点它，按钮开始转圈，几十秒后笔记出现在你的保存目录

**任何一步不对**，先看下面「常见问题」。


## 使用

打开 B站/YouTube 视频页 → 等播放器出现 → 点右下角悬浮按钮 → 等进度走完 → 笔记出现在你的 `VAULT_DIR/00-Clip`。

## 常见问题

- **YouTube 报"IP 被平台判定可疑"**：你当前代理出口 IP 被 YouTube 风控（机房 IP 尤其容易）。换个节点再点。这不是代码能解决的。
- **B站大会员/付费视频**：抓不到，正常。
- **转写没标点、有错字**：AI 整理环节会修，但专有名词（人名/产品名）仍可能错，这是语音识别的固有局限。
- **换了电脑/换了目录**：重新双击一次 `安装本地助手.bat` 和 `绑定扩展ID.bat` 即可。

## 免责声明

### 用途限定

本项目仅供**个人学习与知识管理**使用。

- 请遵守你所在地区法律，以及 B站、YouTube 等平台的服务条款
- **请勿用于商业采集、批量爬取或内容再分发**
- 转写内容可能涉及他人著作权，二次使用前请自行确认合法性

### 与平台的关系

本项目是**独立的第三方工具**，与哔哩哔哩、YouTube、Google 及其关联公司**没有任何关系**，也未获得其授权、认可或赞助。文中提及的所有平台名称、商标归各自所有者。

### 责任限制

- 软件按「现状」提供，不附带任何明示或暗示的担保
- 使用本工具产生的任何后果（包括但不限于账号受限、数据丢失、费用支出）由使用者自行承担
- 作者不对第三方服务（API 厂商、视频平台）的行为或政策变化负责

### 你的 API Key

你申请的 API Key 由你自行保管，产生的任何用量费用由你自行承担。**不要把 `.env` 文件上传到任何公开位置。**

## 隐私

**不收集任何数据，全部在你本机运行。** 详见 [PRIVACY.md](PRIVACY.md)。

## 许可

[MIT License](LICENSE) —— 你可以自由使用、修改、分发，保留版权声明即可，作者不承担任何责任。
