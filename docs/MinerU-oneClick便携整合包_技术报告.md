# MinerU-oneClick 便携整合包技术报告

**分析对象**：`github.com/artless-artist/MinerU-oneClick`（本地快照：`MinerU-oneClick_rawProject`，`main` 分支，HEAD = `6e3be03`，2026-10-31）
**上游依赖**：`opendatalab/MinerU` 4.x（代码与锁定表实际对应 **4.1.3**）
**分析范围**：仓库 21 个受版本控制文件（另有 1 个本地未跟踪的说明文件），合计约 3 020 行
**结论摘要**：这不是一个"改过源码的 MinerU"，而是在 MinerU **零改动**前提下，用 6 个自写 Python 模块（约 1 880 行）+ 2 个批处理入口 + 1 个 PowerShell 引导器，构建出的一层"便携运行时外壳"。其技术价值集中在四件事：**可搬移的进程与环境隔离**、**幂等的一次性自举**、**档位（tier）驱动的按需模型分发**、**对上游漂移的运行时自适应**。

---

## 1 项目定位与总体设计

### 1.1 要解决的问题

MinerU 官方分发形态是 PyPI wheel + `pip install`，隐含三个假设：机器上有 Python、安装位置固定、模型下到用户目录。对"给非技术用户一个压缩包，双击就能用"的场景，这三个假设全部不成立：

| 官方形态的假设 | 在便携场景下的后果 |
|---|---|
| 宿主已有 Python | 用户机器可能没有，或版本不对、被 PYTHONPATH 污染 |
| 安装路径固定 | pip 生成的 `Scripts\*.exe` 把绝对 `python.exe` 路径写死，换个盘符即失效 |
| 模型/缓存写用户目录 | 换机器要重下 2 GB，卸载留垃圾 |

整合包的解法是把 MinerU 变成一个**自包含的根目录**：`runtime/`（解释器）+ `data/`（模型与全部可写路径）+ `output/`（产物），根目录整体可移动、可拷贝、可删除。

### 1.2 三条设计红线

从代码与注释中可以明确提炼出三条贯穿全项目的约束，它们是理解所有实现取舍的前提：

1. **上游源码零改动**。`runtime/python/Lib/site-packages/mineru/**` 与 `docvortex/**` 只读（`skills/mineru-portable/SKILL.md` §11 明列为红线）。所有定制只存在于 `app/` 这一层。
2. **仓库不含可再生资产**。解释器（47 MB）、依赖（约 900 MB）、模型（约 2.1 GB）全部不入库，仓库仅 87 KB；由首启流程补齐。
3. **入口脚本纯 ASCII**。所有 `.bat` / `.ps1` 只输出英文，中文界面一律由 Python 层打印——这是对 cmd.exe 按 OEM 代码页（简中为 936/GBK）解析批处理这一历史包袱的规避。

### 1.3 资产分层

| 层级 | 内容 | 体积 | 来源 | 是否入库 |
|---|---|---|---|---|
| 代码层 | `app/`、`scripts/`、`skills/`、`*.bat`、`requirements.lock.txt` | 87 KB | 人工编写 | 是 |
| 运行时层 | `runtime/python/`（CPython 3.12.15） | 约 47 MB | python-build-standalone | 否 |
| 依赖层 | `site-packages` | 约 900 MB 下载 | 清华/阿里 PyPI 镜像 | 否 |
| 模型层 | ONNX 小模型（0.9 GB）+ 版面 VLM GGUF（1.2 GB） | 约 2.1 GB | ModelScope | 否 |
| 数据层 | `data/{logs,temp,hf-cache,ms-cache,gradio,appdata,...}`、`output/` | 运行期增长 | 运行时生成 | 否 |

---

## 2 目录与文件总览

### 2.1 文件清单

| 文件 | 行数 | 层次 | 职责 |
|---|---:|---|---|
| `启动MinerU.bat` | 67 | 入口 | 中文名双击入口；与下一行**逐字节相同**（已 diff 验证） |
| `Start-MinerU.bat` | 67 | 入口 | ASCII 名入口，便于命令行/脚本调用 |
| `scripts/bootstrap_python.ps1` | 161 | 引导 | 步骤 0：下载并解压便携 CPython（此时尚无 Python 可用） |
| `app/env_setup.py` | 150 | 环境 | 路径常量、9 个可写目录、约 20 个环境变量的单点定义 |
| `app/pkg_info.py` | 277 | 清单 | 模型/依赖清单、就绪判定、档位偏好、上游参数探测（单一真相源） |
| `app/bootstrap.py` | 540 | 自举 | 装依赖、下模型、升级、冒烟测试、自写层同步、模型清单比对 |
| `app/launcher.py` | 717 | 交互 | 横幅、菜单、WebUI/解析向导/命令行/自检/补齐/升级六个动作 |
| `app/cli.py` | 90 | 转发 | 把 7 个官方命令名映射为"包内解释器 + 模块入口"调用 |
| `app/uikit.py` | 108 | 终端 | 按窗口宽度安全折行，规避 Windows 控制台的整行换行规则 |
| `app/bin/*.bat`（7 个） | 各 14 | 外壳 | 7 个命令的便携 shim，统一转 `app/cli.py` |
| `requirements.lock.txt` | 125 | 资产 | **120 个**依赖的精确版本（README 写的 112 已过期） |
| `skills/mineru-portable/SKILL.md` | 319 | 文档 | 官方 Agent Skill 的便携适配版（调用形式、档位、隐私、红线） |
| `.gitignore` | 66 | 分发 | 定义"哪些可再生、不入库"的分发边界 |
| `README.md` | 178 | 文档 | 用户手册（版本号已滞后于代码，见 §6.3） |
| `LICENSE` | 57 | 法务 | MinerU Open Source License（Apache 2.0 + 附加条款） |

