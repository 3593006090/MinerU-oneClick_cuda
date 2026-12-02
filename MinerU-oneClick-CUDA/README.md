# MinerU 4.1.3 GPU 版（Windows x64 / NVIDIA CUDA）

MinerU：把 PDF / 图片 / Word / PPT / Excel 等文档转成结构化 Markdown，便于 AI 解析的开源项目。上游：<https://github.com/opendatalab/MinerU>

本包是便携整合包（参考 `artless-artist/MinerU-oneClick` 的结构与实现方法）的 **CUDA 变体**：同样免安装、整包可搬移、首启自动补齐组件、不含任何对 MinerU 源码的修改——区别在于它把 MinerU 切到**真正走 CUDA 的推理路径**，WebUI 里选 standard 档就是 GPU 在算。

> 只想快速上手、或想知道每个文件干什么：看[仓库根目录的 README](../README.md)，那里按「如何使用 / 各个文件的作用 / 注意事项」三部分写。本文件保留完整细节（实现原理、13 条 FAQ、升级机制）。

## 与 CPU 版的差别

| | CPU 版 | 本包（GPU 版） |
|---|---|---|
| 小模型后端 | ONNX（Windows 上是 DirectML） | **Torch + CUDA**（`MINERU_MODEL_SMALL_BACKEND=torch`） |
| 版面 VLM 引擎 | llama.cpp（Vulkan/CPU） | **LMDeploy + CUDA**（`MINERU_MODEL_VLM_ENGINE=lmdeploy`） |
| 模型格式 | ONNX + GGUF | Torch 权重 + safetensors |
| 依赖体积 | 约 900 MB | 约 2.5 GB（CUDA 版 torch 自带 CUDA 运行时） |
| 中文路径 | 只能 basic 档（llama.cpp 限制） | **不受限**（LMDeploy 走 Python 侧读权重） |
| 无 NVIDIA 卡时 | 正常使用 | 自动降级为通用模式，仍可使用 |
| 菜单 | [0]–[6] | [0]–[7]，新增 **[7] CUDA 诊断** |

> 一句话：CPU 版是"能在 Windows 上跑"，本包是"在 NVIDIA 卡上用 CUDA 跑，且跑不动时不会骗你"。

## 前置条件

1. **NVIDIA 显卡 + 驱动**。装驱动即可，**不需要单独装 CUDA Toolkit**——CUDA 运行时随 PyTorch wheel 一起装在包内。
   - 用 `nvidia-smi` 确认驱动正常；右上角 `CUDA Version` 是本机驱动支持的**上限**。
   - 包会按这个上限自动选 PyTorch 源：≥12.8 → `cu128`，≥12.6 → `cu126`，≥12.4 → `cu124`，≥12.1 → `cu121`，≥11.8 → `cu118`。
2. **显存 ≥ 6 GB**（standard 档）。8 GB 可跑 standard；4–6 GB 建议先用 basic 档，包会在诊断里给出警告。
3. **Windows 10 1803+**（需要自带 `tar.exe`）。
4. **路径建议纯英文且较短**。CUDA 路线对中文路径已不敏感，但整包放在 `D:\Tools\MinerU_gpu` 这类短英文路径下最省事（回退到 llama.cpp 时仍要求纯 ASCII）。

## 快速开始

1. 把整个文件夹解压到任意目录（建议纯英文路径）。
2. 双击 **`启动MinerU_gpu.bat`**（等价入口：`Start-MinerU_gpu.bat`）。
3. 首次启动会依次自动完成：
   - 下载便携 CPython 3.12.15（约 45 MB）
   - 安装 `mineru[full]`（Torch + LMDeploy，走国内镜像）
   - **从 PyTorch 官方源重装 CUDA 版 torch**（约 2.5 GB，直连 download.pytorch.org）
   - 按档位下载模型（basic 约 1 GB / standard 约 2–3 GB，ModelScope；Torch 权重通常比 ONNX 略大）
   - 首次会问一次用 standard 还是 basic，之后记住，不再重复问
4. 弹出菜单后输入 `1` 打开网页界面，在界面里把档位选到 **standard** 或 **advanced**，拖文件进去即可。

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

