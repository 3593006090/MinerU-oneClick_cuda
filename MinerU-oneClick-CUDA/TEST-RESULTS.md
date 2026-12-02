# MinerU CUDA 便携版验收

2026-12-02，Windows x64 NT 10.0.28000，NVIDIA GeForce RTX 3070，驱动 621.40，显存 8192 MiB，计算能力 8.6。基础验收使用包内 CPython 3.12.15、MinerU 4.1.3、torch 2.9.1+cu128 和 torchvision 0.24.1+cu128。

| 检查 | 结果 | 实际证据 |
| --- | --- | --- |
| Python 文件语法 | 通过 | app 和 tests 通过便携解释器的 compileall。 |
| 批处理、PowerShell 静态检查 | 通过 | 9 个 .bat 均为 ASCII、CRLF 且转发原参数。2 个 PowerShell 脚本通过解析器。 |
| Python 首次准备和重跑 | 通过 | 南京大学镜像下载，SHA-256 和 x64 Python 版本检查通过。再次执行，直接复用解释器。 |
| 无实体 GPU 启动 | 模拟通过 | 回归测试模拟 no_gpu，验证 auto 选择 CPU 且 cuda 在安装前拒绝启动。实际机器配有 NVIDIA GPU。 |
| NVIDIA GPU 启动 | 通过 | RTX 3070 + 驱动 621.40，强制 CUDA 和默认 auto 都成功选择 Torch / CUDA。 |
| 最小 CUDA 张量 | 通过 | torch.cuda.is_available() 为 true，编译运行时为 12.8。设备上创建张量，平方求和为 14，同步成功。PowerShell CUDA 自检退出 0。 |
| 强制 CPU 与 auto 回退 | 通过 | 强制 CPU 用 ONNX 完成解析。CUDA_VISIBLE_DEVICES=-1 时 auto 也用 ONNX CPU，说明性能影响并退出 0。 |
| 强制 CUDA 失败 | 通过 | CUDA_VISIBLE_DEVICES=-1 时识别 devices_hidden，批处理退出 3。 |
| 模型缺件补齐 | 通过 | 临时移走 ONNX 布局配置 inference.yml，ModelScope 只下载这 1 个文件。补回的 SHA-256 相同，相邻 inference.onnx 的修改时间保持原值；复验及样本解析通过。Torch 权重也已从 ModelScope 下载并校验。 |
| 断点下载 | Python 实测通过 | 使用真实归档前 1,048,576 字节初始化 .part 文件，从该偏移续传，SHA-256 通过。模型通过上游缓存保留和恢复，模型大文件的字节级中断续传未单独注入验证。 |
| 文件路径含空格 | 通过 | 实际解析 MinerU smoke test.pdf 和中文 文件 test.pdf。另有两个输入参数的边界回归测试。 |
| 包路径含中文 | 通过 | 在“中文 路径/MinerU 验证包”执行中文名 .bat，basic 档成功生成 Markdown；请求 standard 时显示原生 VLM 路径提示并降为 basic。 |
| WebUI | 通过 | Torch / CUDA 在 127.0.0.1:7884、ONNX / CPU 在 127.0.0.1:7883 均返回 HTTP 200。 |
| 命令外壳 | 通过 | app/bin 下的七个批处理均通过 --help，退出 0。 |
| 可选 full | 通过安装与 basic 验收 | LMDeploy 0.18.0、TurboMind 模块、单一 headless OpenCV 5.1.0.95、真实 CUDA 张量和 basic PDF 样本均通过。 |
| mineru-kit parse 样本 | 通过 | CUDA 和 CPU 都使用真实模型完成 basic 档 PDF 解析，Markdown 包含样本正文。 |
| 升级后自检 | 通过 | 中文副本从 4.1.3 升至 4.1.4。新环境导入、ONNX 模型与样本通过后才启用，随后 --check 退出 0。升级在 CPU 配置完成。 |
| 回归测试 | 通过 | 7 项覆盖路径、VLM 路径降级、环境变量、无 GPU 的模式选择、GPU 错误分类、升级切换顺序和复制中断。 |

详细原始记录位于 data/logs 下的 python-bootstrap.log、gpu-check.jsonl、bootstrap.log、models.log、sample.log 和 WebUI 日志。中文路径副本的升级记录位于 data/temp/中文 路径/MinerU 验证包/data/logs。CUDA Toolkit 编译流程、旧驱动、其余显卡和 Windows 版本未纳入本机验收。Standard / Advanced 的 VLM 推理及 WebUI 上传交互需要专项验证。

## cuda-portable-v1.0.0 发布复验

2026-12-02 从 GitHub 提交 a212e0c 的干净检出开始，包内起初没有 Python、依赖或模型。机器使用 RTX 3070 和 NVIDIA 621.40 驱动。

| 检查 | 结果 |
| --- | --- |
| Windows PowerShell 初次引导 | 当前环境的 Get-FileHash 不可用。换成流式 .NET SHA-256 后，原归档通过固定哈希校验并成功初始化 CPython 3.12.15。重跑直接复用解释器。 |
| SHA-256 正反例 | 正确哈希接受，错误哈希拒绝。 |
| CUDA 环境安装 | 已安装 torch 2.9.1+cu128 和 torchvision 0.24.1+cu128。阿里云镜像的文件下载缓慢，切换为 PyPI 优先后复用已装 CUDA wheels，完成基础依赖和 Torch 扩展安装。 |
| Basic 模型与实际推理 | ModelScope 下载及模型校验通过。真实 Torch / CUDA 解析一页带空格文件名的 PDF，生成的 Markdown 包含预期正文，退出 0。 |
| 中文批处理菜单 [4] | 在默认 auto 模式中 CUDA 张量测试通过，自检结束返回菜单，再选择 [0] 退出，退出 0。 |
| CUDA WebUI | 本地 127.0.0.1:7892 返回 HTTP 200。 |
| GPU 遮蔽 | CUDA_VISIBLE_DEVICES=-1 时，强制 CUDA 自检报告 devices_hidden 并返回 3。 |
| 静态与回归 | PowerShell 语法解析、Python compileall 和 7 项回归测试通过。 |

本轮复验覆盖 CUDA Basic 路径。前文的实体无 GPU、模型大文件字节级续传和 Standard / Advanced VLM 限制依然适用。
