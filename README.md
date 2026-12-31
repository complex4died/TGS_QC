# TGS QC

面向 ONT 单样本和多样本的 FASTQ 清洗、统计与报告工具。支持多分片合并、SeqKit 双阶段统计、fastplong 过滤、按需保留结果、离线重建报告和多样本汇总。

## 环境配置

支持 Linux 和 macOS，要求 Python 3.10 或更高版本。以下命令在仓库根目录执行。首次部署可用 `git clone https://github.com/complex4died/TGS_QC.git` 下载项目，再执行 `cd TGS_QC`。

### 1. 创建 Python 环境

推荐在服务器上使用 Conda。仓库中的 `environment.yml` 指定 Python 3.12 和 pip，Python 依赖统一从 `requirements.txt` 安装。

```bash
conda env create -f environment.yml
conda activate tgs_qc
python -m pip check
python main.py run --help
python main.py run --show-config
```

以后重新登录只需执行 `conda activate tgs_qc`。已有同名环境且 Python 版本满足要求时，激活后执行 `python -m pip install -r requirements.txt` 即可补齐依赖。

<details>
<summary>使用 Python venv 的替代安装方式</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

</details>

### 2. 选择 SeqKit 和 fastplong 的运行方式

Python 负责调度、合并、校验和报告生成。只有 `run` 的实际分析需要 SeqKit 和 fastplong。预览配置、重建报告和汇总 JSON 只需要 Python 环境。

**Docker 模式（默认）**　Conda 环境不包含 Docker。先确认当前用户可以使用 Docker，再按 `config/tools.json` 的镜像标签拉取并检查版本。

```bash
docker info
docker pull staphb/seqkit:2.13.0
docker pull staphb/fastplong:0.7.1
docker run --rm staphb/seqkit:2.13.0 seqkit version
docker run --rm staphb/fastplong:0.7.1 fastplong --version
```

如果修改过镜像配置，请相应替换以上标签。使用 Docker Desktop 时，输出目录和直接读取的单个输入文件需允许 Docker 挂载。

**本地模式**　如果服务器已经安装两个工具，激活 Python 环境后用 `seqkit version` 和 `fastplong --version` 检查 PATH。也可以在覆盖配置的 `tools.json` 中指定各自的 `executable` 绝对路径。运行分析时加上 `--runtime local`。Docker 不可用时程序不会自动切换到本地模式。

## 预览参数

`run --help` 按样本与路径、运行环境、过滤条件、输出与保留分组，默认值来自仓库的 JSON 配置。检查本次实际生效的配置请用 `--show-config`，可以省略 `-i`、`-s`、`-o`。该选项只向标准输出写入 JSON，不读取 FASTQ、不创建输出目录，也不启动 Docker。

```bash
# 项目默认值
python main.py run --show-config

# 预览 32 线程、仅保留 JSON 的运行配置
python main.py run --show-config --threads 32 --keep json
```

输出的 `parameters`、`tools` 和 `report` 是合并后的配置。`effective` 列出是否合并分片、实际过滤参数、是否计算 MD5 和报告格式。例如 `--keep json` 会跳过 MD5 和自定义报告，即使默认配置中打开了这些选项。预览不会探测软件版本或检查输入是否存在。

## 输入与样本命名

实际分析只需 `-i` 和 `-o`。默认每个压缩 FASTQ 文件代表一个独立样本。**同一样本的多个下机分片需要加 `--dir_cat`**，否则每个分片都会单独出结果。

| 输入 | 默认样本 ID | 能否用 `-s` 覆盖 |
| --- | --- | --- |
| 文件 `S1.raw.fastq.gz` | `S1.raw` | 可以 |
| 目录中只有 `A.fq.gz` | `A` | 可以 |
| 目录中有 `A.fastq.gz`、`B.fq.gz` | 分别为 `A`、`B` | 不可以，两个文件需要各自的 ID |
| 目录 `barcode03/` 加 `--dir_cat` | 合并为 `barcode03` | 可以 |

目录只匹配当前层的 `.fastq.gz` 和 `.fq.gz`，按文件名排序，忽略其他文件和子目录。去掉完整后缀后保留名称中的点、连字符和下划线。样本 ID 必须以英文字母或数字开头，最长 100 个字符。空目录、非法 ID、重复 ID（如同时存在 `S1.fastq.gz` 和 `S1.fq.gz`）或已有同名结果都会在分析前报错。

### 单文件

```bash
# 样本 ID 为 S1.raw
python main.py run -i /data/S1.raw.fastq.gz -o output

# 手动指定样本 ID 为 S1
python main.py run -i /data/S1.raw.fastq.gz -s S1 -o renamed
```

### 多个独立样本

```bash
python main.py run -i /data/samples -o output_batch --project-id P01
```