也可以直接把 PDF 拖到 `启动MinerU_gpu.bat` 上，跳过菜单直接解析。

## 怎么确认"真的在用 CUDA"

三种办法，从快到彻底：

**(1) 双击 `诊断CUDA.bat`**（等价于菜单 [7]）。它会打印部署模式、显卡/显存/驱动、驱动支持的上限、torch 编译时的 CUDA 版本、`torch.cuda` 是否可用，最后跑一次 **2048×2048 GPU 矩阵乘**——能算出毫秒数才算通。

**(2) 看 WebUI 的日志**。standard 档解析时，日志里会出现 `VLM Predict`；同时用任务管理器看 GPU 占用（`nvidia-smi -l 1` 最直观，应该能看到显存被占几个 GB）。

**(3) 命令行复核**：

```bat
runtime\python\python.exe -c "import torch;print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
runtime\python\python.exe app\cli.py mineru-kit hardware info --json
```

第一条应输出 `True` 与显卡型号。若输出 `False`，说明装的是 CPU 版 torch 或驱动不匹配——菜单 [5] 会重装。

> **别被 `ONNX 可用后端: DmlExecutionProvider` 误导**。Windows 上 ONNX 小模型走 DirectML 是上游的设计，改不了也不用改；CUDA 跑的是另一条通道（Torch 小模型 + LMDeploy VLM）。所以诊断里出现 `Dml` 只说明"小模型的 ONNX 引擎有 DirectML 兜底"，CUDA 是否生效**只看 `torch.cuda` 与 `GPU 实算测试` 两行**。

## CUDA 是怎么接上的（实现说明）

MinerU 4.1 在 Windows 上的默认组合是 **ONNX/DirectML + llama.cpp**，这条路线**不走 CUDA**；官方文档给出的 CUDA 路线是「`mineru[full]` + CUDA 版 PyTorch」。本包就是把这条路线固化成"首启自动完成"，并补上三件官方没替你做的事：

1. **后端选择显式化**。`app/env_setup.py` 在启动每个 MinerU 子进程时注入
   `MINERU_MODEL_SMALL_BACKEND=torch` 与 `MINERU_MODEL_VLM_ENGINE=lmdeploy`。
   上游的规则是"显式指定的后端缺依赖就报错，不会静默改用另一种"，所以本包先查依赖再决定传什么：lmdeploy 没装成功就自动改传 `llama-cpp`，不会让 WebUI 一进 standard 档就崩。
2. **CUDA torch 的替换与验证**。`app/bootstrap.py` 在 `pip install` 成功后**不信任退出码**，而是真的跑一次 `torch.cuda.is_available()`；失败则按驱动上限选源重装，再失败就降级为通用模式并明确告知——而不是留一个"看起来是 GPU 版"的空壳。
3. **按后端下模型**。Torch 后端的小模型是 `MinerU-4_models_torch`，VLM 是 safetensors（`MinerU2.5-Pro-2605-1.2B`）；通用模式才是 `..._onnx` 与 `...-GGUF`。`app/pkg_info.py` 因此把"就绪"做成带 profile 参数的判断，两种格式互不误判。

零足迹原则同样保留：`TEMP`、`HF_HOME`、`MODELSCOPE_CACHE`、`APPDATA`、`CUDA_CACHE_PATH`、`TORCH_HOME` 全部重定向进包内，删文件夹即卸载。

## 目录结构

