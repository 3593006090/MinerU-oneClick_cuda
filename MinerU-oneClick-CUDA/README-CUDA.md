# MinerU CUDA 便携版

本目录独立提供 Windows x64 上的 MinerU 4.1.3。双击 **启动MinerU-CUDA.bat** 或 **Start-MinerU-CUDA.bat**，也可将一个或多个文件拖到批处理图标。首次启动会准备便携 CPython、所选后端的依赖与模型。默认档位是 **basic**，适合先验收版面、OCR、公式与表格，并减少显存和下载量。

建议解压到较短的英文路径，例如 D:\Tools\MinerU-CUDA。批处理和 Python 支持空格和中文输入文件名。含中文的包路径可用 basic 档。原生 VLM 在 Windows 上可能无法打开非 ASCII 的模型路径，因此启动器会将这类包路径上的 standard / advanced 请求改用 basic，并显示提示。过长的路径仍可能触及 Windows 或原生库限制。

## 启动和设备模式

| 模式 | 实际的小模型后端 |
| --- | --- |
| auto | CUDA wheel 配对和实际张量运算均通过时选择 Torch / CUDA，否则选择 ONNX / CPU 并显示原因和性能提示。 |
| cuda | 要求 CUDA 实际运算及依赖检查通过。失败时批处理返回非零。 |
| cpu | 强制 ONNX CPU 执行提供程序。使用 VLM 档时，llama.cpp 也固定为 CPU。 |

菜单 **[1]** 启动 WebUI，**[2]** 解析文件，**[3]** 打开命令行，**[4]** 自检，**[5]** 检查及补齐依赖、模型和 CUDA，**[6]** 切换设备模式，**[7]** 升级，**[0]** 退出。

修改 settings.json 可指定持久设置。device 接受 auto、cuda、cpu。tier 接受 flash、basic、standard、advanced。cuda_visible_devices 为 null 时沿用宿主进程环境，填 "0" 或 "0,1" 只覆盖本包子进程并记录到日志。设备索引以 CUDA 枚举顺序为准。full 默认为 false。显式的 --device 或 --tier 仅覆盖本次启动。

~~~bat
Start-MinerU-CUDA.bat --device cuda --check
Start-MinerU-CUDA.bat --device auto --repair
Start-MinerU-CUDA.bat --device cpu --webui
Start-MinerU-CUDA.bat --device cuda --tier basic "D:\待解析\two words.pdf"
Start-MinerU-CUDA.bat --device auto --output "D:\解析结果" "D:\待解析\甲 文档.pdf" "D:\待解析\乙 文档.pdf"
Start-MinerU-CUDA.bat --device cpu --run mineru-kit parse "D:\待解析\two words.pdf" -o "D:\解析结果" --tier basic
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_cuda.ps1 -Device cuda
~~~

将启动器选项写在文件路径或 --run 之前。--run 后各参数原样传给 MinerU 命令入口，启动器会为直接解析或本地 WebUI 补齐所需组件和模型。菜单 [3] 中可直接使用 mineru、mineru-kit、mineru-api、mineru-webui、mineru-models-download、mineru-openai-server 和 mineru-router。所有命令外壳根据当前目录定位包内解释器，移动整个包时仍能工作。--check 只检测，缺依赖或模型时返回非零。--repair 会检查及补齐依赖与模型，并解析一页样本。WebUI 默认只绑定 127.0.0.1，启动器会显示端口。

## 版本依据

| 组件 | 基线 |
| --- | --- |
| CPython | 3.12.15，python-build-standalone 20261003 Windows x64，归档 SHA-256 见 cuda-matrix.json。 |
| MinerU | 4.1.3，与参考项目基础锁相同。4.1.3 的 torch extra 要求 Torch ≥2.7、<3。 |
| PyTorch / torchvision | 2.9.1+cu128 / 0.24.1+cu128，官方发布配对，具备 CPython 3.12 Windows x64 wheels。 |
| 驱动 | Windows CUDA 12.x 的 NVIDIA 小版本兼容下限为 528.33，部分功能受限。建议 572.61 或更新，采用 CUDA 12.8 Update 1 对应驱动作为建议基线。真实张量运算决定本机能否运行。 |
| 可选 full | MinerU 4.1.3 + LMDeploy 0.18.0 的 Windows x64 wheel，使用 CUDA 12.8 Runtime。 |

