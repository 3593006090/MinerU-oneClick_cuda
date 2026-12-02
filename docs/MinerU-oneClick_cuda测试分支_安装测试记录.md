# MinerU-oneClick CUDA 版 · 测试分支安装测试记录

**测试日期**：2026-12-02 18:48 – 19:05（GMT+8）
**测试目录**：`E:\MinerU-oneClick_cuda\MinerU-oneClick_cuda-test`
**测试对象**：`test` 分支（orphan，首次提交 `6e6d2f4`），内容取自 `MinerU-oneClick_cuda\` 工作目录
**测试目的**：在独立副本上完成一次从零首启安装，验证 GPU（CUDA）路线的依赖、模型、算力与 WebUI 是否可用，并记录暴露的问题
**结论**：**安装测试通过**。CUDA 实算、模型完整性、WebUI 启动三项均验证成功，未出现阻断性缺陷。

> **⚠️ 2026-12-02 20:15 更正**：本记录的"通过"是**假阳性**。补做 §5 最后一项（VLM 端到端解析）后发现，standard 档解析任何 PDF 都会因 `kernels-community/activation` 信任校验失败而中断。详见 `MinerU-oneClick_cuda测试分支_修复与复测记录.md` 与本文 §10。

---

## 1 结果摘要

| 指标 | 实测值 |
|---|---|
| 总耗时 | 约 13 分 30 秒（不含人工阅读日志时间） |
| 下载总量 | 约 3.6 GB（依赖 ~1.2 GB + CUDA torch ~0.5 GB 增量 + 模型 3.2 GB） |
| 磁盘占用 | `runtime/` 6.0 GB，`data/` 3.2 GB，合计 **9.2 GB** |
| 运行时 | CPython 3.12.15（python-build-standalone） |
| MinerU | 4.1.3 |
| torch | 2.11.0+cu128 |
| LMDeploy | 0.18.0 |
| CUDA 实算 | 2048×2048 矩阵乘 **11.72 ms/次** |
| WebUI | `http://127.0.0.1:7860`，Gradio 6.33.0，HTTP 200 |

---

## 2 测试环境

| 项 | 值 |
|---|---|
| 操作系统 | Windows（zh-CN） |
| GPU | NVIDIA GeForce RTX 3070，8192 MB，算力 sm_86 |
| 显卡驱动 | 621.40 |
| 驱动支持 CUDA | 13.5（`CUDA UMD Version`） |
| 磁盘 | E 盘剩余 585 GB |
| 安装路径 | 全 ASCII（`E:\MinerU-oneClick_cuda\MinerU-oneClick_cuda-test`） |

路径为纯英文这一点很关键：`env_setup.vlm_path_blocker()` 在非 ASCII 路径 + llama.cpp 引擎组合下会拦截 VLM 档位。本次走 CUDA/LMDeploy 路线，权重由 Python 侧读取，不受该限制。

---

## 3 测试对象的来源

`MinerU-oneClick_cuda-test` 是为测试专门建立的 **git worktree**，不是普通拷贝：

```bash
git -C "E:/MinerU-oneClick_cuda" worktree add --orphan -b test "E:/MinerU-oneClick_cuda/MinerU-oneClick_cuda-test"
```

随后把 `MinerU-oneClick_cuda\` 的全部文件（24 个，含 `app/gpu.py`、`Check-CUDA.bat`、`requirements.gpu.txt` 等未提交改动）复制进去，提交为首个快照 `6e6d2f4`，提交信息为「test 分支初始快照：来自 MinerU-oneClick_cuda 当前工作目录」。

这样做的目的是：安装过程会写入 `runtime/`、`data/` 等大量生成物，放在独立工作树里可以随意折腾，主开发目录 `MinerU-oneClick_cuda\` 与仓库工作区完全不受影响。

> 注：`test` 是 orphan 分支，与 `main` 无共同祖先。`git diff main test` 会呈现全量差异而非增量，这是预期行为。

---

## 4 安装过程

### 4.1 阶段 0：便携 Python 运行时

入口脚本判定 `runtime\python\python.exe` 不存在，自动触发引导器：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\bootstrap_python.ps1
```