```text
MinerU-oneClick-CUDA/
├─ 启动MinerU_gpu.bat        # 一键入口（中文名，方便双击）
├─ Start-MinerU_gpu.bat      # 同上（ASCII 名，方便命令行/脚本调用）
├─ 诊断CUDA.bat              # CUDA 诊断（中文名）
├─ Check-CUDA.bat            # 同上（ASCII 名）
├─ README.md                 # 本文件
├─ LICENSE                   # MinerU 官方许可证（再分发请保留）
├─ requirements.gpu.txt      # 声明式依赖清单（mineru[full]）
├─ .gitignore                # 分发用忽略规则，避免模型/缓存入库
│
├─ app/                      # 启动器与自检（纯 Python，可读可改）
│  ├─ launcher.py            #   交互菜单、横幅、自检 [4]、补齐 [5]、升级 [6]、CUDA 诊断 [7]
│  ├─ bootstrap.py           #   首启自举：装依赖 + 装 CUDA torch + 下模型 + 升级
│  ├─ pkg_info.py            #   所需环境与模型的检查结果（按后端区分）
│  ├─ env_setup.py           #   环境隔离 + 后端选择（Torch / LMDeploy）
│  ├─ gpu.py                 #   显卡/驱动探测、PyTorch 源选择、CUDA 实算验证
│  ├─ uikit.py               #   控制台输出保险：按窗口宽度安全折行
│  ├─ cli.py                 #   命令行转发壳（含 CUDA 未生效警告）
│  └─ bin/*.bat              #   mineru / mineru-kit / mineru-api 等命令外壳
│
├─ scripts/
│  └─ bootstrap_python.ps1   # 步骤 0：下载便携 CPython（纯 ASCII，只输出英文）
│
├─ skills/
│  └─ mineru-portable-gpu/   # Agent Skill（已适配本包）
│     └─ SKILL.md
│
├─ runtime/python/           # 便携解释器（首启自动下载，不入库）
├─ data/                     # 全部可写数据（模型/日志/临时/缓存，不入库）
│  ├─ models/                #   模型权重（首启自动下载，不入库）
│  └─ .gpu_profile           #   本机部署模式（cuda / generic）
└─ output/                   # 解析结果默认输出到这里（不入库）
```

## 升级 MinerU

菜单 **[6]**：只替换上游程序文件，模型、`output` 里的结果、档位设置都不动。升级后自动做四件事：

1. **冒烟测试**：把 7 个命令入口逐个 import 一遍，撞出"新版改了模块结构"这类 pip 查不出的问题；
2. **同步自写层**：`pkg_info.MINERU_VERSION`、`requirements.gpu.txt` 里的 `mineru[full]==` 版本、README 里的版本号、`requirements.freeze.txt` 冻结表；
3. **校验模型清单**：问新版"你期望哪些模型仓库"，与本包判断的目录比对；
4. **复核 CUDA 栈**：确认升级没把 torch 换回 CPU 版。

若冒烟测试没过，可以直接回退到旧版本。

## 常见问题

**Q: 报了 `Torch not compiled with CUDA enabled` / `torch.cuda.is_available()` 是 False**
装的是 CPU 版 torch（PyPI 默认就是 CPU 版）。菜单 [5] 会从 PyTorch 官方源重装；也可手动：
```bat
runtime\python\python.exe -m pip install --force-reinstall "torch>=2.7.0,<3" torchvision --index-url https://download.pytorch.org/whl/cu128
```

**Q: 显卡驱动很新，为什么还装 cu128 而不是最新版？**
因为 PyTorch 只发布到某个 CUDA 版本为止，且**新驱动向下兼容**：cu128 的 wheel 在更高版本驱动上照常工作。盲目追新反而装不到 wheel。想强制指定：设 `MINERU_TORCH_INDEX=https://download.pytorch.org/whl/cu126`。

**Q: `nvidia-smi` 不是内部或外部命令**
驱动没装，或不在 PATH（常见于只装了精简驱动）。本包会判为"无可用 NVIDIA"，自动走通用模式；装好驱动后重开窗口即可。

**Q: standard 档报显存不足 / 进程被杀**
降档到 basic，或用 `-p "1-10"` 分页解析；也可在 WebUI 里把档位调回 basic。8 GB 卡跑 standard 时避免同时开游戏/浏览器。

