---
name: mineru-portable-gpu
description: 用本机已解压的 MinerU GPU 便携整合包（NVIDIA CUDA 版）解析本地文档——PDF、扫描件与图片、Word、PPT、Excel、RTF、OpenDocument、EPUB、OFD、HTML、MHTML、CSV，输出 Markdown / 结构化 JSON / 图片包，全程离线、免安装、模型随包自带、小模型与版面 VLM 均可跑在 CUDA 上。当用户要求阅读、解析、OCR、转换文档，提取表格或公式，或要求"用显卡跑 MinerU"、核对 CUDA 是否生效、排查显存不足与推理后端问题时使用。只要本机存在该整合包（目录里有 启动MinerU_gpu.bat），就优先于通用 PDF 解析器与各类 OCR 库。
---

# MinerU GPU 便携整合包（Agent 适配版）

<!-- ===========================================================================
     安装时可改：把下面 KIT_ROOT 的 <KIT> 换成整合包的实际路径（例如 D:\Tools\MinerU_gpu），
     Agent 就不必再探测或反问。保持 <KIT> 不变时，Agent 按 §0 的步骤自动定位。
     =========================================================================== -->

**KIT_ROOT: `<KIT>`**

本文件是官方 `skills/mineru/SKILL.md` 的**GPU 便携包适配版**，对应 **MinerU 4.1.3**。与 CPU 版的差异只有四点，其余规则一致：

1. **没有安装步骤**。整合包自带便携 Python、CUDA 版 torch 与模型，直接调用包内命令，不要 pip / uv / pipx 安装。
2. **推理后端已由包锁定**：小模型走 Torch/CUDA，VLM 走 LMDeploy/CUDA。**不要**自己设 `MINERU_MODEL_SMALL_BACKEND` / `MINERU_MODEL_VLM_ENGINE` / `MINERU_MODEL_ONNX_DEVICE`，包内 `app/env_setup.py` 每次启动都会按当前设备算好并注入。
3. **模型格式是 Torch + safetensors**（目录 `MinerU-4_models_torch` / `MinerU2.5-Pro-2605-1.2B`），与 ONNX/GGUF 不通用。
4. **有状态文档库（doclib）路线仍不可用**（同 CPU 版），主力走无状态的 `mineru-kit parse`。

## 0. 先定位整合包根目录

下文用 `<KIT>` 表示整合包根目录，即**包含 `启动MinerU_gpu.bat` 的那个文件夹**。每个会话开始前先解析一次，之后复用：

1. 看本文件开头的 `KIT_ROOT` 行——若已经写成具体路径（不是 `<KIT>`），直接用它。
2. 否则若 `本文件所在目录/../../启动MinerU_gpu.bat` 存在，`<KIT>` 就是 `本文件所在目录/../..`。
3. 否则若 `本文件所在目录/../../app/bin/mineru-kit.bat` 存在，同上。
4. 都不成立（skill 被复制到了别处的 skills 目录），**不要猜**：问用户整合包解压在哪个目录。

验证一次就够：

```bash
ls "<KIT>/app/bin/mineru-kit.bat"     # 存在即定位正确
```

## 1. 调用形式

包内命令通过「便携解释器 + `app/cli.py` 转发器」调用，它会把 `MINERU_HOME`、`TEMP`、`CUDA_CACHE_PATH` 等路径隔离进包内，并把后端变量注入子进程，因此**不要自己去设这些环境变量**。

**首选形式（Git Bash / cmd / PowerShell 通用，引号最稳）**：

```bash
PYTHONUTF8=1 "<KIT>/runtime/python/python.exe" "<KIT>/app/cli.py" mineru-kit parse "<输入>" -o "<输出目录>" --tier <档位> -f <格式>
```

**等价形式（批处理外壳）**：

```bat
"<KIT>\app\bin\mineru-kit.bat" parse "<输入>" -o "<输出目录>" --tier <档位> -f <格式>
```