### 2.2 调用关系

```
用户双击 / 拖文件
      │
      ▼
Start-MinerU.bat ────(无 runtime)────► scripts\bootstrap_python.ps1
      │                                      │ 下载 tar.gz → tar.exe 解压
      │◄─────────────────────────────────────┘ → runtime\python\python.exe
      ▼
runtime\python\python.exe app\launcher.py  [%* 透传拖入的文件路径]
      │
      ├─ env_setup.apply_env()      环境隔离（PATH / TEMP / APPDATA / MINERU_HOME…）
      ├─ uikit.install()            接管 builtins.print
      ├─ bootstrap.ensure_ready()   缺依赖→pip，缺模型→cli.py models download
      └─ 菜单循环 [0..6]
             ├─[1] cli.py mineru-kit webui …
             ├─[2] cli.py mineru-kit parse …
             ├─[3] cmd /k（PATH 已含 app\bin）
             ├─[4] 自检（9 段）
             ├─[5] bootstrap.install_deps / install_models
             └─[6] bootstrap.upgrade_mineru → smoke_test → sync_self_layer → check_model_catalog
```

`app/bin/*.bat` 是同一链路的旁路入口：`mineru-kit.bat` → `runtime\python\python.exe app\cli.py mineru-kit …`，供命令行与 Agent 使用。

---

## 3 逐文件剖析

### 3.1 `Start-MinerU.bat` / `启动MinerU.bat`（入口层）

结构极简，但每一行都对应一个具体的 Windows 坑：

| 代码 | 作用 | 原因 |
|---|---|---|
| `chcp 65001` | 切控制台到 UTF-8 | 让后续 Python 的中文输出不乱码 |
| `cd /d "%~dp0"` | 切到脚本所在盘与目录 | 双击时工作目录可能是 `System32` |
| `set PYTHONUTF8/IOENCODING/NOUSERSITE/DONTWRITEBYTECODE` | 解释器行为约束 | 宿主环境不可信；不在包内生成 `__pycache__` |
| `set "PYTHONPATH="` `set "PYTHONHOME="` | 清空 | 宿主机若设了这两个变量，便携解释器会去加载外部包甚至直接启动失败 |
| `if not exist runtime\python\python.exe` | 触发步骤 0 | 唯一的"先有鸡还是先有蛋"环节 |
| `python.exe app\launcher.py %*` | 移交控制权 | `%*` 使"把 PDF 拖到 bat 上"成为可能 |

两个文件内容完全相同，命名差异只为兼容"某些终端对中文路径支持不好"的场景——这是一个成本极低、收益明确的冗余设计。

值得注意的是注释里记录的编码事故：**UTF-8 多字节序列会吞掉行尾 CRLF，把下一行粘进注释**，表现为 `'m' 不是内部或外部命令`。以及另一个 cmd 解析陷阱：括号块内未加引号的 `)` 会提前闭合块，报 `". was unexpected at this time."`。这类注释的可维护价值高于代码本身。

### 3.2 `scripts/bootstrap_python.ps1`（引导层）

**为什么必须是 PowerShell**：这是全流程唯一"还没有 Python"的阶段，只能用系统自带能力。选 PowerShell 而非 curl/Expand-Archive，是因为要用 `Invoke-WebRequest` 的进度显示与 `tar.exe`（Win10 1803+ 自带 bsdtar，能解 `.tar.gz`）。

实现要点：

1. **版本钉死**：`3.12.15` + 发布标签 `20261003`，与 `requirements.lock.txt` 头部记录的 `CPython 3.12.15` 对齐。
2. **三级源回退，国内优先**：南京大学镜像 → 中科大镜像 → GitHub Releases。
3. **体积哨兵**：`$MinBytes = 40000000`。镜像站对大文件常返回 HTML 错误页或截断流，`Invoke-WebRequest` 却不报错；用"≥ 40 MB"这一条廉价断言把这类假成功挡掉。
4. **重试式删除**：`Remove-Tree` 最多重试 5 次、退避 200 ms×i。注释点明了真实原因——刚下载/刚解压的目录树会被索引器、Defender 或回收站拦截层短暂占用，静默失败会在包里留下 45 MB 垃圾。
5. **原子替换**：先解到 `_cache\stage`，校验 `stage\python\python.exe` 存在，再 `Move-Item` 到 `runtime\python`。避免半解压状态被误认为"已安装"。
6. **自验证**：`python.exe -c "import sys; print(sys.version...)"` 必须退出码 0，否则视为失败并清理。
7. **零残留**：结束后删除 `_cache`，失败也删。

安全边界：只校验体积与"能运行"，**没有哈希/签名校验**。在镜像站被投毒或中间人场景下不设防，属于已知取舍（见 §6.2）。

### 3.3 `app/env_setup.py`（环境层，150 行）

整个便携性的地基。核心是三个函数：

**(1) `build_env()` —— 一次构造完整子进程环境**

```python
path_parts = [ROOT/"app"/"bin", PYTHON_DIR, PYTHON_DIR/"Scripts"]
env["PATH"] = os.pathsep.join(path_parts + [原有 PATH])
```

顺序即优先级，`app/bin` 必须排在 `Scripts` 之前。这是全项目最关键的一行设计：`Scripts\*.exe` 由 pip 生成、内嵌安装时的绝对路径，换目录即失效；`app/bin` 的 shim 走 `%~dp0..\..` 相对路径，搬移后仍可用。用 PATH 优先级而非删除/改写，实现了"两种入口共存、优先用可搬移的那种"。

