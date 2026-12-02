# MinerU-oneClick CUDA 便携版

在 Windows x64 上用 [MinerU](https://github.com/opendatalab/MinerU) 把 PDF、图片和 Office 文档转成 Markdown。**免安装、整包可搬移、首启自动补齐组件**，不改动 MinerU 任何源码。

仓库里有两套互不干扰的便携包：

| 目录 | 后端 | 适用 |
| --- | --- | --- |
| [`MinerU-oneClick-CUDA/`](MinerU-oneClick-CUDA) | **Torch + CUDA**（小模型）/ **LMDeploy + CUDA**（版面 VLM） | 有 NVIDIA 显卡，要让 WebUI 真正跑在 GPU 上 |
| 仓库根目录（`Start-MinerU.bat` 等） | ONNX + DirectML（小模型）/ llama.cpp（VLM） | 无独显，或想走 CPU 路线 |

## 快速开始（CUDA 版）

1. 下载仓库 ZIP 解压，进入 [`MinerU-oneClick-CUDA`](MinerU-oneClick-CUDA)。建议放在短英文路径，例如 `D:\Tools\MinerU_gpu`。
2. 双击 [`启动MinerU_gpu.bat`](MinerU-oneClick-CUDA/启动MinerU_gpu.bat) 或 [`Start-MinerU_gpu.bat`](MinerU-oneClick-CUDA/Start-MinerU_gpu.bat)，也可以把文件直接拖到它的图标上。
3. 首次启动需要联网：便携 CPython 约 45 MB → 依赖约 1.2 GB → CUDA 版 PyTorch 约 2.5 GB → 模型 1–3 GB（按档位），合计约 13 分钟。
4. 准备好后菜单 **[1]** 打开 WebUI（<http://127.0.0.1:7860>），拖入文档即可解析，结果在包的 `output` 目录。

| 菜单 | 作用 |
| --- | --- |
| `[1]` | 打开 WebUI（推荐） |
| `[2]` | 命令行解析向导 |
| `[3]` | MinerU 命令行 |
| `[4]` | 环境自检 / 模型校验 |
| `[5]` | 检查并补齐依赖、CUDA torch、模型 |
| `[6]` | 升级 MinerU（只换程序，不动模型） |
| `[7]` | **CUDA 诊断**：显卡 / 驱动上限 / torch / 2048² 矩阵乘实算 |
| `[0]` | 退出 |

也可单独运行 [`诊断CUDA.bat`](MinerU-oneClick-CUDA/诊断CUDA.bat)（或 `Check-CUDA.bat`）：只读、不安装任何东西。

## 怎么确认真的在用 CUDA

只看两行。别被 `DmlExecutionProvider` 误导——Windows 上 ONNX 小模型走 DirectML 是上游设计，与 CUDA 是两条并存的通道：

```
torch.cuda      : 可用 -> NVIDIA GeForce RTX 3070
GPU 实算测试    : 通过（2048² 矩阵乘 11.9 ms/次）
```

`GPU 实算测试` 会真的跑一次矩阵乘并计时，不是"import 成功"就算过。

## 已验证环境

Windows x64 / RTX 3070 8 GB / 驱动 621.40（驱动 CUDA 上限 13.5）/ MinerU 4.1.3 / torch 2.11.0+cu128 / LMDeploy 0.18.0。

实测：15 页含公式与表格的论文，standard 档 30.5 s 出 360 行 Markdown（0.49 页/秒）；basic 档（ONNX/DirectML）回归通过；WebUI 约 70 s 就绪、HTTP 200；同一输入两次解析产物逐字节一致。

## 已知限制

- **8 GB 显存**跑 standard 可用，但同时开游戏/浏览器可能 OOM，建议分页解析或降档 basic。
- 启动日志里的 `[TM][ERROR] Warm-up for 8320 tokens failed with status 6` 可忽略：TurboMind 预热 KV cache 不足后会按实际显存缩容继续，只要后面出现 `VLM Predict` 进度条即为正常。
- 包路径含非 ASCII 时 CUDA/LMDeploy 路线正常；一旦回退到 llama.cpp 则只能用 basic 档（原生库限制）。
- `%LOCALAPPDATA%\Google\YAPF\` 会有几 KB pickle 残留（yapf 走系统 API 取缓存目录，环境变量重定向管不到），删除整包后需手工清理。

## 文档

- [CUDA 版完整说明：安装、排障、CUDA 如何接上](MinerU-oneClick-CUDA/README.md)
- [便携整合包技术报告](docs/MinerU-oneClick便携整合包_技术报告.md)
- [安装测试记录](docs/MinerU-oneClick_cuda测试分支_安装测试记录.md)
- [缺陷修复与复测记录](docs/MinerU-oneClick_cuda测试分支_修复与复测记录.md)

## 版本说明

本仓库曾发布 `cuda-portable-v1.0.0`（另一套独立实现的 CUDA 便携包，入口 `Start-MinerU-CUDA.bat`、带 `settings.json` 与设备模式切换）。本版以同一目标重写：入口改为 `启动MinerU_gpu.bat`，CUDA 是否生效由一次真实矩阵乘判定，并修掉了首启镜像源 UA 与推理时联网校验两处阻断问题。旧实现仍可在 git 历史与标签 `cuda-portable-v1.0.0` 中取用。

仓库根目录原有的 CPU 版启动与安装脚本未改动，其说明见[旧版 README](https://github.com/3593006090/MinerU-oneClick_cuda/blob/db16cea28766033192abe7c90f15e4b49d4a9130/README.md)。

本项目基于 [artless-artist/MinerU-oneClick](https://github.com/artless-artist/MinerU-oneClick) 的 Windows 便携部署方案，使用 [OpenDataLab MinerU](https://github.com/opendatalab/MinerU) 的官方包。使用和再分发请遵守 [LICENSE](LICENSE) 及上游组件的许可证。