**Q: 报 `Could not find cudart64_*.dll` / `cublas64_*.dll`**
说明当前 torch 不是 CUDA 版（或安装被截断）。先跑菜单 [5] 重装；若仍缺失，安装与驱动匹配的 [CUDA Runtime](https://developer.nvidia.com/cuda-downloads)（**Runtime 即可，不必装完整 Toolkit**），重开窗口再试。

**Q: 提示 lmdeploy 装不上，包还能用吗**
能。`lmdeploy` 是软依赖：装不上会自动改用 llama.cpp 做 VLM（GPU 加速改由 Vulkan 提供，CUDA 只用于小模型），菜单 [4] 会如实显示当前引擎。

**Q: 以前用 CPU 版，模型要重下吗**
要。Torch 后端用 `MinerU-4_models_torch` + safetensors，与 ONNX/GGUF 不是一套文件。菜单 [5] 会按当前后端补下对应格式；旧的 ONNX/GGUF 可以留着（切回通用模式时用得上）。

**Q: 中文路径能用吗**
CUDA + LMDeploy 路线可以（权重由 Python 侧读取）。只有回退到 llama.cpp 时受限于原生库，需要纯 ASCII 路径——此时包会自动降级为 basic 档并提示。

**Q: 解析完成但下载 zip 失败**
Windows 260 字符路径上限（WebUI 下载要经 `.bundle-*` 临时目录中转）。文件其实已生成在 `output\gradio\<任务目录>\`，直接去取 `markdown.md` + `images/` 即可；或开启系统长路径支持，或把包移到更短的路径。

**Q: 报 `Kernel repository 'kernels-community/activation' could not verify publisher trust status`**
本包已默认规避（`USE_HUB_KERNELS=0`）。这是 `transformers` 5.x 想在推理时从 huggingface.co 取融合算子，而取之前要联网验证发布方身份——国内网络下这个接口不通（代理常回 502），上游没兜住这个异常，整条解析就断了。关掉后走纯 torch 实现，功能不受影响，只是少几个融合算子。
若要恢复（能直连 HF 的机器）：启动前设 `USE_HUB_KERNELS=1`。

**Q: 日志里出现 `[TM][ERROR] Warm-up for 8320 tokens failed with status 6`**
可以忽略。这是 LMDeploy 的 TurboMind 引擎在为 8320 token 的上下文预热 KV cache，8 GB 显卡上预分配不足就会打这条日志，随后按实际可用显存缩容继续跑。判断是否真的有问题看下一行：只要出现 `get lmdeploy-engine predictor cost: ...` 并继续输出 `VLM Predict` 进度条，就是正常的（实测 8 GB 卡 15 页 30 秒、约 0.5 页/秒）。

**Q: 日志里两行 `[safe-delete][SAFE_DELETE_FAIL_CLOSED] ... YAPF\Cache\...`**
不影响使用。是 `mmengine` 依赖的 yapf 每次运行重建语法缓存，旧缓存文件被宿主安全删除策略拦下。附带说明：这几个 pickle（约 16 KB/个）会落在 `%LOCALAPPDATA%\Google\YAPF\`，因为 yapf 用系统 API 拿缓存目录、不认环境变量重定向——这是"零足迹"唯一没有覆盖到的角落，删除整个文件夹后残留可手工清掉，不影响卸载。

**Q: 想换回 CPU 版 / 换机器**
删掉整个文件夹即可（不写注册表、不装服务）。拷到新机器后首次启动会重新判断显卡并补齐对应组件。

## 许可证与致谢

- **MinerU** 采用 [MinerU Open Source License](https://github.com/opendatalab/MinerU/blob/master/LICENSE.md)（基于 Apache 2.0 并带附加条款）：商业使用在 MAU ≤ 1 亿且月收入 ≤ 2000 万美元时免费；**若基于 MinerU 向第三方提供在线服务，必须在界面或公开文档显著位置标明使用了 MinerU**。
- **便携 CPython** 来自 [astral-sh/python-build-standalone](https://github.com/astral-sh/python-build-standalone)（PSF 许可）。
- **PyTorch / LMDeploy / llama.cpp** 分别遵循各自许可证；CUDA 运行时随 PyTorch wheel 分发，受 NVIDIA 许可约束。
- 模型权重来自 ModelScope：`OpenDataLab/MinerU-4_models_onnx`、`OpenDataLab/MinerU-4_models_torch`、`jinzhenj/MinerU2.5-Pro-2605-1.2B`（及其 GGUF 版本）。
- 本整合包（`app/` + `scripts/`）不修改 MinerU 任何源码，所有定制都在 `app/` 这一层。
