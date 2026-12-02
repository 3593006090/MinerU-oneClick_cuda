# MinerU-oneClick CUDA 便携版

在 Windows x64 上用 [MinerU](https://github.com/opendatalab/MinerU) 把 PDF、图片、Office 文档转成 Markdown。**免安装、整包可搬移、首启自动补齐组件**，不改动 MinerU 任何源码。

仓库里有两套互不干扰的便携包，共用同一套实现思路，但推理后端不同：

| 目录 | 小模型 | 版面 VLM | 适合谁 |
| --- | --- | --- | --- |
| [`MinerU-oneClick-CUDA/`](MinerU-oneClick-CUDA) | Torch + CUDA | LMDeploy + CUDA | 有 NVIDIA 显卡，要让 WebUI 真正跑在 GPU 上 |
| 仓库根目录（`启动MinerU.bat`） | ONNX + DirectML | llama.cpp | 无独显，或只想走 CPU 路线 |

---

## 一、如何使用

### 1. 先选对包

先跑一条命令看有没有 NVIDIA 卡：

```bat
nvidia-smi
```

- 能打印出显卡型号和 `CUDA Version`（新驱动叫 `CUDA UMD Version`）→ 用 **`MinerU-oneClick-CUDA/`**。
- 提示"不是内部或外部命令"、或只有核显 → 用**仓库根目录**的 CPU 版。

选错的代价：有 N 卡却用 CPU 版，等于白扔显卡；用 CUDA 包但机器没有 N 卡，包会自动降级到 ONNX/llama.cpp 继续可用（此时不会去下 2.5 GB 的 torch），只是白配置一次。

### 2. CUDA 版：第一次启动

1. 把 `MinerU-oneClick-CUDA` 整个文件夹解压到**短英文路径**，例如 `D:\Tools\MinerU_gpu`（别放 OneDrive、别放带空格的中文深层目录）。
2. 双击 **`启动MinerU_gpu.bat`**（等价入口 `Start-MinerU_gpu.bat`）。双击后允许 PowerShell 运行。
3. 全程联网等它装完，中途关窗口会重来（已完成的步骤下次会跳过）。
4. 首启会**问一次**用 `standard` 还是 `basic`，之后记住不再问。8 GB 显存推荐 `standard`。
5. 菜单出现后输入 `1` 打开 WebUI，浏览器访问 <http://127.0.0.1:7860>。

首次启动实际干了四件事，约 13 分钟（实测千兆宽带），装完占用约 6–8 GB：

| 步骤 | 内容 | 体积 | 来源 |
| --- | --- | --- | --- |
| 0 | 便携 CPython 3.12.15 | 约 45 MB | 中科大 / GitHub |
| 1 | `mineru[full]`（Torch + LMDeploy 及其依赖） | 约 1.2 GB | PyPI 国内镜像 |
| 2 | 把 torch 换成 CUDA 版 | 约 2.5 GB | download.pytorch.org |
| 3 | 模型权重（按档位） | basic 约 1 GB / standard 约 2–3 GB | ModelScope |

装完后菜单长这样，`[1]`–`[7]` 是七个动作：

```
  [1] 打开网页界面 (WebUI)      ← 推荐，拖拽文件即可解析
  [2] 解析文件（命令行向导）
  [3] 打开 MinerU 命令行
  [4] 环境自检 / 模型校验
  [5] 检查并补齐缺失组件（依赖 + 模型）
  [6] 升级 MinerU（只换程序，不动模型）
  [7] CUDA 诊断（显卡 / 驱动 / 实算测试）
  [0] 退出
```

### 3. 日常使用

**网页界面（推荐）**：菜单 `[1]` → 拖入 PDF → 档位选 `standard` → 解析。结果落在包的 `output\`，每个任务一个子文件夹；界面里选「图片与 Markdown 分离」会得到 `markdown.md` + `images\`，选「单文件」则图片以 base64 内联进正文。

**拖拽直解析**：把 PDF 直接拖到 `启动MinerU_gpu.bat` 的图标上，跳过菜单直接进解析向导，档位默认取上次选择，回车即可。

**命令行**：先确认可用命令，再调用；`app\cli.py` 是转发壳，写法与官方 `mineru-kit` 完全一致。

```bat
runtime\python\python.exe app\cli.py --list

rem 解析单份 PDF，指定页范围与档位
runtime\python\python.exe app\cli.py mineru-kit parse D:\docs\a.pdf -p 1-10 -o output\a --tier standard --format markdown

rem 查显卡 / torch / 运行时的官方诊断
runtime\python\python.exe app\cli.py mineru-kit hardware info --json

rem 换端口开 WebUI
runtime\python\python.exe app\cli.py mineru-kit webui --server-port 7863 --tier advanced
```

**CPU 版**：双击根目录 `启动MinerU.bat`，菜单为 `[0]`–`[6]`（没有 `[7]`），其余操作一致。根目录的 `安装MinerU.bat` 是 4.0.10 时期的 `install_portable.ps1` 安装器，只做文件复制与首次环境准备，普通使用不需要它。

### 4. 怎么确认真的在用 CUDA

双击 `诊断CUDA.bat`（等同菜单 `[7]`），只看这两行：

```
torch.cuda      : 可用 -> NVIDIA GeForce RTX 3070
GPU 实算测试    : 通过（2048² 矩阵乘 11.9 ms/次）
```

第二行是**真的跑一次矩阵乘并计时**，不是"import 成功"就算过。两行都通过说明 CUDA 通道就绪；再确认菜单 `[4]` 自检里 VLM 引擎显示的是 `LMDeploy` 而不是 `llama.cpp`，`standard` 档才是在这张卡上算。

> 别被 `ONNX 可用后端: DmlExecutionProvider` 误导。Windows 上 ONNX 小模型走 DirectML 是上游设计，与 CUDA 是两条并存的通道；CUDA 是否生效只认上面两行。

---

## 二、各个文件的作用

### 仓库根目录（CPU 版）

| 文件 | 作用 |
| --- | --- |
| `启动MinerU.bat` / `Start-MinerU.bat` | CPU 版入口，两个文件逐字节相同；纯 ASCII，避免 cmd 按 GBK 解析中文注释时串行 |
| `安装MinerU.bat` / `Install-MinerU.bat` | 旧版安装器外壳，仅调用 `scripts\install_portable.ps1` 复制文件，不写注册表 |
| `app/launcher.py`（722 行） | CPU 版交互菜单、横幅、自检、补齐、升级 |
| `app/bootstrap.py`（569 行） | 依赖与模型的自举安装，含三套安装计划与三镜像回退 |
| `app/pkg_info.py`（292 行） | "环境/模型是否就绪"的唯一判定源 |
| `app/env_setup.py`（158 行） | 环境隔离：把 TEMP、缓存、APPDATA 全部重定向进包内 |
| `app/hardware.py`（98 行） | 早期 CUDA 探测模块，仅被根目录这版引用 |
| `app/cli.py`（90 行） | 7 个官方命令 → 模块入口的转发壳 |
| `app/uikit.py`（108 行） | 控制台输出保险：按窗口宽度安全折行 |
| `app/bin/*.bat` | 7 个命令壳（`mineru`、`mineru-kit`、`mineru-api`、`mineru-webui`、`mineru-router`、`mineru-models-download`、`mineru-openai-server`） |
| `scripts/bootstrap_python.ps1` | 下载便携 CPython（在还没有 Python 时运行） |
| `scripts/install_portable.ps1` | 旧版安装器的复制逻辑（40 行） |
| `requirements.lock.txt` | CPU 版锁定表，`pip freeze` 结果式，120 个包逐个钉死 |
| `skills/mineru-portable/SKILL.md` | 给 Agent 用的操作说明 |

### `MinerU-oneClick-CUDA/` —— 本仓库的主角

| 文件 | 作用 |
| --- | --- |
| `启动MinerU_gpu.bat` / `Start-MinerU_gpu.bat` | CUDA 版入口（73 行，二者逐字节相同）。设置 UTF-8、清空 `PYTHONPATH`/`PYTHONHOME`、缺解释器时调 PowerShell、`%*` 透传以支持拖文件 |
| `诊断CUDA.bat` / `Check-CUDA.bat` | 只读诊断入口，不改任何文件、不装任何东西 |
| `README.md` | CUDA 版完整说明：安装、排障、CUDA 如何接上、13 条 FAQ |
| `requirements.gpu.txt` | 声明式依赖清单，内容只有一行 `mineru[full]==4.1.3`；**不钉 torch**，因为 torch 的 CUDA 变体必须与本机驱动匹配 |
| `LICENSE` | MinerU 官方许可证，再分发须保留 |
| `.gitignore` | 分发用忽略规则，防止把模型、缓存、运行时提交进仓库 |

### `MinerU-oneClick-CUDA/app/` —— 全部自写逻辑（2 821 行 Python）

| 文件 | 行数 | 作用 | 出问题时的症状 |
| --- | --- | --- | --- |
| `launcher.py` | 790 | 交互菜单、横幅、自检 `[4]`、补齐 `[5]`、升级 `[6]`、CUDA 诊断 `[7]` | 菜单不显示、选项无效 |
| `bootstrap.py` | 668 | 首启自举：`full → torch → 基础包` 三级安装、CUDA torch 替换、按档下模型、升级同步 | 依赖装不上、装完 CUDA 仍不可用 |
| `gpu.py` | 519 | 显卡/显存/驱动探测、按驱动上限选 PyTorch 源、`torch.cuda` 校验、2048² 实算基准 | 选错 torch 源、诊断数字不对 |
| `pkg_info.py` | 416 | 单一真相源：模型清单、关键依赖、档位偏好、`.gpu_profile` / `.tier_choice` 读取、"就绪"判定 | 明明装好了却说缺件 |
| `env_setup.py` | 216 | 环境隔离 + 后端选择（`MINERU_MODEL_SMALL_BACKEND` / `MINERU_MODEL_VLM_ENGINE`）、`USE_HUB_KERNELS=0` | 中文路径异常、缓存写到包外、解析被联网校验打断 |
| `uikit.py` | 108 | 终端折行保险：规避 Windows "整行宽度等于窗口列数时多换一行" | 菜单排版错位（不影响功能） |
| `cli.py` | 104 | 命令转发壳，并在 CUDA 不可用 / VLM 无法加载时提前告警 | 命令行报原生库错误而无提示 |
| `app/bin/*.bat` | 7 个，各 14 行 | 7 个命令外壳，走 `%~dp0..\..` 相对路径，搬移后仍有效 | 命令找不到或指向旧路径 |

> 为什么要有 `app/bin` 和 `cli.py` 两套：pip 生成的 `Scripts\*.exe` 把安装时的 `python.exe` 绝对路径写进了自身，换个盘符就失效。`env_setup` 让 `app/bin` 排在 `Scripts` 之前，所以两种入口共存，优先用可搬移的那种。

### `MinerU-oneClick-CUDA/scripts/` 与 `skills/`

| 文件 | 作用 |
| --- | --- |
| `scripts/bootstrap_python.ps1`（171 行） | 全流程唯一"还没有 Python"的阶段。下载 CPython 3.12.15 → 用 ≥40 MB 挡住镜像错误页 → `tar.exe` 解压 → 自验证。必须保持纯 ASCII |
| `skills/mineru-portable-gpu/SKILL.md` | 给 Agent 的操作说明，含本包的路径约定与诊断口径 |

### 目录：首次启动后才出现

| 路径 | 说明 |
| --- | --- |
| `runtime/python/` | 便携解释器与全部 site-packages，删了会自动重下 |
| `data/models/` | 模型权重。CUDA 模式为 `MinerU-4_models_torch` + safetensors，通用模式为 `..._onnx` + GGUF，两套不通用 |
| `data/models/.tier_choice` | 记住你选的档位，避免每次重复询问 |
| `data/models/.download_ok` | 上次下载完成的档位记录 |
| `data/.gpu_profile` | 本机部署模式（`cuda` / `generic`），装过一次 CUDA 栈后不再重判 |
| `data/temp` `data/logs` | 临时文件与运行日志（排障先看这里） |
| `data/hf-cache` `data/ms-cache` | HuggingFace / ModelScope 缓存 |
| `data/gradio` | WebUI 临时产物 |
| `data/appdata` `data/localappdata` `data/LocalLow` | 被重定向进包内的三个系统目录，保证"删文件夹即卸载" |
| `data/torch-cache` `data/cuda-cache` `data/numba-cache` | PyTorch / CUDA JIT / numba 编译缓存 |
| `output/` | 解析结果默认输出目录 |

### `docs/`

| 文件 | 内容 |
| --- | --- |
| `MinerU-oneClick便携整合包_技术报告.md` | CPU 版原项目的逐文件剖析、启动时序、关键机制 |
| `MinerU-oneClick_cuda测试分支_安装测试记录.md` | 首启安装的实测记录 |
| `MinerU-oneClick_cuda测试分支_修复与复测记录.md` | 三处缺陷的定位、修法与复测数据 |

---

## 三、注意事项

### 环境与路径

1. **不需要装 CUDA Toolkit**。CUDA 运行时随 PyTorch wheel 一起装在包内，只要有 NVIDIA 驱动。单独装 Toolkit 不会更快，反而可能因版本不一致添乱。
2. **路径要短、要英文**。`D:\Tools\MinerU_gpu` 这类最稳。CUDA + LMDeploy 路线本身不受中文路径影响，但一旦回退到 llama.cpp（无 N 卡、或 lmdeploy 装失败）就只认纯 ASCII 路径，包会自动降级为 basic 档并提示。
3. **不要放 OneDrive / 网络盘 / 同步目录**。模型与 torch 有几十万个文件，同步进程会拖死首启，且长路径容易撞 260 字符上限。
4. **整包可以搬移、改名，但别单独挪内部目录**。`runtime/`、`app/`、`scripts/` 的相对位置是硬约定，单独移动其中一个会直接找不到解释器。

### 磁盘与网络

5. **预算约 6–8 GB**：依赖 1.2 GB + CUDA torch 2.5 GB + 模型 1–3 GB，另加解压时的临时占用。C 盘紧张就把包放 D 盘。
6. **首启必须联网，中途别关窗口**。真断了重跑即可：解释器、依赖、模型各自有完成标记，已完成的步骤会跳过。
7. **下载慢是正常的**。PyTorch 官方源在国内直连较慢，2.5 GB 可能占掉大部分时间；依赖与模型走国内镜像。想让 torch 走别的 CUDA 版本，设 `MINERU_TORCH_INDEX=https://download.pytorch.org/whl/cu126` 再启动。
8. **离线部署**：先在一台能联网的机器上完整跑一次首启（跑到菜单出现），再把整个文件夹拷到目标机器——所有组件都已在包内，目标机器无需联网。

### 显存与档位

9. **8 GB 显存跑 `standard` 可用**（实测 15 页含公式表格的论文 30.5 s、360 行 Markdown、约 0.5 页/秒），但同时开游戏或浏览器可能 OOM。OOM 时降 `basic` 档，或用 `-p "1-10"` 分页解析。
10. **4–6 GB 显存先用 `basic`**。诊断会给显存警告，别忽略。
11. **换档位要重下模型**。`basic` 与 `standard` 的 VLM 不是同一套文件，切档会触发补下；旧档模型留着不删，切回去就不用再下。

### 可以忽略的日志

12. `[TM][ERROR] Warm-up for 8320 tokens failed with status 6`
    LMDeploy 的 TurboMind 为 8320 token 上下文预热 KV cache，8 GB 卡预分配不足就会打这条，随后按实际显存缩容继续跑。**判据**：只要后面出现 `VLM Predict` 进度条就是正常的。
13. 两行 `[safe-delete][SAFE_DELETE_FAIL_CLOSED] ... YAPF\Cache\...`
    `mmengine` 依赖的 yapf 每次运行重建语法缓存，旧文件被宿主安全删除策略拦下，不影响使用。

### 一个已默认关闭的坑

14. **`kernels-community/activation` 信任校验**。`transformers` 5.x 推理时会去 huggingface.co 取融合算子，取之前要联网验证发布方，国内网络（含代理 502）打不通，上游没兜住这个异常，整条解析直接失败。本包已设 `USE_HUB_KERNELS=0` 走纯 torch 实现，代价是少几个融合算子（约一两成速度）。换到能直连 HF 的机器上，启动前设 `USE_HUB_KERNELS=1` 可恢复。

### 维护

15. **升级用菜单 `[6]`，不要手改 `app/` 里的版本号**。升级只换程序文件，模型与 `output` 不动，并且会做冒烟测试、同步版本号、复核 CUDA 栈；冒烟没过可以回退旧版。
16. **换机器 / 卸载**：删掉整个文件夹即可，不写注册表、不装服务。唯一残留是 `%LOCALAPPDATA%\Google\YAPF\` 下几个 pickle（每份约 16 KB）——yapf 用系统 API 取缓存目录，不认环境变量重定向，这是"零足迹"唯一没覆盖到的角落，手工删掉即可。
17. **别把 `runtime/`、`data/`、`output/` 提交进 git**。包内 `.gitignore` 已挡，整仓库另有一层忽略规则。

### 合规

18. **MinerU 是带附加条款的开源许可证**（基于 Apache 2.0）：MAU ≤ 1 亿且月收入 ≤ 2000 万美元时商用免费；**若基于 MinerU 向第三方提供在线服务，必须在界面或公开文档显著位置标明使用了 MinerU**。再分发请保留 `LICENSE`。

---

## 文档与版本

- [CUDA 版完整说明：安装、排障、CUDA 如何接上](MinerU-oneClick-CUDA/README.md)
- [便携整合包技术报告](docs/MinerU-oneClick便携整合包_技术报告.md)
- [安装测试记录](docs/MinerU-oneClick_cuda测试分支_安装测试记录.md)
- [缺陷修复与复测记录](docs/MinerU-oneClick_cuda测试分支_修复与复测记录.md)

**已验证环境**：Windows x64 / RTX 3070 8 GB / 驱动 621.40（驱动 CUDA 上限 13.5）/ MinerU 4.1.3 / torch 2.11.0+cu128 / LMDeploy 0.18.0。

**版本说明**：本仓库曾发布 `cuda-portable-v1.0.0`（另一套独立实现，入口 `Start-MinerU-CUDA.bat`，带 `settings.json` 与设备模式切换）。当前版本以同一目标重写：入口改为 `启动MinerU_gpu.bat`，CUDA 是否生效由一次真实矩阵乘判定，并修掉了首启镜像源 UA、推理时联网校验两处阻断问题。旧实现仍可在 git 标签 `cuda-portable-v1.0.0` 中取用。

本项目基于 [artless-artist/MinerU-oneClick](https://github.com/artless-artist/MinerU-oneClick) 的 Windows 便携部署方案，使用 [OpenDataLab MinerU](https://github.com/opendatalab/MinerU) 的官方包。便携 CPython 来自 [astral-sh/python-build-standalone](https://github.com/astral-sh/python-build-standalone)（PSF 许可）；PyTorch / LMDeploy / llama.cpp 各遵循自身许可证。
