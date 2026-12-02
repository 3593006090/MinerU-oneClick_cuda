# MinerU-oneClick CUDA 版 · 缺陷修复与复测记录

**日期**：2026-12-02 19:50 – 20:15（GMT+8）
**代码目录**：`E:\MinerU-oneClick_cuda\MinerU-oneClick_cuda`
**复测目录**：`E:\MinerU-oneClick_cuda\MinerU-oneClick_cuda-test`（test 分支工作树，沿用上次已装好的运行时与模型）
**上游依据**：`docs/MinerU-oneClick_cuda测试分支_安装测试记录.md`（下称"原记录"）
**结论**：修复 3 项、补充文档 3 处；**新发现并修复 1 个原记录未暴露的阻断性缺陷**。修复后 standard 档 15 页端到端解析、basic 档回归、WebUI、两个 `.bat` 入口全部通过。

---

## 0 一句话结论：原记录的"安装测试通过"是假阳性

原记录 §5 的最后一行写着「VLM 端到端解析 **未执行** ⚠️」，而 §9 的结论却是「CUDA 路线的首启流程是完整可用的」。这次补上那一行之后，**第一次真实解析就失败了**：

```
错误: 解析 _testdata\attention.pdf 失败: Kernel repository
'kernels-community/activation' could not verify publisher trust status.
Set trust_remote_code=True or add the repository ID to the trust_remote_code
allowlist to allow loading kernels from untrusted sources.
```

即：**装得上、服务起得来、`torch.cuda.is_available()` 是 True，但一份 PDF 也解析不出来**。原记录把这个风险放进了"后续建议第 2 条"，实际它是 P0。

---

## 1 缺陷清单与修复

| # | 缺陷 | 级别 | 根因 | 修复位置 |
|---|---|---|---|---|
| D1 | 便携 Python 两个国内源失效，全靠 GitHub | P1 | 两个源是**两种不同**的坏法（见 §2） | `scripts/bootstrap_python.ps1` |
| D2 | VLM 解析被 HF 算子信任校验打断 | **P0** | `transformers` 5.x 联网取融合算子，信任校验依赖 HF API，国内不通即抛异常 | `app/env_setup.py` |
| D3 | 诊断里 `DmlExecutionProvider` 易被误读为"CUDA 没生效" | P3 | 显示层没解释两条通道的关系 | `app/gpu.py` + `README.md` |
| D4 | 原记录 P3 把 yapf 告警定性为"纯噪声" | 文档 | 实际有包外写入（见 §5） | `README.md` |

### D1 修复：镜像源的真实成因是两件事，不是一件

原记录写"前两个国内镜像全部失效"，把两种完全不同的故障归成了一类。逐项实测：

| 源 | 现象 | 真实原因 |
|---|---|---|
| 南大 `mirror.nju.edu.cn` | 404 | **tag 目录存在但里面是空的**，永远不会成功 |
| 中科大 `mirrors.ustc.edu.cn` | 403 | **文件本身完好**，是 User-Agent 被 WAF 拦 |

中科大那条的关键证据：

```
curl -A ""                      → 403
curl -A "Mozilla/5.0 ..."       → 403
curl -A "curl/8.4.0"            → 206 / 正常分块
Invoke-WebRequest（默认 UA）     → 403 已禁止
```

`Invoke-WebRequest` 默认发 `WindowsPowerShell/5.1.x`，被判成爬虫。**也就是说唯一可用的国内镜像一直是好的，脚本只是用错了 UA，于是 100% 落到 GitHub。**

修复两处：

```powershell
$UserAgent = 'curl/8.4.0'
$Sources = @(
    "https://mirrors.ustc.edu.cn/github-release/astral-sh/python-build-standalone/$PyTag/$PyFile",
    "https://github.com/astral-sh/python-build-standalone/releases/download/$PyTag/$PyFile"
)
# 请求处：-UserAgent $UserAgent
```

南大那条直接删除（目录为空，无法恢复），并把"为什么删、为什么必须带 UA"写进注释，避免后人又"优化"回去。

备选镜像也试过，均不可用：清华 403、北外 403、上交 404、阿里 404。**不要寄望于"再换一批镜像"，正确的解是修 UA。**

### D2 修复：关掉 transformers 的云端融合算子

调用链（读 site-packages 定位）：