[CPython 发布资产](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261003) · [PyTorch 官方安装页](https://pytorch.org/get-started/locally/) · [PyTorch 官方历史版本](https://pytorch.org/get-started/previous-versions/) · [MinerU 4.1.3 依赖元数据](https://github.com/opendatalab/MinerU/blob/mineru-4.1.3-released/pyproject.toml) · [MinerU 扩展安装](https://opendatalab.github.io/MinerU/quick_start/extension_modules/) · [NVIDIA 小版本兼容](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html) · [CUDA 12.8 Update 1 发布说明](https://docs.nvidia.com/cuda/archive/12.8.1/cuda-toolkit-release-notes/index.html) · [LMDeploy 0.18.0](https://pypi.org/project/lmdeploy/0.18.0/)

**NVIDIA Driver** 由宿主机提供。安装器只读取驱动信息。**CUDA Runtime** 随官方 PyTorch cu128 wheel 提供，默认 Torch 路径用预编译二进制。**CUDA Toolkit** 提供 nvcc、头文件和编译工具，编译 CUDA 扩展时才需另行准备。nvidia-smi 表头的 CUDA Version 表示驱动支持上限，实际 wheel 构建版本以 torch.version.cuda 为准。宿主机可能需要可用的 Microsoft Visual C++ x64 运行库，以供原生 wheels 加载。

Torch / CUDA 加速小模型。普通 CUDA 配置在 standard / advanced 档用 llama.cpp，Windows 上由原生后端选择 Vulkan 或 CPU。full=true 时使用独立的 Torch + LMDeploy 配置处理 VLM 档。8 GiB 显卡适合先选 basic。标准档和高并发可能需要更多显存。[MinerU 档位与运行时](https://opendatalab.github.io/MinerU/usage/tiers/)

## 安装与检查流程

- **初始化 Python。** PowerShell 使用包内路径加锁，依次尝试南京大学、中科大镜像和 GitHub 官方发布源。curl 保留未完成归档并用 HTTP Range 续传，校验尺寸和官方 SHA-256，然后暂存解压并验证 Python 版本、位数、SSL 和 ensurepip。完成后清理归档及本次解压目录，异常的旧解释器会备份在 runtime 内。
- **准备依赖。** 便携原始解释器在 runtime/python。实际环境按后端和版本放入 runtime/profiles。首次补齐先检查或升级 pip，从官方 PyTorch 索引装入精确匹配的 CUDA wheels，再优先从 PyPI 官方源安装基础依赖与 torch / full extras，失败时依次尝试阿里云和清华镜像。requirements.base.lock 是基础约束，requirements.cpu.lock 是 CPU 入口，requirements.cuda.lock 固定 CUDA wheel，requirements.torch.lock 和 requirements.full.lock 管理额外依赖。pip check、关键原生模块和七个命令入口导入通过后记录安装版本。已有环境通过校验即可复用。
- **模型及解析检查。** 使用当前安装版本的 MinerU 模型清单及下载 API。完整性检查覆盖目录、必要文件和上游要求的完成标记。只向下载器提交缺文件或尚未完成的仓库；ModelScope 失败后尝试 Hugging Face，同一来源的传输由其缓存恢复。运行采用 local 模型源。CUDA 会在下载模型前先做实际张量运算，以免为不可用的后端下载权重。模型校验通过后首启、修复和升级会真实解析内置生成的一页 PDF，并检查输出中是否有样本正文。[MinerU 模型配置](https://opendatalab.github.io/MinerU/usage/model_source/)
- **隔离。** MINERU_HOME、TEMP、TMP、TORCH_HOME、CUDA_CACHE_PATH、TRITON_CACHE_DIR、HF_HOME、MODELSCOPE_CACHE、GRADIO_TEMP_DIR、PIP_CACHE_DIR 和程序日志均在包内。默认输出在 output。覆盖只发生在本进程的子进程环境，清除宿主 Python 注入与不必要的遥测，无需系统 Python、注册表写入或系统 PATH 修改。
- **升级。** 使用菜单 [7] 或 --upgrade 4.x.y 指定正式版本。安装到目标版本目录，随后检查导入、依赖、所选运行时、模型和样本，全部通过才写入 data/mineru-version.json。初始锁仍记录原基线。其余设备模式在首次切换时准备同一目标版的独立环境。回退时用同一入口指定先前版本。升级更换上游 CLI 合约时，需复验各命令。

## 日志和故障恢复

| 位置 | 内容 |
| --- | --- |
| data/logs/python-bootstrap.log | 下载源、续传偏移、解释器校验和异常。 |
| data/logs/bootstrap.log、pip-*.log | 安装流程、完整 pip 日志、依赖导入和自动回退。 |
| data/logs/gpu-check.jsonl | 显卡、显存、驱动、Torch CUDA、设备能力、张量运算和原始错误。包含用于 DLL 排查的进程 PATH、CUDA_PATH 和可见设备配置。 |
| data/logs/models.log、sample.log、mineru-*.log | 缺文件清单、下载、样本文档验证及运行输出。 |

CUDA 自检区分缺驱动、缺 NVIDIA 硬件、驱动不兼容、CPU Torch、设备遮蔽、CUDA 初始化、DLL、显存和构建配对异常。若只是缺模型，重试 --repair 即可复用现有权重和缓存。若解析中途显存不足，降低档位及并发，或显式用 --device cpu 重试。输出可能已经部分写入，启动器会保留已有产物并报告退出码。下载、驱动或原生 DLL 故障也可从 --check 开始定位。

首次下载需要联网和可写磁盘。CUDA Torch wheel 单独约 2.9 GB，解压环境、pip 缓存、CPU / CUDA 模型和升级副本都会额外占用磁盘。离线搬移时，把已经验证的 runtime 和 data/models 一起复制。计划维护时应在 Windows CI 分别跑 CPU、实际 CUDA 和 full，更新版本组时同步矩阵、锁文件并重新验证模型清单。交付验证见 [TEST-RESULTS.md](TEST-RESULTS.md)。可用 runtime\python\python.exe -B tests\test_portable.py 复跑便携层回归测试。

上游 MinerU 源码随官方 wheel 安装。再分发请遵守 [MinerU 许可证](https://github.com/opendatalab/MinerU/blob/master/LICENSE.md)、[PyTorch 许可证](https://github.com/pytorch/pytorch/blob/main/LICENSE) 与 [Python 许可证](https://docs.python.org/3/license.html)。
