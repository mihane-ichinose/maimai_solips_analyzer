# maimai Solips 成绩分析工具

一个基于 [Solips](https://solips.app/) 的 maimai DX 个人成绩分析工具。

通过 Solips API 获取个人游玩记录和玩家资料，结合本地曲库进行成绩匹配、谱面信息补全和 Rating 计算，并使用 Streamlit 构建交互式 Dashboard。

## 功能特性

- **游玩记录获取**：从 Solips 获取个人 Playlog、玩家名称和相关资料。
- **曲库提取**：从 Solips 前端 JavaScript Bundle 提取歌曲及谱面信息。
- **成绩数据补全**：将 Playlog 与本地曲库匹配，补充歌曲信息、谱面等级、定数和 Note Designer。
- **B50 计算**：按照 PRiSM 时代的 Rating 算法计算 B35、B15 和 B50。
- **单局详细数据**：独立获取并缓存每局游戏的判定分布、Fast/Late、Max Combo 等信息。
- **交互式 Dashboard**：查看个人成绩、Rating 分布、等级分析和单曲详细记录。
- **B50 排名卡片**：展示 B35 和 B15 排名，支持点击卡片跳转到对应的 Record Details。
- **PNG 图片导出**：将完整 B50 排名导出为图片。

## 示例B50生成图片
![](img/sample-b50.png)

## 项目结构

```text
maimai_solips_analyzer/
├── js_bundles/
│   └──                         # Solips 前端 JavaScript Bundle
├── scripts/
│   ├── extract_songs.py        # 提取歌曲及谱面数据库
│   ├── fetch_playlog.py        # 获取个人游玩记录
│   ├── enrich_playlog.py       # 补全游玩记录信息
│   ├── enrich_b50.py           # 计算 B50 Rating
│   └── dashboard.py            # Streamlit Dashboard
├── data/
│   ├── maimai-songs.json       # 本地歌曲数据库
│   ├── maimai-playlog-details.json
│   └── YYYYMMDD/
│       ├── maimai-playlog.json
│       ├── maimai-enriched-playlog.json
│       └── maimai-b50.json
├── .solips_cookie              # Solips 登录 Cookie
├── .gitignore
├── requirements.txt
└── README.md
```

## 环境要求

- Python 3.10 或更高版本
- Node.js（用于执行 JavaScript Bundle 并提取曲库）
- Google Chrome / Chromium（用于导出 PNG 图片）

## 安装

克隆项目：

```bash
git clone <repository-url>
cd maimai_solips_analyzer
```

创建 Python 虚拟环境：

```bash
python3 -m venv .venv
source .venv/bin/activate
```

安装 Python 依赖：

```bash
pip install -r requirements.txt
```

安装 Playwright 浏览器：

```bash
playwright install chromium
```

## Solips 登录配置

获取个人 Playlog 需要有效的 Solips 登录状态。

1. 使用浏览器登录 [Solips](https://solips.app/)。
2. 打开浏览器开发者工具，获取当前登录会话的 Cookie。
3. 在项目根目录创建 `.solips_cookie` 文件。
4. 将 Cookie 内容保存到文件中。

文件内容示例：

```text
your_cookie_here
```

设置文件权限：

```bash
chmod 600 .solips_cookie
```

**安全提示：**

- 不要将 `.solips_cookie` 提交到 Git。
- 不要公开分享 Cookie。
- Cookie 可以访问你的个人登录会话，应当妥善保管。

## 数据处理流程

整个数据处理流程分为四个步骤，需要按照顺序执行。

### 1. 提取歌曲数据库

从 Solips 的 JavaScript Bundle 中提取歌曲和谱面信息：

```bash
.venv/bin/python scripts/extract_songs.py
```

生成文件：

```text
data/maimai-songs.json
```

歌曲数据库包含：

- 歌曲 ID
- 歌曲名称
- 艺术家
- 谱面类型（DX / Standard）
- 分类
- 收录版本
- 难度
- 游戏显示等级
- Internal Level（谱面定数）
- 最大 Note 数量
- Note Designer

### 2. 获取个人游玩记录

从 Solips 获取个人 Playlog 和玩家资料：

```bash
.venv/bin/python scripts/fetch_playlog.py
```

获取内容包括：

- 所有可获取的游玩记录
- 玩家名称
- 总页数
- 总记录数
- 游玩记录相关信息

数据按照日期保存：

```text
data/YYYYMMDD/maimai-playlog.json
```

### 3. 补全游玩记录

将获取的 Playlog 与本地歌曲数据库进行匹配：

```bash
.venv/bin/python scripts/enrich_playlog.py
```

补全后的记录包含：

- 歌曲信息
- 谱面信息
- 游戏显示等级
- Internal Level
- Achievement
- Combo Status
- Sync Status
- 游玩时间

生成文件：

```text
data/YYYYMMDD/maimai-enriched-playlog.json
```

### 4. 计算 B50

根据补全后的成绩计算 B35、B15 和 B50：

```bash
.venv/bin/python scripts/enrich_b50.py
```

生成文件：

```text
data/YYYYMMDD/maimai-b50.json
```

## Rating 计算方式

本项目采用 PRiSM 时代的 Rating 计算方式。

### B35 与 B15

- **B35**：来自当前版本之前的历史谱面中，Rating 最高的 35 个成绩。
- **B15**：来自当前版本的谱面中，Rating 最高的 15 个成绩。
- **B50**：B35 与 B15 合计 50 个成绩。

当前版本通过歌曲数据库中的版本信息进行判断。

### 单谱面 Rating

单个谱面的 Rating 计算公式：

\[
R = \lfloor C \times A \times K \rfloor
\]

其中：

- \(R\)：谱面 Rating。
- \(C\)：谱面 Internal Level。
- \(A\)：Achievement 百分比，最高按 100.5% 计算。
- \(K\)：根据 Achievement 所处区间确定的系数。

本项目不额外计算 AP 或 AP+ Rating 加成。

### 游戏显示等级与谱面定数

项目将游戏显示等级和 Internal Level 分开保存。

- **游戏显示等级（Level）**：游戏中展示的等级，例如 12、12+。
- **Internal Level**：谱面定数，用于更加精确地表示谱面难度，同时用于 Rating 计算。

例如：

| Internal Level | 游戏显示等级 |
|---:|:---|
| 12.0 | 12 |
| 12.5 | 12 |
| 12.6 | 12+ |
| 12.9 | 12+ |

对于 7 级及以上的谱面，定数小数部分达到 0.6 时，显示为对应等级的 `+`。

**注意：B50 的 Rating 计算始终使用 Internal Level，不使用游戏显示等级。**

## 单局详细数据

单局详细数据通过独立的 Solips API 获取，不直接嵌入主要 Playlog 数据。

缓存文件：

```text
data/maimai-playlog-details.json
```

详细数据包括：

- Tap / Hold / Slide / Touch / Break 判定数量
- Critical Perfect / Perfect / Great / Good 判定分布
- Fast / Late 数量
- Max Combo
- Total Combo
- Max Sync
- Before Rating
- After Rating
- Combo Status

Dashboard 会独立读取详细数据缓存，因此即使没有详细数据，普通游玩记录仍然可以正常展示。

## 启动 Dashboard

在项目根目录执行：

```bash
.venv/bin/streamlit run scripts/dashboard.py
```

启动后，在浏览器中打开 Streamlit 提供的本地地址。

### Overview

个人成绩概览页面，提供：

- 玩家名称
- 当前 B50 Rating
- B35 / B15 Rating
- Achievement 分布
- 等级分析
- 成绩趋势
- 游玩记录统计

### B50

B50 排名页面，提供：

- B35 和 B15 排名卡片
- 歌曲封面
- Achievement
- Rating
- Internal Level
- Combo Status
- 点击卡片跳转到对应的 Record Details

### Records

个人游玩记录页面，提供：

- 游玩记录搜索与筛选
- 按 Achievement、等级等指标排序
- 单局成绩详细信息
- 判定分布
- Fast / Late 统计
- Combo 信息
- 成绩导出

### PNG 导出

可以在 Dashboard 中生成完整的 B50 排名图片，包含玩家名称和成绩卡片。

## 数据与隐私

以下内容属于本地生成数据，不建议提交到 Git：

- `.solips_cookie`
- `data/` 下的个人成绩和缓存
- `.venv/` Python 虚拟环境
- 临时浏览器文件和导出文件

建议使用 `.gitignore` 忽略这些内容，同时保留项目脚本、依赖配置和必要的 JavaScript Bundle。

## 注意事项

- 本项目依赖 Solips API，若 API 返回结构发生变化，相关脚本可能需要调整。
- 当 Solips 更新歌曲或谱面信息时，需要重新提取本地歌曲数据库。
- B50 根据当前可获取的 Playlog 记录计算。如果数据源没有提供完整历史最佳成绩，计算结果可能无法覆盖所有历史个人最佳。
- 单局详细数据依赖对应的 Detail API 记录。
- 请妥善保管 Solips 登录 Cookie，避免泄露个人账户信息。

## 技术栈

| 技术 | 用途 |
|---|---|
| Python | 数据处理与业务逻辑 |
| Pandas | 成绩数据整理与分析 |
| Streamlit | 交互式 Dashboard |
| Plotly | 数据可视化 |
| Requests | Solips API 请求 |
| Playwright | B50 PNG 图片导出 |
| Node.js | JavaScript Bundle 执行与曲库提取 |