环境变量分四组：

| 组 | 变量 | 目的 |
|---|---|---|
| MinerU | `MINERU_HOME`→`data/`、`MINERU_MODEL_SOURCE=modelscope`、`MINERU_LANG=zh` | 把全部运行期状态锚定在包内 |
| Python | `PYTHONUTF8`、`PYTHONIOENCODING`、`PYTHONNOUSERSITE`、`PYTHONDONTWRITEBYTECODE` | 隔离宿主 site-packages，不污染包 |
| 零足迹 | `TEMP/TMP`、`HF_HOME`、`HUGGINGFACE_HUB_CACHE`、`MODELSCOPE_CACHE`、`GRADIO_TEMP_DIR`、`APPDATA`、`LOCALAPPDATA` | 临时文件、三类模型缓存、Gradio 产物、配置全落包内 |
| 遥测关闭 | `GRADIO_ANALYTICS_ENABLED`、`HF_HUB_DISABLE_TELEMETRY`、`MODELSCOPE_TELEMETRY`、`DO_NOT_TRACK` | 离线/隐私优先 |

其中重定向 `LOCALAPPDATA` 还顺带把 Intel/NVIDIA 驱动的 shader 缓存（写在 `LocalAppData` 的兄弟目录 `LocalLow`）也收进包内——注释明确指出这一点，说明作者实际验证过 GPU 路径。

最后显式 `pop` 掉 `PYTHONPATH`/`PYTHONHOME`/`PYTHONSTARTUP`：`env = os.environ.copy()` 会把宿主污染带进来，仅靠 bat 里 `set` 是不够的（若从已污染的 shell 启动 bat，或经 `cli.py` 二次分发）。

**(2) `ensure_dirs()` —— 自愈**

9 个 `data/` 子目录在每次 `build_env()` 时 `mkdir(parents=True, exist_ok=True)`。这让"拷贝到新机器"无需任何初始化，也让用户误删缓存目录后能自动恢复。

**(3) `path_is_ascii()` / `vlm_path_blocker()` —— 把平台限制编码进代码**

`VLM_TIERS = ("flash", "standard", "advanced")`。llama.cpp 的 Windows 原生库无法打开非 ASCII 路径的模型文件，会抛 `RuntimeError: No mapping for the Unicode character exists in the target multi-byte code page.`。项目没有试图绕过，而是把这个事实变成三个函数：判定、生成人话解释、在启动器里自动降级。

> 注意：判定对象是**包路径**，不是被解析文档的路径。文档放中文目录完全没问题——这一点在 README 与 SKILL.md 中都被反复强调，因为它是用户最容易误判的地方。

**(4) `find_free_port(7860, 60)`**：从 7860 起扫 60 个端口，用 `SO_REUSEADDR` + `bind` 探测。避免 7860 被占时 WebUI 启动失败。

### 3.4 `app/pkg_info.py`（清单层，277 行）

定位是**单一真相源**：`launcher.py`（展示）与 `bootstrap.py`（补齐）都从这里取判断，避免"改了一处忘了另一处"。

**(1) 资产清单**

```python
SMALL_MODEL_DIR = data/models/MinerU-4_models_onnx
SMALL_MODEL_FILES = 8 项  # Layout 1 + MFR 1 + OCR 3 + Table 3
VLM_MODEL_DIR   = data/models/MinerU2.5-Pro-2605-1.2B-GGUF
VLM_MODEL_FILES = 2 项    # 主模型 Q8_0 + mmproj 视觉投影
REQUIRED_MODULES = 6 项   # mineru / onnxruntime / mineru_llama_cpp / gradio / cv2 / docvortex
MINERU_VERSION = "4.1.3"
```

清单口径对齐上游 `mineru/model/registry.py`，并且要求 VLM 目录下存在上游的完成标记 `.mineru_complete`——否则 MinerU 自己仍会判定"未就绪"并重新下载。这是"判断标准必须与上游一致，而不是自己以为齐了"的典型体现。

**(2) 档位偏好：`.tier_choice` 与 `.partial`**

这一段是设计密度最高的地方。问题：`basic` 用户的常态是"小模型在、VLM 故意不装"，如果拿"模型不齐"当询问条件，他每次启动都会被问一遍要不要下 VLM。

解法：把**偏好**与**完备性**解耦，单独记一个文件 `data/models/.tier_choice`：

- 首行：`basic` / `standard`
- 可选第二行：`partial` —— 表示"明知缺件也照样用"，重启只做静默提示，不再追问

文件放在 `data/models/` 下，随模型一起被拷贝/清理；内容极小（一行）。

**(3) 就绪判定分级**

```python
models_ready()          -> (small_ready, vlm_ready)
models_ready_for(tier)  -> tier=="basic" ? small : (small and vlm)
everything_ready()      -> deps_ready() and models_ready_for("standard")
```

**没有"全局就绪"这一个概念**，只有"对某个档位是否就绪"。这个抽象让后续所有判断（要不要下载、要不要询问、界面开几档）都能一行表达。

**(4) 上游漂移探测：把"版本号"换成"反射"**

MinerU 4.1 把 WebUI 的档位上限参数从 `--api-server-tier` 改名为 `--tier`，并把 `advanced` 拆成独立一档（旧的 `standard` 放四档，新的 `standard` 只放三档）。项目没有记版本号，而是：