```
nn.SiLU 装饰器 use_kernel_forward_from_hub("SiLU")
  -> lazy_load_kernel()                         transformers/integrations/hub_kernels.py:437
    -> kernels.get_kernel("kernels-community/activation")
      -> _check_trust_remote_code()              kernels/_internals/hf_hub.py:97
        -> HfApi.get_organization_overview("kernels-community")   ← 这一步失败
          -> raise ValueError(...)               ← 没人接住，解析直接终止
```

为什么是致命而不是降级，两个原因叠加：

1. **网络**：本机实测该 API `ProxyError 502 Bad Gateway`，国内网络下这个校验**永远无法通过**。
2. **上游没兜住**：`lazy_load_kernel()` 只 `except FileNotFoundError / AssertionError`（hub_kernels.py:452-457），**没有 catch 这个 ValueError**。于是"一行网络状态"直接升级成"解析失败"。

修复（`app/env_setup.py` 基础环境组）：

```python
"USE_HUB_KERNELS": "0",   # transformers/integrations/hub_kernels.py:65
```

选这个开关而不是 `trust_remote_code=True` 的理由：本包所有模型都是本地目录直读，不依赖任何 HF 在线资源；关掉后走纯 torch 实现，换掉的是几个融合算子（通常一两成速度），换来的是**解析结果不再受网络状况左右**。需要时一个环境变量即可恢复。

### D3 修复：让诊断自己解释自己

`DmlExecutionProvider` 是 Windows 上 ONNX 小模型的设计路径，与 CUDA 通道并存。原样打印会让人以为 CUDA 没生效，现在条件化追加说明：

```
ONNX 可用后端 : DmlExecutionProvider,CPUExecutionProvider  （DirectML，小模型通道；与上面的 CUDA 通道独立）
```

README「怎么确认真的在用 CUDA」也补了一句：**CUDA 是否生效只看 `torch.cuda` 与 `GPU 实算测试` 两行。**

---

## 2 复测：逐项证据

环境同原记录：RTX 3070 8 GB / 驱动 621.40 / torch 2.11.0+cu128 / LMDeploy 0.18.0 / 路径全 ASCII。

### 2.1 D1 复测 — 引导器首次请求即命中国内源

```
[downloading] https://mirrors.ustc.edu.cn/.../cpython-3.12.15%2B20261003-...-install_only.tar.gz
[ok] got 44.4 MB
[extracting] ...
[verifying] ...
[done] Python 3.12.15 ready
--- exit=0  elapsed=22.8s ---
```

对比修复前：404 → 403 → GitHub 三连，约 13 s 且完全依赖 GitHub。现在**只发一次请求、不再 contact GitHub**，22.8 s（含下载 + 解压 + 自验证）。

> 为不破坏已有 6 GB 运行时，本次用 `-TargetDir` 装到临时目录验证，事后已删除。

### 2.2 D2 复测 — 不设任何环境变量，standard 档跑通 15 页

```
Hybrid processing window 1/1: pages 1-15/15 (15 pages)
Layout Predict  100% | 15/15
VLM Predict     100% | 10/10          ← LMDeploy / CUDA 真在算
MFR Predict     100% | 54/54          ← 公式识别
OCR-det         100% | 175/175
model_list infer finished, pages=15, cost=30.5s, speed=0.49 page/s
已解析 1 个输入。
```

产物 `output/e2e_fix/attention.md`：360 行 / 1.1 MB，含 10 处 `$$` 公式块、20 行表格。抽查质量：

```markdown
## 3.2.1 Scaled Dot-Product Attention
We call our particular attention "Scaled Dot-Product Attention" (Figure 2).
The input consists of queries and keys of dimension $d _ { k }$ , and values of
dimension $d _ { v }$ . We compute the dot products of the query with all keys,
divide each by $\sqrt { d _ { k } }$ , and apply a softmax function ...
```

**确定性验证**：同一份 PDF 跑两次（一次手动带 `USE_HUB_KERNELS=0`，一次不带、只靠 `env_setup`），`diff` 结果为空——产物逐字节一致。

### 2.3 回归 — basic 档（ONNX/DirectML 通道）未被波及

```
mineru-kit parse ... -p 1-2 --tier basic
OCR-det 100% | 30/30
model_list infer finished, pages=2, cost=15.2s
已解析 1 个输入。
```