包内可用外壳（都在 `<KIT>\app\bin\`）：`mineru.bat`、`mineru-kit.bat`、`mineru-api.bat`、`mineru-router.bat`、`mineru-webui.bat`、`mineru-openai-server.bat`、`mineru-models-download.bat`。

**不要用** `<KIT>\runtime\python\Scripts\*.exe`：pip 生成的外壳内嵌了安装时的绝对路径，整包搬移后会失效。

## 2. 决策树

1. 用户给了文件/目录路径，要内容 → `mineru-kit parse`（§3）。纯文本格式（`.txt`/`.md`/`.rst`/`.tex`）直接读源文件，不要解析。
2. 用户要批量处理文件夹 → 直接把目录当输入传给 `mineru-kit parse`。
3. 用户问"到底有没有用上显卡 / 为什么这么慢 / 报显存不足" → 先跑诊断（§5），再决定档位。
4. 用户要长期、程序化调用 → `mineru-kit api-server` 走 HTTP（§4）。
5. 用户要图形界面 → 让他双击 `启动MinerU_gpu.bat` 选 `[1]`。这不是 Agent 该走的路径。
6. 用户要 locator 续读、库内检索、watch、cleanup → 见 §7，本包不可用，如实告知并给替代。

## 3. 主力路径：一次性解析

```bash
# 整篇解析成 zip（markdown + images/ 外置图片），推荐
PYTHONUTF8=1 "<KIT>/runtime/python/python.exe" "<KIT>/app/cli.py" mineru-kit parse "<文档.pdf>" -o "<KIT>/output" --tier standard -f zip

# 纯文字为主的文档：直接落一个 .md
... mineru-kit parse "<文档.pdf>" -o "<KIT>/output" --tier standard -f markdown

# 只要结构、不要图片：结构化 JSON
... mineru-kit parse "<文档.pdf>" -o "<KIT>/output" --tier standard -f middle_json

# 只解析指定页（PDF 专用）
... mineru-kit parse "<文档.pdf>" -o "<KIT>/output" --tier standard -f zip -p "1-10"

# 扫描件强制走 OCR
... mineru-kit parse "<扫描件.pdf>" -o "<KIT>/output" --tier standard -f zip --ocr-mode ocr
```

| 参数 | 说明 |
|---|---|
| `inputs`（位置参数） | 一个或多个文件 / 目录路径，必填 |
| `-o, --output` | **输出目录**（不是文件），必填 |
| `-f, --format` | `markdown`（默认）/ `middle_json` / `zip` |
| `--tier` | `flash` / `basic` / `standard` / `advanced`，见 §4 |
| `-p, --pages` | PDF 页码，如 `1-5,8`、`r3-r1`、`all` |
| `--ocr-mode` | `auto`（默认）/ `txt` / `ocr` |
| `-v, --verbose` | 详细输出 |

**务必显式传 `--tier`**：省略时按 `standard` 走；显存不足或模型没下全时会直接失败。

产物命名：输入文件主名 + 格式后缀，全部落在 `-o` 目录里。`zip` 内是 `markdown.md` + `images/`，正文用相对路径引用图片——**优先用它**，`markdown` 格式会把图片 base64 内联，`.md` 能涨到几十 MB。

成功判据：退出码 `0` 且 `-o` 目录里出现产物。失败为退出码 `1` + 中文错误行（`错误: 不支持的文件类型: <路径>`）。stdout 里的 `Layout Predict` / `OCR-det` / `VLM Predict` 是进度条与日志，**不要**当结构化输出解析。

## 4. 档位与显存

| 档位 | 需要什么 | 显存参考 | 特点 |
|---|---|---|---|
| `flash` | 小模型 | 1–2 GB | 最快，仅用于预览/索引 |
| `basic` | 小模型 | 2–3 GB | 快；无版面 VLM，纯文本 PDF 效果接近 standard |
| `standard` | 小模型 + VLM | 4–6 GB | 默认推荐；公式、表格、多栏更准 |
| `advanced` | 小模型 + VLM | 6 GB+ | 最难文档，最慢 |

选档规则：

1. 用户明确指定 → 听用户的（不可用则说明并给替代）。
2. 显存 < 6 GB → 建议 `basic`；用户坚持 `standard` 就试，OOM 后按 §8 处理。
3. 其余情况 → `standard`。

以 Office / HTML / MHTML / CSV / EPUB / OFD 为输入时，本地固定按 `flash` 路线解析，档位影响很小。

核对某档是否可用（退出码 0 即可用）：

```bash
... mineru-kit models verify --tier basic
... mineru-kit models verify --tier standard
```

## 5. 验证 CUDA 是否真的生效（本包特有的高价值动作）

用户问"有没有用显卡"时，**不要凭日志猜**，跑这三步之一：

```bash
# ① 包内诊断（最全：显卡/显存/驱动/驱动 CUDA 上限/torch 编译版本/实算测试）
"<KIT>/runtime/python/python.exe" "<KIT>/app/gpu.py" --report --bench