```python
# 探查参数名：看 webui 命令的 typer 参数声明
inspect.signature(upstream_webui.webui_cmd).parameters
    -> param.default.param_decls  里找 "--api-server-tier" / "--tier"

# 反查取值：看上游档位映射表
from mineru.types import TIERS_BY_SERVER_TIER
for ceiling, covered in TIERS_BY_SERVER_TIER.items():
    if tuple(covered) == wanted: return ceiling
```

`webui_tier_args()` 的行为是"任一环拿不准就返回空列表"——退化成上游默认值，而不是猜一个可能错的参数。这是**宁可少传，不可传错**的稳健取向。

### 3.5 `app/bootstrap.py`（自举层，540 行）

**(1) 依赖安装：三套计划 × 三个镜像**

```python
plans = [
    (["-r", LOCK_FILE],              "锁定表"),        # 精确复现
    ([本地 mineru-*.whl],             "包内 wheel"),    # 防 PyPI 撤回
    ([f"mineru=={MINERU_VERSION}"],   "指定版本"),      # 兜底
]
for args, label in plans:
    for index in (tuna, aliyun, pypi):
        if _pip(args, index) == 0 and pkg_info.deps_ready(): return True
```

设计要点：

- **判定成功用 `deps_ready()` 而不是 pip 退出码**。pip 可能"部分成功"，退出码 0 但关键模块仍缺。
- 每次尝试前 `importlib.invalidate_caches()`：新装的包在同一 `site-packages`，不清缓存 `find_spec` 看不见。
- 先 `pip install --upgrade pip`：老 pip 解析新 wheel 元数据可能出错。
- `--extra-index-url https://pypi.org/simple`：国内镜像未收录的包兜底到官方。
- 失败向下降级而非直接退出：锁定表装不上就试 wheel，再试单包。

**(2) 模型下载：交给上游自己**

```python
cli.py mineru-kit models download --tier <tier>
```

不自己写下载器，而是调用上游命令——因为**模型仓库名、文件清单、断点续传逻辑都在上游**，复制一份就会漂移。自举层只负责"判断缺不缺"和"决定下哪一档"。

**(3) 升级：pip 之后的三个收尾动作**

这是全项目最"反直觉"也最有价值的模块。升级不是"pip 装完就完事"，因为自写层有两处常量是照上游当时的样子写死：

- `pkg_info.MINERU_VERSION` —— 依赖兜底安装的目标版本；
- `requirements.lock.txt` —— 自举的第一个安装计划，逐项钉死版本。

若不同步，下次"补齐依赖"会把刚升上去的版本**降级回旧版**。

三个收尾动作：

| 步骤 | 函数 | 做什么 | 捕获什么失败 |
|---|---|---|---|
| 1 冒烟测试 | `smoke_test()` | 把 `cli.COMMANDS` 里 7 个命令入口对应的模块逐个 `import` | 上游改了模块路径——pip 查不出，但菜单会当场失灵 |
| 2 自写层同步 | `sync_self_layer()` | 字符串替换 `MINERU_VERSION` 行 + 同步进程内副本 + `pip freeze` 重生成锁定表 | 锁定表里出现本地路径 |
| 3 模型清单校验 | `check_model_catalog()` | 起子进程问上游"你期望哪些仓库和权重文件"，与 `pkg_info` 清单双向比对 | 上游换了模型仓库/新增权重 |

细节值得单独说：

- **冒烟测试在独立子进程里跑**，超时 600 s。用子进程而非当前进程，是因为失败的 import 可能留下半初始化状态，污染启动器本身。
- **`pip freeze` 里 `name @ file:///...` 必须改写回 `name==ver`**。本地 wheel 安装的包会留下本机绝对路径，换台机器就装不上——锁定表的可移植性被专门照顾到了。
- **反向比对**：不仅报告"新版新增了什么"，也报告"本包登记但新版已不认（可清理）"。`WEIGHT_SUFFIXES` 只取 `.onnx/.gguf/.pth/.safetensors/.bin`，把 registry 里登记的一堆 `.yml` 排除在比对之外，否则全是误报。
- **失败可回退**：冒烟不通过时，`action_upgrade()` 直接询问"是否现在自动回退到旧版本"。

**(4) `ensure_ready()`：询问抑制状态机**

```python
if skip_requested(argv):            return True            # MINERU_SKIP_SETUP=1
chosen, partial = read_tier_choice()
if chosen: tier = chosen                                   # 已表达偏好，不再问
if 依赖齐 and models_ready_for(tier): return True          # 常用路径，零开销
if chosen is None and tier_chooser and ask_if_missing:
    tier = tier_chooser(); write_tier_choice(tier)          # 只问这一次
... 装依赖 → 下模型
```

关键洞察：询问条件是 **`chosen is None`（从没选过）且"当前档位不够用"**，而不是"模型不全"。后者会导致 basic 用户每次启动都被追问。

`ask_if_missing=False` 用于无人交互场景：把文件拖到 bat 上时 `argv` 全是路径，`launcher.main()` 判定 `headless=True`，跳过询问、直接按"中文路径→basic / 英文路径→standard"的默认档位处理——顺带在中文路径下省掉 1.2 GB 的无用下载。

### 3.6 `app/launcher.py`（交互层，717 行）

**(1) 版本号：运行时读元数据，不写死**

```python
def current_version():
    return pkg_info.mineru_version() or pkg_info.MINERU_VERSION
```

`pkg_info.MINERU_VERSION` 只在元数据读不到时兜底。因此升级后横幅与窗口标题自动跟随，不依赖任何文件被改写。窗口标题用 `ctypes.windll.kernel32.SetConsoleTitleW` 补上版本——因为 bat 里那行 `title` 必须保持纯 ASCII。

**(2) 硬件探测：问真正会被使用的那个组件**

