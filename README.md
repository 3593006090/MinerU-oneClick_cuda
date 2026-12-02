# MinerU-oneClick CUDA 便携版

在 Windows x64 上用 MinerU 将 PDF、图片和 Office 文档转为 Markdown。独立的 CUDA 版自带启动器，首次运行会在包内准备 Python、所需依赖和模型。基础版本为 MinerU 4.1.3，CUDA 环境使用 PyTorch 2.9.1 和 torchvision 0.24.1 的 cu128 构建。

## 快速开始

1. 下载此仓库的 ZIP 并解压，打开 [MinerU-oneClick-CUDA](MinerU-oneClick-CUDA)。建议使用短英文路径，例如 `D:\Tools\MinerU-CUDA`。
2. 双击 [启动MinerU-CUDA.bat](MinerU-oneClick-CUDA/启动MinerU-CUDA.bat) 或 [Start-MinerU-CUDA.bat](MinerU-oneClick-CUDA/Start-MinerU-CUDA.bat)。首次准备需要联网，CUDA 版 PyTorch wheel 单独约 2.9 GB。
3. 菜单选 `[1]` 启动 WebUI，再打开窗口显示的本地网址。也可使用 `[2]` 解析，或把文件直接拖到启动批处理。默认解析结果位于包内的 `output`。

| 菜单 | 用途 |
| --- | --- |
| `[1]` / `[2]` / `[3]` | 打开 WebUI、解析文件、进入 MinerU 命令行 |
| `[4]` | 检查 CUDA、依赖和模型，结果保留到按回车返回 |
| `[5]` | 检查及补齐依赖和模型，可选择解析档位 |
| `[6]` / `[7]` | 切换设备模式、升级 MinerU |
| `[0]` | 退出 |

## 设备模式与命令行

- `auto` 为默认模式。实际 CUDA 张量运算通过时使用 Torch / CUDA，否则回退 ONNX / CPU。
- `cuda` 强制使用 CUDA，自检失败时返回非零退出码。NVIDIA 驱动由宿主机提供。
- `cpu` 强制 CPU，适用于无 NVIDIA GPU 或排查问题。

在 `MinerU-oneClick-CUDA` 目录下执行以下命令。

```bat
Start-MinerU-CUDA.bat --device cuda --check
Start-MinerU-CUDA.bat --device auto --repair
Start-MinerU-CUDA.bat --device cpu --webui
Start-MinerU-CUDA.bat --device auto --tier basic "D:\待解析\示例 文档.pdf"
Start-MinerU-CUDA.bat --run mineru-kit parse "D:\待解析\示例 文档.pdf" -o output --tier basic
```

默认档位为 `basic`，支持带空格和中文的文件路径。使用 `standard` 或 `advanced` 时请把包放在短英文路径下，以兼容 Windows 原生 VLM。持久设置在 [settings.json](MinerU-oneClick-CUDA/settings.json)，日志在包内 `data/logs`。

## 验证与维护

版本标签 cuda-portable-v1.0.0 修复了部分 Windows PowerShell 环境缺少 Get-FileHash 时的首次安装问题。普通 Python 依赖优先使用 PyPI，失败后切换到国内镜像。

已在 Windows x64、RTX 3070 和 621.40 驱动上验证真实 CUDA 张量运算、PDF 解析、CPU 回退和本地 WebUI。可选 Full 环境通过安装和 Basic 解析检查。Standard / Advanced 的 VLM 推理仍待专项验证。

- [详细安装、配置与排障](MinerU-oneClick-CUDA/README-CUDA.md)
- [CUDA 版本矩阵](MinerU-oneClick-CUDA/cuda-matrix.json)
- [验收报告](MinerU-oneClick-CUDA/TEST-RESULTS.md)

仓库根目录原有启动与安装脚本的说明见[旧版 README](https://github.com/3593006090/MinerU-oneClick_cuda/blob/db16cea28766033192abe7c90f15e4b49d4a9130/README.md)。

本项目基于 [artless-artist/MinerU-oneClick](https://github.com/artless-artist/MinerU-oneClick) 的 Windows 便携部署方案，使用 [OpenDataLab MinerU](https://github.com/opendatalab/MinerU) 的官方包。使用和再分发请遵守 [LICENSE](LICENSE) 及上游组件的许可证。
