# maimai Solips 成绩分析工具

一个基于 [Solips](https://solips.app/) 的 maimai DX 个人成绩分析工具。

通过 Solips API 获取个人游玩记录和玩家资料，结合本地曲库进行成绩匹配、谱面信息补全和 Rating 计算，并使用 Streamlit 构建交互式 Dashboard。

## 功能特性

- **游玩记录获取**：从 Solips 获取个人 Playlog、玩家名称和相关资料。
- **曲库提取**：从 Solips 前端 JavaScript Bundle 提取歌曲及谱面信息。
- **成绩数据补全**：将 Playlog 与本地曲库匹配，补充歌曲信息、谱面等级、定数和 Note Designer。
- **B50 计算**：按照 PRiSM 时代的 Rating 算法计算 B35、B15 和 B50。
- **单局详细数据**：增量获取每局的判定分布、Fast/Late、Max Combo 等信息，并合并到按日期保存的 Playlog。
- **交互式 Dashboard**：查看个人成绩、Rating 分布、等级分析和单曲详细记录。
- **每日 PC 统计**：按 Playlog 的 track 顺序和时间统计结算局数，悬停查看歌曲数。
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
│   ├── download_thumbnails.py  # 下载歌曲封面到本地
│   ├── fetch_playlog.py        # 获取个人游玩记录
│   ├── enrich_playlog.py       # 补全游玩记录信息
│   ├── enrich_b50.py           # 计算 B50 Rating
│   └── dashboard.py            # Streamlit Dashboard
├── run_all.sh                # 获取数据、补全数据并启动 Dashboard
├── start_dashboard.sh        # 仅启动 Dashboard
├── export_dashboard.sh       # 导出独立、可离线交互的 HTML Dashboard
├── data/
│   ├── maimai-songs.json       # 本地歌曲数据库
│   ├── maimai-playlog-details.json # 增量详情缓存
│   └── YYYYMMDD/
│       ├── maimai-playlog.json
│       ├── maimai-enriched-playlog.json
│       └── maimai-b50.json
├── img/
│   └── thumbnails/             # 本地歌曲封面（{song_id}.webp）
├── .solips_cookie              # Solips 登录 Cookie
├── .aime_card_number            # 本地 Cookie 自动续期用的 AIME 卡号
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

### GitHub Actions 自动续期

`update-private-data.yml` 每次运行都会先验证 `SOLIPS_COOKIE`。如果 Solips 返回未授权，
workflow 会使用 AIME 卡号调用 `card.link` 获取新 Cookie，并更新仓库中的 `SOLIPS_COOKIE`
Secret。请在 GitHub 仓库的 **Settings → Secrets and variables → Actions** 添加：

- `AIME_CARD_NUMBER`：20 位 AIME 卡号，作为 Secret 保存。
- `GH_SECRET_UPDATE_TOKEN`：仅授予本仓库更新 Actions Secrets 权限的 fine-grained token
  （`Secrets: write`），用于续期时更新 `SOLIPS_COOKIE`。
- `SOLIPS_COOKIE`：当前有效的 Solips Cookie；首次配置可手动填入，之后失效时由 workflow 更新。

Cookie 仅在明确检测到鉴权失败时才重新获取；网络错误或 Solips 服务错误会使 workflow 失败，
不会覆盖现有 Secret。

本地运行 `./run_all.sh` 时会在抓取前验证 `.solips_cookie`；如果已失效，会读取项目根目录
`.aime_card_number` 中的 20 位卡号获取新 Cookie 并更新本地文件。将卡号单独保存为该文件内容，
无需额外设置环境变量。GitHub Actions 仍通过 `AIME_CARD_NUMBER` Secret 提供卡号。

设置文件权限：

```bash
chmod 600 .solips_cookie
```

**安全提示：**

- 不要将 `.solips_cookie` 提交到 Git。
- 不要将 `.aime_card_number` 提交到 Git。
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

下载曲库中所有歌曲封面到本地（已下载的有效图片会跳过）：

```bash
.venv/bin/python scripts/download_thumbnails.py
```

封面保存在 `img/thumbnails/{song_id}.webp`。B50 卡片和 PNG 导出会优先使用本地封面，缺失时才回退到 Solips 图片地址。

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
- 单曲 Rating（根据 Achievement 和 Internal Level 计算）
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

## 快速启动

确保已创建并安装依赖到 `.venv`，且已完成 Solips Cookie 配置。完整流程会依次获取 Playlog、补全游玩记录、计算 B50，然后启动 Dashboard：

```bash
./run_all.sh
```

如果数据已准备好，只启动 Dashboard：

```bash
./start_dashboard.sh
```

如果希望保存成可离线打开的单文件 HTML：

```bash
./export_dashboard.sh
```

默认生成项目根目录下的 `maimai-dashboard.html`，可直接用现代浏览器打开，不需要运行 Streamlit 或启动本地服务。也可以指定保存位置：

```bash
./export_dashboard.sh --output ~/Desktop/maimai-dashboard.html
```

导出的 HTML 内嵌了 Plotly 和本地成绩数据，可以切换快照与 Overview / B50 / Records 页面，使用难度、曲名、Achievement 和 New Record 筛选，排序成绩并查看单曲详情；B50 卡片可跳转到对应成绩，图表支持悬停、缩放和下载，Records 可下载 CSV，B50 可生成 PNG。再次导出会使用最新本地数据。

**隐私提示：** HTML 中包含导出时所有本地快照的个人成绩信息，以及 B50 卡片所需的本地封面。请像成绩文件一样妥善保管，不要公开上传或分享。

两个脚本都会直接使用项目的 `.venv`，无需先手动激活虚拟环境。首次使用前仍需根据上方说明提取歌曲数据库。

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

Playlog 列表接口不包含完整的 `playlogDetail`。抓取脚本会读取已保存的日期快照和详情缓存，
只对尚无详情的记录调用 `maimai.playlogDetail`，并把结果合并到各日期的
`maimai-playlog.json` 中，供 Dashboard 读取。详情缓存用于中断后续跑时跳过已获取的记录。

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

如果个别详情请求失败，脚本会保留已获取的数据并报告失败。默认情况下，若第一页第一条记录 ID 与最新快照相同，脚本会停止且不写入任何文件；需要重试缺少的详情时，可运行 `.venv/bin/python scripts/fetch_playlog.py --force` 强制重新抓取。
没有详情的记录仍可显示普通成绩，但判定详情、track 和 Rating Before/After 暂时不可用。

每日 PC 统计根据详情中的 `info.track` 识别一局中的曲目顺序，并结合相邻游玩时间分组；
每局按 1 PC 计算，图表纵轴显示 PC 数，悬停可查看当天歌曲数。

## 启动 Dashboard

在项目根目录执行：

```bash
.venv/bin/streamlit run scripts/dashboard.py
```

启动后，在浏览器中打开 Streamlit 提供的本地地址。

## Streamlit Community Cloud 部署（私有成绩数据）

应用代码仓库可以保持公开，个人 JSON 放在独立的私有仓库中。抓取脚本仍从本仓库运行，不需要复制到数据仓库。

1. 在 GitHub 创建私有仓库 `mihane-ichinose/maimai-solips-data`，初始化默认分支（例如 `main`），再把本地 `data/` 和 `img/thumbnails/` 复制到该仓库并提交。仓库中应保留 `data/maimai-songs.json`、日期快照目录和 `img/thumbnails/`。
2. 在应用代码仓库的 **Settings → Secrets and variables → Actions** 添加：
   - `SOLIPS_COOKIE`：Solips 登录 Cookie。
   - `DATA_REPO_WRITE_TOKEN`：仅授权访问数据私有仓库、具有 Contents 读写权限的 fine-grained token。
3. `Update private maimai data` 工作流每天在 UTC **02:00–02:55** 每 5 分钟检查一次，并通过私有数据仓库中的美东日期标记保证定时触发每天只成功执行一次；Actions 页面手动运行会强制执行，不受当天标记限制。若当天定时运行已成功，后续定时触发直接退出且不抓取或提交。它只抓取 Playlog 和详情；若第一页最新记录 ID 与最新快照相同，会停止且仍记录当天成功，且不写入成绩数据。检测到新记录时才抓取所有页、补全成绩、计算 B50，并将日期快照和详情缓存推送回私有仓库。Dashboard 每 5 分钟检查私有数据仓库的新 commit；发现新数据时会清除缓存并自动重新加载页面，不需要手动重启 Streamlit。所有生成的时间戳、快照日期及 Dashboard 游玩日期均使用 `America/New_York` 美东时区，自动适配夏令时。
4. `Sync private song assets` 工作流独立负责曲库和封面：从 JS Bundle 提取曲库、下载缺少的封面，并把结果同步到私有仓库。更新 `js_bundles/`、相关脚本或 `img/thumbnails/` 并推送到 `main` 时会自动运行；也可以在 Actions 页面手动运行。没有变化时不会产生提交。
5. 在 Streamlit Community Cloud 的 App **Settings → Secrets** 添加只读访问配置：

   ```toml
   DATA_REPO = "mihane-ichinose/maimai-solips-data"
   DATA_BRANCH = "main"
   DATA_REPO_TOKEN = "只读访问该数据仓库的 fine-grained token"
   ```

   这个 token 只需要对数据仓库有 Contents 读取权限。Dashboard 会从私有仓库读取 JSON 和封面；建议与 Actions 使用的写入 token 分开创建。

请勿将 Cookie 或 Token 提交到 Git。Secret 只隐藏数据仓库的访问凭证；如果 Streamlit App 本身公开，页面上展示的成绩仍对访客可见。

PNG 导出需要 Playwright Chromium 及其 Linux 运行库。根目录的 `packages.txt` 为 Streamlit Community Cloud 安装 Chromium 运行库和所需字体；部署环境尚未安装浏览器时，首次生成 PNG 会尝试自动下载。请确保应用环境可以访问 Playwright 浏览器下载源。也可以在其他 Linux 环境手动运行 `python -m playwright install --with-deps chromium`。

`scripts/extract_songs.py` 从代码仓库已保存的 `js_bundles/` 文件提取曲库，不会自行下载 Solips 最新 JS Bundle。若 Solips 更新了 Bundle，需要先更新 `js_bundles/` 中的文件；之后手动运行或由相关代码变更触发的 `Sync private song assets` 工作流会提取曲库并补下缺失封面。

### Overview

个人成绩概览页面，提供：

- 玩家名称
- 当前 B50 Rating
- B35 / B15 Rating
- 根据 Rating Before / After 变化绘制的 Rating 时间线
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
- 点击记录任意单元格后高亮整行并查看详情；从 B50 跳转时会定位并高亮对应记录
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
- 单局详细数据通过 Playlog Detail 接口增量补充，并写入日期 Playlog。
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