程序逐个分析样本，保留每个样本的结果。所有样本成功后，输出根目录会自动生成本批次汇总。汇总中每个样本占一行，包含样本和项目信息、过滤参数、Raw 与 Clean 的 Reads、Bases、长度、N50、Q20、Q30、AvgQual、GC 以及两种保留率。不同样本的 reads 不会拼接。

| 保留策略 | 每个样本的 QC JSON，以 A 为例 | 多样本自动汇总 |
| --- | --- | --- |
| `all`、`clean`、`report` | `output_batch/A/03.QC/A.QC.json` | `output_batch/QC_summary.xlsx` |
| `json` | `output_batch/A.QC.json` | `output_batch/QC_summary.json` |

自动汇总只包含本次运行产生的结果。若某个样本失败，程序停止，保留已完成的结果和失败现场，不发布不完整的汇总表。检查失败样本的 `logs/pipeline.log`，重试请换输出目录。单样本分析和合并分片模式不额外生成批次汇总。

```bash
# 仅保留每个样本的 QC JSON 和一份汇总 JSON
python main.py run -i /data/samples -o json_batch --keep json

# 需要电子表格时，可从各样本 JSON 重新汇总
python main.py summary -i json_batch -o json_batch/summary.xlsx
```

汇总 JSON 的 `sample_count` 为样本数，`samples` 为各样本的统计记录。手动执行 `summary` 时会递归查找目录内全部 `*.QC.json` 单样本文件，不重复读取 `QC_summary.json`。同一项目内不得有重复样本名。手动汇总支持 `.csv`、`.xlsx` 和 `.json`，请使用未被占用的文件名。

### 同一样本的多个分片

```bash
# 合并为一个样本，默认 ID 为 barcode03
python main.py run -i /data/fastq_pass/barcode03 -o merged --dir_cat

# 指定合并后的样本 ID 为 S3，仅保留 QC JSON，再重建报告
python main.py run -i /data/fastq_pass/barcode03 -s S3 -o output --dir_cat --keep json
python main.py report -i output/S3.QC.json -o output/S3-report --format both
```

`--dir_cat` 也可以写成 `--dir-cat`，只接受目录。请确认该目录下所有分片都属于同一样本。要求标准四行 FASTQ，分片末尾有换行。每份单样本 JSON 的 `parameters.dir_cat` 记录是否合并，`metadata.input_files` 记录该样本的输入文件数。

建议输入和输出目录分离。合并时需为合并文件和清洗文件预留磁盘空间。输出文件系统需要支持硬链接。

## 参数与版本

优先级从高到低依次为 CLI、`-c` 目录中的覆盖配置、项目 config 目录默认配置。覆盖目录允许只提供一个文件或部分字段。配置文件本身不随运行改写。

| 文件 | 内容 |
| --- | --- |
| config/tools.json | 运行方式、镜像、版本标签、可执行文件 |
| config/parameters.json | 线程、长度、质量、保留模式、MD5 开关 |
| config/report.json | 标题、单位名称、报告格式和小数位数 |
| schemas/qc_summary.schema.json | 最终 JSON 的结构与必填字段 |

### run 参数速查

下表列出仓库初始配置。修改项目 JSON 后，以 `python main.py run --help` 显示的默认值为准。

| 参数 | 默认值 | 作用 |
| --- | --- | --- |
| `-i, --input` | 分析必填 | 压缩 FASTQ 文件或目录 |
| `--dir_cat` / `--dir-cat` | 关闭 | 按文件名顺序合并当前目录中的压缩 FASTQ 分片 |
| `-s, --sample-id` | 文件名去后缀，合并时取目录名 | 只在单样本或合并模式下可覆盖 |
| `-o, --output` | 分析必填 | 输出根目录 |
| `--project-id` | 留空 | 项目编号 |
| `-c, --config` | 不覆盖 | 指定包含配置 JSON 的目录 |
| `--runtime` | docker | docker 或 local |
| `-t, --threads` | 16 | 线程数，至少 1 |
| `--min-length` | 1000 | 最短长度，单位 bp |
| `--quality-mode` | mean | mean 或 base |
| `--quality` | 10 | Phred 阈值，范围 0–36 |
| `--format` | both | html、pdf 或 both |
| `--md5` / `--no-md5` | 开启 | 为保留的 FASTQ 生成校验文件 |
| `--keep` | all | all、clean、report 或 json |
| `--json-only` | 关闭 | 等同于 `--keep json`，与 `--keep` 互斥 |
| `--show-config` | 关闭 | 打印配置并退出 |

例如，若 `my_config/parameters.json` 只包含 `{"threads": 8, "fastplong": {"min_length": 500}}`，下列命令会显示 32 个线程、最短长度 500 bp，其余使用项目默认值。

```bash
python main.py run -c my_config -t 32 --show-config
```

### 过滤规则

临时切回旧 proGAT 的碱基质量规则可执行以下命令。


```bash
python main.py run -i /data/S3.fastq.gz -s S3 -o output --runtime local \
  --quality-mode base --quality 10 --min-length 1000 -t 8 --keep clean
```