# ② 一句话验证
"<KIT>/runtime/python/python.exe" -c "import torch;print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"

# ③ 上游硬件报告
... mineru-kit hardware info --json
```

判读：

- `torch.cuda.is_available()` 为 `True` 且打印出显卡型号 → CUDA 通道通。
- `--bench` 输出 `2048×2048 矩阵乘 xx ms/次` → 算力通道真的通（不只是 import 成功）。
- 为 `False` → 装的是 CPU 版 torch，或驱动与 CUDA 版本不匹配。让用户跑菜单 `[5]`（会重装 CUDA 版 torch），或按 §8 如实报告。

包内有两套模式，诊断输出第一行会写明：

- `cuda`：小模型 Torch/CUDA + VLM LMDeploy/CUDA（本包的正常状态）。
- `generic`：没有可用 NVIDIA 卡时的回退（ONNX/DirectML + llama.cpp）。此时**不要**声称"正在用 CUDA"。

## 6. 模型管理

```bash
... mineru-kit models show                    # 后端、各仓库就绪状态
... mineru-kit models verify --tier basic     # 校验某档所需模型
... mineru-kit models download --tier basic   # 下载某档所需模型
```

- **下载是按后端与档位精确的**：Torch 后端下 `MinerU-4_models_torch` + safetensors，`--tier basic` 不会顺带下 VLM。
- 模型来自 ModelScope（本包已默认国内源），需要联网。
- 用户也可以双击 `启动MinerU_gpu.bat` 用菜单 `[5]` 交互式补齐——那不属于 Agent 的活。
- **升级走菜单 `[6]`**（升完会自动同步版本号、依赖清单、README 版本，并复核 CUDA）。别绕过菜单自己 `pip install --upgrade mineru`：不带 `[full]` 会把 Torch/LMDeploy 裁掉，下次补齐会把版本降回去。
- 档位偏好记在 `<KIT>/data/models/.tier_choice`（一行 `basic` 或 `standard`）；部署模式记在 `<KIT>/data/.gpu_profile`（`cuda` / `generic`）。前者是"用户习惯"，后者是"本机能力"，都不要当作本次该用哪档的依据。

## 7. ⚠️ 当前不可用：有状态文档库路线

`mineru server start|stop|status`、`mineru parse --json`、`mineru read|search|find|scan|watch|forget|cleanup|config|show|list` 这条依赖 SQLite 文档库的路线在本包里**有缺陷、不可用**：

- `mineru parse --json` 返回 `{"error":{"code":"server_not_running"}}`；
- `mineru server start` 看似启动，但后台 worker 报 `sqlite3.OperationalError: attempt to write a readonly database` 后自行退出；
- 已排除权限、只读属性、文件系统、脏数据、SQLite 本身，属上游服务进程内部缺陷。

替代：用 `mineru-kit parse` 的**产物文件**（正文读 `.md`，结构化读 `middle_json`，视觉证据看 `zip` 里的 `images/`）；需要反复调用就起 `mineru-kit api-server`。**不要**改 MinerU 源码去"修"。

## 8. 错误处理

| 现象 | 含义 | 动作 |
|---|---|---|
| 退出码 1 + `错误: 不支持的文件类型` | 格式不支持（如 `.txt`） | 直接读源文件，不要重试 |
| `Torch not compiled with CUDA enabled` | CPU 版 torch | 菜单 [5] 重装；或按 README 的 pip 命令 |
| `CUDA out of memory` | 显存不足 | 降档到 basic、用 `-p` 分页、关掉占显存的程序；仍不行则如实告知硬件不足 |
| `No mapping for the Unicode character exists...` | 回退到 llama.cpp 且路径含非 ASCII | 移到纯英文路径，或切回 CUDA/LMDeploy 模式 |
| `lmdeploy` 相关导入错误 | LMDeploy 未装成 | 包会自动改用 llama.cpp；跑菜单 [4] 确认当前引擎，不要手改后端变量 |
| 产出的 `.md` 体积异常大 | 图片 base64 内联 | 改用 `-f zip`，读里面的 `markdown.md` |
| `server_not_running` | 走了 doclib 路线 | 改用 `mineru-kit parse`（§7） |
| 退出码 0 但没产物 | 大概没解析到内容 | 用 `-v` 重跑，核对路径与格式 |
| WebUI 下载 zip 报 `No such file or directory` | Windows 260 字符路径上限 | 直接去 `output/gradio/<任务>/` 取文件，不要重试解析 |

重试规则：只对明确可恢复的原因重试一次；不要对解析失败反复重试；**不要**在恢复过程中自行加 `--remote`（那要用户同意，见 §9）。

## 9. 隐私规则

- 默认**全部本地解析**；只有显式给了 `--remote` 才会把文档上传到 mineru.net。
- 上传前必须征得用户明确同意，并说清"这会把文档发到官方服务"。
- 本地解析失败**不得**静默降级到远程；涉及敏感、法务、医疗、财务内容的请求默认留本地。
- 不要打印包内任何密钥类配置。

## 10. 用结果回答用户

- 基于**实际解析出的内容**回答，不要凭猜测。
- 引用用「文件名 + 页码」，例如 `《报告.pdf》第 7 页`；**不要**编造 `doc:xxxx/tier:standard/page:7` 形式的 locator。
- 优先给简短摘录 + 页码，而不是大段复制原文。
- 表格、公式、图形问题，读对应页面，必要时看 `zip` 里的 `images/` 裁图。
- 提到速度时，先确认档位与部署模式（cuda / generic），否则会把"没走 GPU"误判成"MinerU 慢"。

## 11. 红线

- **不要修改 MinerU 官方源码**（`runtime/python/Lib/site-packages/mineru/**` 与 `docvortex/**` 只读）；所有定制都在 `app/` 这层。
- **不要往包内运行时 pip 安装任何东西**（会破坏可搬运性与 CUDA 组合）；缺依赖走菜单 `[5]`，升级走菜单 `[6]`。
- **不要手改后端环境变量**（`MINERU_MODEL_SMALL_BACKEND` / `MINERU_MODEL_VLM_ENGINE` / `MINERU_MODEL_ONNX_DEVICE`），也不要改 `data/.gpu_profile`——要切换模式请让用户走菜单 `[7]`。
- 不要用 `runtime/python/Scripts/*.exe`。
- 未经同意不要上传文档（`--remote`）。
- 不要删用户的源文件；`-o` 只写输出目录。
- 不要把 `flash` 当作最终阅读质量，也不要把 base64 图片大段贴进上下文。
- 不要在没有可用档位时自作主张换掉 MinerU——先如实汇报，给用户选项。

## 附：术语对照

| 说法 | 含义 |
|---|---|
| `<KIT>` | 整合包根目录，含 `启动MinerU_gpu.bat` |
| `启动MinerU_gpu.bat` | 人类用的交互入口：菜单 / 拖文件解析 |
| `诊断CUDA.bat` | 只读诊断：显卡、驱动、torch、实算测试 |
| `app/cli.py` | 命令转发器（`app\bin\*.bat` 也走它） |
| `app/gpu.py` | 设备探测与 CUDA 验证，可独立运行 |
| `data/.gpu_profile` | 本机部署模式（`cuda` / `generic`） |
| `data/models/.tier_choice` | 用户上次选定的档位偏好 |
| `mineru-kit` | 无状态工具集：`parse` / `webui` / `api-server` / `vlm-server` / `router` / `models` |
| `mineru` | 有状态文档库命令，**本包不可用**（§7） |

官方命令的完整参数面，可用 `... mineru-kit parse --help` 在包内直接查。