```python
subprocess.run([LLAMA_SERVER, "--list-devices"])  # 过滤以 "Vulkan" 开头的行
```

不查注册表、不读驱动信息，直接问包内 `llama-server.exe`——得到的才是实际可用设备。无设备时不报错，只提示"自动回落到 CPU，功能不受影响，只是慢一些"。

**(3) WebUI 档位：按"装了什么"决定广告几档**

```python
def webui_full_tiers(): return small and vlm and path_is_ascii()
```

注释记录了两个被否决的方案，信息量很大：

- **不在启动前问用户**：界面里本来就有档位滑块，再问一遍会把选项从 4 个砍成 2 个，装全了模型的人反而找不到 standard。
- **不用上游 `--tier auto`**：它只看硬件不看模型——CPU 机器即使 VLM 装齐也只放开两档，GPU 机器只有小模型也放开四档（一选就报模型未就绪）。

于是启动器只决定"上限"，具体选哪档留给界面。

**(4) `resolve_tier()`：自动降级而非报错**

所选档位需要 VLM 但路径非 ASCII 时，打印冲突说明 → 自动改用 `basic` → 写回偏好文件 → 继续执行。**不中断用户任务**，这是便携包的基调。

**(5) 解析向导 `action_parse()`**

- 支持多文件/文件夹、拖动入窗、带引号路径（`strip_quotes`）
- 输入解析先 `replace('"',' ').replace("'"," ")` 再 split，规避"拖进来带空格路径"的经典问题
- 逐个 `path.exists()` 校验，不存在的跳过并警告
- 输出格式三选一：`markdown`（图片 base64 内联）/ `zip`（推荐）/ `middle_json`
- 序号与名称都接受（`{"1":"markdown"}.get(raw, raw)`），避免习惯敲 `zip` 的人被静默改成默认值

**(6) 自检 `action_selfcheck()`：9 段**

| # | 检查项 | 关键点 |
|---|---|---|
| 1 | 便携解释器 | 路径、存在性、`sys.version` |
| 2 | mineru 版本 | `importlib.metadata.version` |
| 3 | 6 个关键依赖 | 逐个 `__import__`，打印异常类型与消息 |
| 4 | 模型 | 逐文件列出缺失项，专门检查 `.mineru_complete` |
| 5 | 路径隔离 | 6 个变量是否都 `startswith(ROOT)`，不达标标 `包外 !` |
| 6 | 路径字符集 | 是否纯 ASCII，非 ASCII 时打印完整解释 |
| 7 | 硬件与加速 | CPU 核数、`MINERU_DEVICE_MODE`、Vulkan 设备、ONNX providers |
| 8 | WebUI 档位参数 | 探到的参数名 + 两种情况下实际传的参数与界面档位 |
| 9 | 官方复核 | 调 `mineru-kit models verify --tier standard` |

第 5 段尤其值得借鉴：**自检不是"我觉得配好了"，而是逐条断言"路径确实落在包内"**。

### 3.7 `app/cli.py`（转发层，90 行）+ `app/bin/*.bat`

映射表与 wheel 的 `entry_points.txt` 一一对应：

| 命令 | 模块.属性 |
|---|---|
| `mineru` | `mineru.cli.main:main` |
| `mineru-kit` | `mineru.kit.main:main` |
| `mineru-api` | `mineru.kit.commands.api_server:main` |
| `mineru-models-download` | `mineru.kit.commands.models:download_main` |
| `mineru-openai-server` | `mineru.kit.commands.vlm_server:main` |
| `mineru-router` | `mineru.kit.router.cli:main` |
| `mineru-webui` | `mineru.kit.commands.webui:main` |

三个技术点：

1. **`sys.argv = [name, *rest]` 重置**。Typer/Click 从 `sys.argv` 取参数，不改写的话子命令会看到 `cli.py` 这个文件名而报错。
2. **返回值归一**：`return result if isinstance(result, int) else 0`，保证退出码可信。
3. **`_warn_if_vlm_unavailable()`**：命令行直调时若"中文路径 + VLM 档位"，提前打印人话警告，否则用户只会看到原生库的 `No mapping for the Unicode character...`，完全看不出是路径问题。

`app/bin/*.bat` 是 7 个 14 行的同构 shim：设 `ROOT=%~dp0..\..` → 设 4 个 Python 变量 → 调 `cli.py <命令名> %*`。它们的存在意义是给"不进 shell 的人"和 Agent 一个稳定入口，同时把 `Scripts\*.exe` 排除在推荐路径之外。

### 3.8 `app/uikit.py`（终端层，108 行）

**这是一个 108 行的 bug 规避，也是一个很好的"读平台行为"样本。**

问题：Windows 控制台有一条少见规则——**某一行显示宽度正好等于窗口列数时，会额外多换一次行**。实测记录：67 列窗口下，一条正好 67 格的中文提示后面凭空多一个空行，之后每一行整体漂一格。首启菜单里正好占满整行的行有 5 条（52/63/66/67/71 列），用户只要把窗口调成这几个宽度就会中招。

对策：

- `display_width()`：CJK 按 `east_asian_width ∈ {W, F}` 记 2 列
- `wrap_line()`：折到 `width - 1` 列以内，永远碰不到那条规则；按字符边界断（不劈开汉字）；`NO_START` 做最简禁则（`。，、）` 不落行首）；纯 ASCII 分隔线直接截断不折成两条
- `install()`：替换 `builtins.print`，只改 `print` 不动 `sys.stdout`——子进程直通输出与 `input()` 提示符不受影响