**结果**：成功，耗时 **13 秒**，得到 44.4 MB 的 CPython 3.12.15（`cpython-3.12.15+20261003`）。

**异常**：脚本内置的三个下载源中，前两个国内镜像全部失效，实际由第三个（GitHub）兜底：

| 顺序 | 源 | 结果 |
|---|---|---|
| 1 | `mirror.nju.edu.cn`（南大） | **404 Not Found** |
| 2 | `mirrors.ustc.edu.cn`（中科大） | **403 Forbidden** |
| 3 | `github.com`（release） | 成功，44.4 MB |

这意味着每次全新首启都会先白等两次失败请求。详见 §6.1。

### 4.2 阶段 1：Python 依赖

```powershell
runtime\python\python.exe app\bootstrap.py --tier standard --profile cuda
```

依赖解析走清华 PyPI 镜像（`pypi.tuna.tsinghua.edu.cn`，并以 `pypi.org` 作为 extra-index），解析与安装均正常。

首轮安装的包（节选，共约 200 个）：

```
mineru 4.1.3          lmdeploy 0.18.0        gradio 6.33.0
transformers 5.25.0   modelscope 1.40.3      onnxruntime-directml 1.24.4
opencv-python-headless 5.1.0.95               ray 2.60.1
torch 2.12.1（首轮为 PyPI 默认 CPU 版）        torchvision 0.27.1
```

`torch` 首轮从 PyPI 装到的是默认 CPU 构建，这正是 `bootstrap.ensure_cuda_torch()` 要处理的情况——它不信任 pip 的退出码，而是实跑 `torch.cuda.is_available()` 判断。

### 4.3 阶段 2：替换为 CUDA 版 torch

按驱动 CUDA 上限（13.5）选择 PyTorch 源 `https://download.pytorch.org/whl/cu128`，强制重装：

```
Successfully uninstalled torch-2.12.1, torchvision-0.27.1
Successfully installed torch-2.11.0+cu128  torchvision-0.26.0+cu128
[完成] torch.cuda 可用：NVIDIA GeForce RTX 3070（2.11.0+cu128）
```

注意版本从 2.12.1 回落到 2.11.0——这是正常的：cu128 源上可用的最高版本就是 2.11.0，而 `requirements` 约束是 `torch<=2.12.1,>=2.0.0`，两者兼容。

### 4.4 阶段 3：模型权重

档位 `standard`、后端 `cuda`，从 ModelScope 下载 `OpenDataLab/MinerU-4_models_torch@master`（14 个文件）与 `MinerU2.5-Pro-2605-1.2B`。

| 目录 | 体积 |
|---|---|
| `data/models/MinerU-4_models_torch` | 854 MB |
| `data/models/MinerU2.5-Pro-2605-1.2B` | 2.2 GB（`model.safetensors` 单文件 2.31 GB） |
| 合计 | **3.2 GB** |

实测带宽稳定在 30–35 MB/s，2.31 GB 主权重约 1 分 20 秒下完。

下载支持断点续传，中途 Ctrl+C 后重跑同一命令会接着传，不会从头开始。

### 4.5 阶段 4：CUDA 诊断与实算

```powershell
runtime\python\python.exe app\gpu.py --report --bench
```

完整输出：

```
==================================================================
  MinerU GPU 版 —— CUDA 诊断
==================================================================
  部署模式          : cuda（已记录的选择）
  显卡              : NVIDIA GeForce RTX 3070
  显存              : 8192 MB（8.0 GB）
  驱动版本          : 621.40
  驱动支持 CUDA     : 13.5
  PyTorch 源        : https://download.pytorch.org/whl/cu128
  PyTorch           : 2.11.0+cu128（编译时 CUDA 12.8）
  torch.cuda        : 可用 -> NVIDIA GeForce RTX 3070
  设备算力/显存     : sm_86 / 8191 MB
  LMDeploy (VLM)    : 0.18.0
  llama.cpp (回退)  : 已安装
  ONNX 可用后端     : DmlExecutionProvider,CPUExecutionProvider
  GPU 实算测试      : 通过（2048² 矩阵乘 11.72 ms/次）
==================================================================
```

三项关键结论：