无 `VLM Predict` 阶段，符合 basic 档定义；ONNX/DirectML 小模型通路正常。

### 2.4 入口与集成路径

| 检查项 | 方式 | 结果 |
|---|---|---|
| `Check-CUDA.bat` | `cmd /c` 实跑 | 诊断全绿，`GPU 实算测试 18.16 ms`，exit 0 |
| `启动MinerU_gpu.bat` | 输入 `0` | 横幅正确显示 CUDA / torch / lmdeploy / 模型 3.0 GB，exit 0 |
| CUDA 诊断 | `gpu.py --report --bench` | 实算 11.9–18.2 ms（三次波动），ONNX 行已带说明 |
| WebUI | `--port 7863 --tier advanced` | 约 70 s 就绪，`HTTP 200` |

---

## 3 修复后仍存在的已知问题

### 3.1 8 GB 显存下的 TurboMind 预热告警（非阻断）

```
[TM][ERROR][turbomind.cc:486] Warm-up for 8320 tokens failed with status 6
get lmdeploy-engine predictor cost: 9.29s
```

TurboMind 为 8320 token 上下文预热 KV cache，8 GB 卡预分配不足即打这条，随后按实际可用显存缩容继续。**判断依据**：只要后面出现 `VLM Predict` 进度条并正常结束，就是缩容成功、结果不受影响。已写入 README。

### 3.2 "零足迹"有一处漏点（原记录误判为纯噪声）

原记录 §6.3 说 yapf 告警"无需处理"。实际查证：这些 pickle **落在包外**——

```
C:\Users\wu359\AppData\Local\Google\YAPF\Cache\0.43.0\*.pickle     16 KB/个，每次运行新增一个
包内 data\localappdata\                                            只有 Microsoft，没有 Google
```

原因是 yapf 用系统 API 取缓存目录，不读 `LOCALAPPDATA` 环境变量，所以 `env_setup` 的重定向对它无效。影响仅限于几个 16 KB 文件，但 README 的"零足迹"表述需要打个补丁——已在该条 FAQ 中如实说明，不再声称"完全零足迹"。

顺带修正一个说法：`data/cuda-cache` 目前只有 1 KB。CUDA JIT 缓存主要服务 PTX 即时编译，对这类纯推理场景作用有限，"二次启动变快靠它"的原注释偏乐观，实际两次启动的模型加载时间都在 9 s 左右。

### 3.3 未覆盖的验证项

| 项 | 状态 |
|---|---|
| WebUI 里点击解析（而非命令行） | 未测，但与其共用 `build_env()`，环境层面等价 |
| 二次启动耗时对比 | 未做严格计时（两次均为 ~9 s 模型加载 + ~30 s 推理） |
| 中文路径 + CUDA/LMDeploy | 未测（原记录也未测；代码上 `vlm_path_blocker()` 已放行） |

---

## 4 改动文件清单

| 文件 | 改动 |
|---|---|
| `scripts/bootstrap_python.ps1` | 加 `$UserAgent` 并用于下载；删南大源；注释写明 UA 的作用与南大为何移除 |
| `app/env_setup.py` | 新增 `USE_HUB_KERNELS=0`，附成因说明与恢复方法 |
| `app/gpu.py` | ONNX 后端行按 profile 追加通道说明 |
| `README.md` | 补 `DmlExecutionProvider` 解读；新增 3 条 FAQ（kernels 报错 / TurboMind 预热 / safe-delete 与足迹漏点） |

**未改动**：`app/bootstrap.py`、`app/pkg_info.py`、`app/launcher.py`、`app/cli.py`、`app/uikit.py`、两个 `.bat`、`requirements.gpu.txt`。本次缺陷都不在它们身上，不做无谓改动。

---

## 5 后续建议

1. **把"能跑通一份 PDF"写进分发前的验收标准**。这次教训很直接：六项自检全绿 + HTTP 200 都成立，产品依然是坏的。验收必须包含一次真实文档解析。
2. **考虑把 `USE_HUB_KERNELS=0` 变成有条件**：探测 `huggingface.co` 可达时置 1，不可达置 0。当前一刀切更稳（快），但会牺牲可直接连 HF 用户的少量性能——按用户分布再定。
3. **镜像源加健康检查**：三个源可以改为"逐一下载 + 校验字节数"，而不是依赖固定顺序；UA 这类会变的外部约束，最好留个自检入口。