| 模式 | 默认参数对应的 fastplong 命令片段 | 含义 |
| --- | --- | --- |
| mean（默认） | `-m 10 -u 100 -l 1000` | 平均质量至少 Q10，关闭额外的低质量碱基占比限制 |
| base | `-q 10 -u 40 -l 1000` | 允许至多 40% 的碱基低于 Q10 |

两种模式都保留 fastplong 的其他默认行为，包括接头处理和 N 比例过滤。最终统计依据实际输出。Docker 模式记录镜像标签、本地镜像 ID 和工具实测版本，实测版本不符则停止。local 模式使用 PATH 或 tools.json 中的绝对路径，允许本机版本不同。具体以输出 JSON 的 software 字段为准。

## 输出策略

| 输出 | all（默认） | clean | report | json |
| --- | --- | --- | --- | --- |
| 合并的 Raw FASTQ（仅开启 `--dir_cat` 时）及 Raw MD5 | ✓ | | | |
| Clean FASTQ 和 MD5 | ✓ | ✓ | | |
| SeqKit TSV、fastplong JSON | ✓ | ✓ | | |
| fastplong HTML、QC CSV、配置快照和日志 | ✓ | ✓ | ✓ | |
| 自定义报告（默认 HTML 和 PDF） | ✓ | ✓ | ✓ | |
| 最终 QC JSON | ✓ | ✓ | ✓ | ✓ |

`--no-md5` 可跳过校验文件生成。`--json-only` 等同于 `--keep json`，跳过自定义报告生成，结果为 `output/S1.QC.json`。其他模式使用以下目录。

- `output/S1/01.RawData/` 存放合并的压缩文件和 Raw MD5。直接读取单文件时，默认只在这里写入原文件的 MD5，不在输入目录中写文件。
- `output/S1/02.CleanData/` 存放过滤后的压缩文件。
- `output/S1/03.QC/` 存放 `S1.QC.json`、原始统计和对照表。
- `output/S1/04.Report/` 存放可独立打开的 HTML 和 PDF。
- `output/S1/logs/` 存放运行命令和配置快照。

两种输入模式均逐个校验 gzip 和行数。程序比较 SeqKit 与 fastplong 的读数和总碱基数，再按 JSON Schema 和指标关系复核。分析或渲染失败、清洗后没有 reads 时返回非零状态并保留工作文件。清理前再次读取已落盘的 JSON，只删除此次登记的文件，保留用户输入和未登记的文件。失败现场中的 pending.json 代表报告尚未确认完成，不纳入批量汇总。

## 指标与报告

单样本 HTML 和 A4 PDF 使用同一份 QC JSON，均包含以下三部分。

- **过滤条件**　按实际参数显示读段质量和长度阈值。例如 mean 模式显示「单条读段平均质量 ≥ Q10」，base 模式显示「低于 Q10 的碱基占比 ≤ 40%」。两种模式均单列读段长度，如「读段长度 ≥ 1,000 bp」。
- **过滤前后统计**　按中英文指标名并列展示 Raw、Clean 和保留率。
- **分析软件**　仅列出 SeqKit 与 fastplong 的名称、版本和用途。版本从该样本 JSON 的 `software` 字段读取。流程版本和运行环境保留在 JSON 中，供内部追溯。

已有单样本 JSON 可直接生成新版报告，无需重新运行测序数据分析。请使用新的输出目录，避免与旧报告同名。

```bash
python main.py report -i output/S1/03.QC/S1.QC.json -o reports_v2/S1 --format both
```

Reads 取自 num_seqs，Bases 取自 sum_len。Q20、Q30、GC、AvgQual 和 N50 均按 SeqKit 表头读取，保留其输出精度。读数保留率和碱基保留率分别为对应 Clean 数值除以 Raw 数值再乘 100。旧表的 Efficient_rate 对应 bases_pct。

最终 JSON 含样本信息、参数、版本、汇总指标、过滤原因和分析耗时（截止统计完成）。可直接用于重建本项目的单样本报告。JSON 不含序列、逐条质量信息或 fastplong 的全部曲线，无法还原 FASTQ 或原版 fastplong 报告。需要保留这些内容时请选 all 或 clean。

## 开发与测试

```bash
python -m unittest discover -v
```

自动测试生成临时合成数据。若 PATH 缺少真实工具，本地集成测试将标记为 skipped。可在 notebooks/01_test.ipynb 中按单元格试跑，使用已安装 requirements.txt 的 Python 内核。

主流程位于 functions/pipeline.py。工具调用集中在 functions/docker.py，字段映射和汇总逻辑分别位于 functions/seqkit.py 和 functions/qc_summary.py。HTML 模板和样式位于 report/templates 和 report/static，PDF 由 report/render.py 通过 ReportLab 绘制。两种报告使用相同的指标和显示精度。