1. **CUDA 通道真的在算**，不只是 `import torch` 成功——2048² 矩阵乘有实际计时。
2. LMDeploy 已就位，VLM 可以走 CUDA 而非 llama.cpp 回退。
3. ONNX/DirectML 后端同时存在，即使将来 CUDA 栈出问题，通用模式仍有兜底路径。

### 4.6 阶段 5：WebUI

```powershell
runtime\python\python.exe app\cli.py mineru-kit webui ^
  --server-name 127.0.0.1 --server-port 7860 ^
  --output-dir "E:\MinerU-oneClick_cuda\MinerU-oneClick_cuda-test\output" ^
  --tier advanced
```

约 90 秒后端口就绪，`HTTP 200`，页面标题与内容确认包含 `MinerU` 与 `Gradio`。

`--tier advanced` 的依据是 `launcher.webui_full_tiers()`：小模型与 VLM 均就绪、且引擎为 lmdeploy，故放开全部档位。等价的桌面入口是双击 `Start-MinerU_gpu.bat` 选 `[1] 打开网页界面`。

---

## 5 校验清单

| 校验项 | 方法 | 结果 |
|---|---|---|
| 解释器可执行 | `python -V` | Python 3.12.15 ✅ |
| 依赖完整 | `pkg_info.deps_ready("cuda")` | 通过 ✅ |
| torch 可用 CUDA | `gpu.torch_status()` | RTX 3070 ✅ |
| 真实算力 | 2048² matmul | 11.72 ms ✅ |
| 小模型就绪 | 目录 + 文件校验 | 854 MB ✅ |
| VLM 权重就绪 | 目录 + 文件校验 | 2.2 GB ✅ |
| WebUI 可访问 | `GET /` | HTTP 200 ✅ |
| VLM 端到端解析 | 上传真实 PDF 出 markdown | **未执行** ⚠️ |

最后一项未做：本次测试只到「服务可访问」，没有实际喂一份 PDF 走完「版面分析 → VLM 识别 → markdown 输出」的全链路。首次解析会触发模型加载（数十秒），建议在正式分发前补做一次，用一份含表格与公式的 PDF 验证输出质量。

---

## 6 发现的问题

### 6.1 P1 · Python 运行时镜像源失效

**现象**：`scripts/bootstrap_python.ps1` 的 `$Sources` 前两项均已不可用（南大 404、中科大 403），全靠 GitHub 兜底。

**影响**：功能未受影响（有兜底），但每次首启会多两次失败请求 + 超时等待；若用户网络恰好访问不了 GitHub，整个首启会直接失败——而国内用户访问 GitHub 恰恰是最不稳定的一环。

**建议**：把镜像列表更新为当前可用源，或调整顺序为「可用国内镜像 → GitHub」。改完后建议用 `-Force` 实测三个源各自的可达性。

### 6.2 P2 · WebUI 无法在本环境中脱离会话常驻

**现象**：用 `Start-Process` 以独立进程启动 WebUI（重定向日志、`-WindowStyle Hidden`）时，进程启动后立即消失，日志文件为空、端口未监听；改用工具的后台任务方式则正常。

**另有一处环境冲突**：`Start-Process` 在本机会直接报错——

```
Start-Process : 已添加项。字典中的关键字:"HTTPS_PROXY"所添加的关键字:"https_proxy"
```

原因是宿主同时注入了大小写两份代理变量，而 PowerShell 5.1 的 `Start-Process` 内部环境字典区分大小写。手工 `Remove-Item Env:https_proxy` 后可绕过。

**影响**：属运行环境限制，不是项目缺陷。桌面双击 `Start-MinerU_gpu.bat` 的方式不受影响。

**建议**：文档中不要承诺「命令行方式可后台常驻」，统一指向 `.bat` 入口。

### 6.3 P3 · yapf 缓存删除被安全守卫拦截（噪声）

**现象**：启动日志出现两行：

```
[safe-delete][SAFE_DELETE_FAIL_CLOSED] {"target": "...\\YAPF\\Cache\\0.43.0\\Grammar-py3.12.15.final.*.pickle", "reason": "trash-failed"}
```