代价被明确量化：**窗口 ≥ 72 列时最长行 71 列，`wrap_line` 原样返回，输出与改造前逐字节相同**。也就是说这个改动只在窄窗口生效，零回归风险。这种"给出不变量"的注释质量在同类项目里少见。

### 3.9 资产与文档

**`requirements.lock.txt`**：120 条精确版本，头部记录生成环境（Windows AMD64 / CPython 3.12.15）与两种使用方式。它是 `bootstrap.install_deps()` 的第一计划，也是升级时被自动重写的对象。

**`skills/mineru-portable/SKILL.md`**（319 行，11 节）：官方 Agent Skill 的便携适配版，去掉了安装/升级步骤，改成包内调用形式，并补充了三条本包特有知识：

1. **`<KIT>` 定位协议**：4 步判定（写死的 `KIT_ROOT` → `../../启动MinerU.bat` → `../../app/bin/mineru-kit.bat` → 问用户，不许猜）
2. **有状态文档库（doclib）路线不可用**：`mineru server start` 后台 worker 报 `sqlite3.OperationalError: attempt to write a readonly database`，已排除权限/只读属性/文件系统/脏数据/SQLite 本身，结论是"服务进程内部缺陷"。因此 Agent 只能走无状态的 `mineru-kit parse` 或 `api-server`。
3. **MAX_PATH 260 字符硬边界**：WebUI 下载 zip 要经 `.bundle-*` 临时目录中转，比 `.html` 多 25 字符，长标题 PDF 必中；实测 **259 字符可写、260 必失败**；`\\?\` 前缀无效（CPython 的 `open()`/`zipfile` 走 CRT）。给出三级处置：直接去 `output/gradio/<任务>/` 取文件 → 开长路径 → 缩短安装路径。

这份文档的价值在于：它把"实现层踩过的坑"沉淀成了"Agent 可执行的规则"，包括隐私红线（默认全本地、`--remote` 须显式同意）、不要动 `site-packages`、`flash` 不作为最终阅读质量。

**`.gitignore`**：不是常规忽略表，而是**分发策略声明**。头部写明"仓库 ≈ 3.6 MB（含 whl）/ 87 KB（不含 whl），完整包 ≈ 2.6 GB"，并把 runtime、模型、缓存、doclib 运行期状态（含 PID 与 `server_id`，可能泄露本机路径）逐项排除。

---

## 4 端到端启动时序

| 阶段 | 执行者 | 触发条件 | 典型耗时 | 失败处理 |
|---|---|---|---:|---|
| 0 引导解释器 | PowerShell | `runtime\python\python.exe` 不存在 | 30 s ~ 数分钟 | 三级源重试；失败提示改用离线全量包，退出码 1 |
| 1 环境构造 | `env_setup.build_env()` | 每次启动 | < 10 ms | 目录创建失败即抛错（不可恢复） |
| 2 依赖检查 | `pkg_info.missing_modules()` | 每次启动 | 约 0.2 s（6 次 `find_spec`） | 缺则进入阶段 3 |
| 3 依赖安装 | `bootstrap.install_deps()` | 缺模块 | 首次约 900 MB | 3 计划 × 3 镜像，全失败则中止并给出 `MINERU_SKIP_SETUP=1` 绕行方案 |
| 4 模型检查 | `pkg_info.models_ready_for(tier)` | 依赖齐后 | 10 次 `is_file()` | 缺则进入阶段 5 |
| 5 模型下载 | `bootstrap.install_models()` | 档位所需模型缺失 | 0.9 GB / 2.1 GB | 可断点续传；失败可在菜单 [5] 重试 |
| 6 交互 | `launcher.main()` | 环境就绪 | — | 无交互参数时进菜单，有路径参数时直接解析 |

**幂等性**：阶段 0/3/5 都有"已就绪即跳过"的前置判断，全量包或已补齐的包在阶段 2/4 就以毫秒级返回。第 6 阶段之后的所有动作（自检、补齐、升级）也都是可重复执行的。

**首启的真实路径**（按代码推演）：bat 发现无解释器 → PowerShell 下载 → `launcher.main()` → `apply_env` → `uikit.install` → `set_console_title` → `ensure_ready` 发现缺依赖且 `chosen is None` → 弹档位选择（standard/basic）→ 写 `.tier_choice` → 打印环境报告 → pip 装依赖 → `models download` → 进入菜单。

---

## 5 关键机制小结

| 机制 | 实现手法 | 解决的真实问题 |
|---|---|---|
| 可搬移 | 全相对路径 + `app/bin` 优先于 `Scripts` + `cli.py` 转发 | pip 入口脚本内嵌绝对路径 |
| 零足迹 | 单点 `build_env()` 重定向 10 余个环境变量 | 换机重下、卸载留垃圾、污染宿主 |
| 幂等自举 | 先检查后下载，成功判据用"功能可用"而非"命令退出码" | 重复下载、假成功 |
| 按需分发 | 档位 → 模型清单 → 下载计划 的三级映射 | 2 GB 全量包对 basic 用户是浪费 |
| 偏好记忆 | `.tier_choice` + `.partial` 标记 | 每次启动被追问 |
| 上游漂移 | typer 参数反射 + 档位映射表反查 + 探测失败则不传 | 上游改名/改语义导致启动崩 |
| 升级安全 | 冒烟测试 + 自写层同步 + 模型清单双向比对 + 可回退 | 升级后降级回去、菜单失灵 |
| 编码防线 | bat/ps1 纯 ASCII + `chcp 65001` + `PYTHONUTF8` + Python 层打印中文 | GBK 解析吞 CRLF、中文乱码 |
| 终端健壮 | 折到 `width-1` 列 + 禁则 + 零回归不变量 | 整行宽度导致的空行与错位 |
| 优雅降级 | 非 ASCII 路径 → 自动 basic；无 Vulkan → 回落 CPU | 环境不满足时不是报错而是可用 |

---

## 6 工程质量评价

### 6.1 值得借鉴的部分

1. **注释写"为什么"，且带实测数据**。如 67 列换行规则、259/260 字符边界、`'m' 不是内部命令` 的成因、`Remove-Tree` 重试的三种占用来源。这类注释在半年后仍然有效，是代码库最耐久的资产。
2. **把平台约束编码成可判定函数**。`path_is_ascii()` / `vlm_path_blocker()` / `find_free_port()` 把"环境可能不满足"变成可分支的条件，而不是散落在文档里的告诫。
3. **拒绝版本号分支，改用运行时探测**。`upstream_webui_tier_flag()` 直接看 typer 参数声明，`upstream_ceiling_for()` 反查映射表。这是对"上游会改名"这一必然事件的结构性应对，而不是打补丁。
4. **单一真相源**。资产清单只在 `pkg_info.py` 出现一次；命令入口表只在 `cli.py` 出现一次（连 `smoke_test` 都从它派生）。
5. **失败判据选"能力"而非"过程"**。`deps_ready()` 而非 pip 退出码；`models_ready_for()` 而非下载命令退出码。

### 6.2 局限与风险

| 风险 | 位置 | 说明 | 严重度 |
|---|---|---|---|
| 解释器无完整性校验 | `bootstrap_python.ps1` | 仅校验 ≥ 40 MB + 可运行，无 hash/签名。镜像投毒或截断流理论上可绕过 | 中 |
| 自写层靠字符串替换同步 | `sync_self_layer()` | `text.replace('MINERU_VERSION = "4.1.3"', ...)`，一旦该行格式变动（加注释、改引号）就静默失效，只留一条 `[注意]` | 中 |
| 全局替换 `builtins.print` | `uikit.install()` | 影响本进程内所有库的 `print`（含第三方）；对 `sys.stdout.write` 直写无效 | 低 |
| `os.system("cls")` 清屏 | `launcher.main()` | 丢失滚动历史，用户无法回看上次解析的报错 | 低 |
| 冒烟测试只验 import | `smoke_test()` | 模块能导入 ≠ 命令能跑；参数改名这类问题仍需人工点一遍 | 中 |
| 仅 Windows | 全项目 | `.bat`、`ctypes.windll`、`System32\tar.exe`、PowerShell、`CREATE_NO_WINDOW` | 设计如此 |
| doclib 缺陷未修 | 上游 | SQLite 只读错误被文档化为"已知缺陷"，用户需绕行 `mineru-kit parse` | 中（体验） |
| VLM 路径限制 | llama.cpp | 非 ASCII 路径只能用 basic；这是打包形态的固有限制 | 高（但已缓解） |
| 升级不改上游行为 | — | 若新版要求更高 Python（如 3.13），便携解释器需重下，当前流程不覆盖 | 中 |

### 6.3 文档一致性缺陷（实测）

| 项 | 文档说法 | 代码/资产实际 | 影响 |
|---|---|---|---|
| 版本号 | `README.md` 标题「MinerU **4.0.10** 便携版」；`SKILL.md` 写「对应 MinerU 4.0.10」 | `pkg_info.MINERU_VERSION = "4.1.3"`，`requirements.lock.txt` 头部亦为 4.1.3 | 用户按 4.0.10 的参数名排查会走弯路 |
| 依赖数量 | `README.md`「**112** 个依赖的版本锁定表」 | 锁定表实际 **120** 条 | 轻微，但说明 lock 重生成后未回写 README |
| 许可证文件名 | `README.md` 目录树写 `LICENSE-MinerU.md` | 仓库实际为 `LICENSE` | 分发者可能漏放许可证副本，触及 MinerU 的署名义务 |
| 构建步骤 | README 写「取 `mineru-4.0.10-py3-none-any.whl`」 | 应为 4.1.x | 按文档自建会得到旧版 |

这些不一致恰好印证了项目自身注释里的警告——"`pkg_info.MINERU_VERSION` 与 `requirements.lock.txt` 是照当前版本写死的"，但 README 是第三处需要同步、却没有被 `sync_self_layer()` 覆盖的地方。**建议把 README 的版本号也纳入 `sync_self_layer()` 的替换清单**，否则每次升级都会积累一处漂移。

另有一处设计张力：README 声称"整包可搬移"，但 `data/models/.tier_choice` 记录的是**路径相关**的偏好（中文路径下 standard 不可用会自动降级并写入 basic）。把包从中文路径移到英文路径后，偏好仍是 `basic`，用户需要手动进菜单 [5] 才会补下 VLM。`resolve_tier()` 有降级写入，但没有反向的"路径变好了、主动提示可升级"逻辑。

---

## 7 对衍生版本（如 CUDA 加速版）的复用要点

> 以下为基于本仓库结构的移植建议，不涉及本仓库改动。

这套外壳的价值在于**与推理后端解耦**：`env_setup` / `pkg_info` / `uikit` / `cli` 四层几乎可以原样复用，需要动的只有三处。

**(1) 设备与后端开关** — `env_setup.build_env()`

当前代码从不设置 `MINERU_DEVICE_MODE`（自检里显示为"未设置 → 自动"）。CUDA 版应在此注入 `MINERU_DEVICE_MODE=cuda`，并按需追加 `CUDA_VISIBLE_DEVICES`、`ORT_CUDA_*` 等。

**(2) 依赖集合** — `requirements.lock.txt` + `pkg_info.REQUIRED_MODULES`

`onnxruntime` 需换成 `onnxruntime-gpu`（版本必须与本机 CUDA/cuDNN 匹配）；`mineru_llama_cpp` 需换成带 CUDA 后端的构建。`REQUIRED_MODULES` 建议增加一条对 GPU provider 的断言（如 `torch.cuda.is_available()` 或 `onnxruntime.get_available_providers()` 含 `CUDAExecutionProvider`），否则"依赖齐了但没有 GPU 后端"会被误判为就绪。

**(3) 自检与降级** — `launcher.action_selfcheck()` 第 7 段

现有逻辑是"探测 Vulkan → 无则回落 CPU"。CUDA 版应改为四级判定：CUDA 可用 → 用 GPU；CUDA 不可用但 Vulkan 可用 → 回落 Vulkan；都不可用 → 回落 CPU 并**明确告知性能差异**；同时校验驱动版本下限（CUDA 驱动向下兼容，但 cuDNN 与 ORT 版本窗口很窄）。

**(4) 需要新增的两个机制**

- **DLL 随包分发**：CUDA 版必须把 `cudart`、`cublas`、`cudnn` 等运行库放进包内（或 `site-packages/nvidia/*/bin`），并把该目录加入 `PATH`。`env_setup` 的 `DATA_SUBDIRS` 模式可直接复用于此。
- **显存探测与档位联动**：`webui_full_tiers()` 目前只判断"模型在不在 + 路径是否 ASCII"。GPU 版应叠加"显存是否够跑 VLM"，否则用户会在显存不足时选中 standard 然后 OOM。可以复用 `vulkan_devices()` 的"问真实组件"思路——直接跑一次最小推理探测，而不是读硬件规格。

**(5) 不建议改动的部分**

`uikit`、`cli` 的 argv 重写、`bin/*.bat` 的 `%~dp0..\..`、`ensure_ready` 的询问抑制状态机、`_regenerate_lockfile` 的 `@ file://` 改写——这些都与后端无关，重写只会引入新 bug。

---

## 8 附录

### A. 模型权重清单

| 仓库 | 文件 | 用途 |
|---|---|---|
| `OpenDataLab/MinerU-4_models_onnx` | `Layout/PP-DocLayoutV2/inference.onnx` | 版面分析 |
| | `MFR/pp_formulanet_plus_m/PP-FormulaNet_plus-M.onnx` | 公式识别 |
| | `OCR/paddleocr/ch_PP-OCRv6_tiny_det_infer.onnx` | 文本检测 |
| | `OCR/paddleocr/ch_PP-OCRv6_small_rec_infer.onnx` | 文本识别 |
| | `OCR/paddleocr/seal_PP-OCRv4_det_infer.onnx` | 印章检测 |
| | `Table/slanet-plus.onnx` | 表格结构 |
| | `Table/unet.onnx` | 表格分割 |
| | `Table/PP-LCNet_x1_0_table_cls.onnx` | 表格分类 |
| `jinzhenj/MinerU2.5-Pro-2605-1.2B-GGUF` | `MinerU2.5-Pro-2605-1.2B-Q8_0.gguf` | 版面 VLM 主模型 |
| | `mmproj-MinerU2.5-Pro-2605-1.2B-Q8_0.gguf` | 视觉投影 |

VLM 仓库还需上游的 `.mineru_complete` 标记才算就绪。

### B. 档位与依赖关系

| 档位 | 需要模型 | 约体积 | 备注 |
|---|---|---:|---|
| `flash` | ONNX 小模型 | 0.9 GB | 需 VLM 原生库可用（`VLM_TIERS` 含 flash） |
| `basic` | ONNX 小模型 | 0.9 GB | 中文路径下唯一可用档 |
| `standard` | 小模型 + VLM | 2.1 GB | 默认推荐 |
| `advanced` | 小模型 + VLM | 2.1 GB | 仅多花算力 |

### C. 关键常量速查

| 常量 | 值 | 位置 |
|---|---|---|
| `MINERU_VERSION` | `4.1.3` | `pkg_info.py` |
| `VLM_TIERS` | `("flash","standard","advanced")` | `env_setup.py` |
| `TIER_ORDER` | `("flash","basic","standard","advanced")` | `pkg_info.py` |
| `PIP_INDEXES` | tuna → aliyun → pypi | `bootstrap.py` |
| CPython | `3.12.15` / `20261003` / ≥ 40 MB | `bootstrap_python.ps1` |
| WebUI 端口 | 7860 起，最多试 60 个 | `env_setup.find_free_port` |
| 折行上限 | `console_width() - 1`，≥ 72 列时不生效 | `uikit.py` |
| 长路径硬边界 | 259 可写 / 260 必失败 | `SKILL.md` §9 |

### D. 命令对照

| 场景 | 入口 |
|---|---|
| 双击 / 拖文件 | `启动MinerU.bat`、`Start-MinerU.bat` |
| 默认菜单 | 回车 = `[1] WebUI` |
| 不进菜单直接解析 | `runtime\python\python.exe app\cli.py mineru-kit parse <输入> -o output --tier basic -f zip` |
| 批处理 shim | `app\bin\mineru-kit.bat parse …` |
| 单跑首启自举 | `app\bootstrap.py --tier standard` |
| 跳过自举 | `MINERU_SKIP_SETUP=1` 或 `--skip-setup` |
| 列出可用命令 | `app\cli.py --list` |

---

*本报告基于仓库快照静态分析完成，未执行仓库内的启动脚本与下载流程；文中提及的实测数据（67 列换行、259/260 字符、SQLite 只读错误）均引自代码注释与 `SKILL.md` 的原始记录。*