**影响**：无。yapf 只是 `mmengine-lite` 的格式化依赖，缓存重建失败不影响任何运行路径。属宿主安全删除策略与第三方库写缓存行为的冲突。

**建议**：无需处理，可在分发说明中提及以免用户误判为安装失败。

---

## 7 复现步骤

全新目录下从零复现，三条命令即可：

```powershell
# ① 便携 Python（约 13 秒 / 44 MB）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\bootstrap_python.ps1

# ② 依赖 + CUDA torch + 模型（约 13 分钟 / 3.6 GB）
runtime\python\python.exe app\bootstrap.py --tier standard --profile cuda

# ③ 校验 + 启动
runtime\python\python.exe app\gpu.py --report --bench
runtime\python\python.exe app\cli.py mineru-kit webui --server-name 127.0.0.1 --server-port 7860 --output-dir "%CD%\output" --tier advanced
```

或直接双击 `Start-MinerU_gpu.bat`，菜单 `[1]` 会自动完成 ②③ 的等价流程。

**耗时参考**：①13 s，②约 13 min（依赖 7 min + torch 替换 4 min + 模型 2 min），③启动 90 s。

---

## 8 清理与回滚

安装产物全部落在测试目录内，删除即彻底卸载，不写注册表、不污染用户目录：

| 目录 | 内容 | 可单独删除 |
|---|---|---|
| `runtime/` | 解释器 + 全部依赖（6.0 GB） | 是，删后下次启动重新引导 |
| `data/models/` | 模型权重（3.2 GB） | 是，删后按档位重下 |
| `data/logs/` `data/temp/` 等 | 运行期产物 | 是，启动自动重建 |
| `output/` | 解析结果 | 是 |

若要连工作树一起移除：

```bash
git -C "E:/MinerU-oneClick_cuda" worktree remove "E:/MinerU-oneClick_cuda/MinerU-oneClick_cuda-test" --force
```

注意 `--force` 会连同未提交的安装产物一起删除，执行前确认 `output/` 里没有需要保留的解析结果。

---

## 9 结论与后续建议

本次安装测试证明：**在当前代码状态下，CUDA 路线的首启流程是完整可用的**——解释器引导、依赖解析、CPU→CUDA torch 的自动替换、按档位下载模型、实算校验、WebUI 启动，六个环节无一失败，且降级策略（CUDA 不可用时回退通用模式）没有被触发，说明 CUDA 判定逻辑本身也是准的。

后续建议按优先级：

1. **修镜像源**（§6.1）——这是唯一可能让新用户直接失败的隐患。
2. **补一次 VLM 端到端解析**（§5 最后一项）——验证 markdown 输出质量，这是用户真正关心的结果。
3. **验证二次启动耗时**——本次只测了首启，而「第二次启动变快」是 CUDA JIT 缓存的核心卖点，需实测确认 `data/cuda-cache/` 生效。
4. **8 GB 显存边界**——advanced 档在 RTX 3070 上可用，但同时运行其他占用显存的程序时可能 OOM，建议在 README 中给出显存建议表。

---

## 10 后续更正（2026-12-02 20:15 补记）

本节不修改上文原始观测，只标注后来被推翻的结论。

| 原记录位置 | 原结论 | 更正 |
|---|---|---|
| 文首「结论」、§9 | 安装测试通过，无阻断性缺陷 | **假阳性**。§5 未做的 VLM 端到端解析，第一次执行即失败（`kernels-community/activation` 信任校验），standard 档实际不可用 |
| §6.1 | 「前两个国内镜像全部失效」 | 两种不同故障：南大 tag 目录**为空**（永久 404）；中科大文件**完好**，是 `Invoke-WebRequest` 默认 UA 被 WAF 判为爬虫（403）。修 UA 即可用 |
| §6.3 | yapf 告警「属噪声，无需处理」 | 确有包外写入：`%LOCALAPPDATA%\Google\YAPF\Cache\`，每次运行新增 ~16 KB。yapf 走系统 API 取目录，环境变量重定向管不到——"零足迹"的唯一漏点 |

缺陷成因、修复代码与复测证据见 `MinerU-oneClick_cuda测试分支_修复与复测记录.md`。
