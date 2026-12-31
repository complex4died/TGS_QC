# TGS QC

面向 ONT 单样本的 FASTQ 清洗、统计与报告工具。支持多分片合并、SeqKit 双阶段统计、fastplong 过滤、按需保留结果、离线重建报告和多样本汇总。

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

## 分析一个样本

默认直接读取一个压缩 FASTQ，不复制原文件。**之前对多分片目录运行的命令需要补上 `--dir_cat`**。首次试跑建议保留默认的 `--keep all`，方便核对原始统计和日志。

| `-i` 输入 | 不加开关 | 加 `--dir_cat` |
| --- | --- | --- |
| 一个文件 | 直接分析该文件 | 提示改用目录 |
| 目录内只有一个匹配文件 | 直接分析该文件 | 生成一份 Raw FASTQ 后分析 |
| 目录内有多个匹配文件 | 提示指定单个文件或开启合并 | 合并为一个样本后分析 |
| 目录内没有匹配文件 | 报错 | 报错 |

`--dir_cat` 是无须赋值的开关，也可写成 `--dir-cat`。它只合并目录当前层的 `.fastq.gz` 和 `.fq.gz`，按文件名排序，不进入子目录。请确认所有分片都来自同一样本，避免将不同 barcode 合并。

```bash
# 单文件，直接读取
python main.py run -i /data/S1.fastq.gz -s S1 -o output --project-id P01

# 同一个 barcode 的多个分片，合并后分析
python main.py run -i /data/fastq_pass/barcode02 -s S2 -o output --dir_cat

# 合并后分析，仅保留 QC JSON，再由 JSON 重建报告
python main.py run -i /data/fastq_pass/barcode03 -s S3 -o output --dir_cat --keep json
python main.py report -i output/S3.QC.json -o output/S3-report --format both
python main.py summary -i output -o output/summary.xlsx
```

- 要求标准四行 FASTQ，分片末尾有换行。最终 JSON 中的 `parameters.dir_cat` 记录是否启用了合并，`metadata.input_files` 记录输入文件数。
- `-s` 使用英文字母或数字开头的样本名，最多 100 字符，允许下划线、点和连字符。每次运行只处理一个样本。
- 不覆盖已有样本目录或同名 QC JSON。若失败，先查看样本目录下的 logs/pipeline.log，重试请换输出目录。单独生成报告或汇总也需指定未占用的文件名。
- 汇总递归查找 `*.QC.json`，同一项目内不允许重复样本名。支持 .csv 和 .xlsx。
- 建议输入和输出目录分离。使用 `--dir_cat` 时需为合并文件和清洗文件预留磁盘空间。输出文件系统需要支持硬链接。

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
| `-i, --input` | 分析必填 | 单样本 FASTQ.gz 文件或目录 |
| `--dir_cat` / `--dir-cat` | 关闭 | 按文件名顺序合并当前目录中的压缩 FASTQ 分片 |
| `-s, --sample-id` | 分析必填 | 样本名称 |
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

Reads 取自 num_seqs，Bases 取自 sum_len。Q20、Q30、GC、AvgQual 和 N50 均按 SeqKit 表头读取，保留其输出精度。读数保留率和碱基保留率分别为对应 Clean 数值除以 Raw 数值再乘 100。旧表的 Efficient_rate 对应 bases_pct。

最终 JSON 含样本信息、参数、版本、汇总指标、过滤原因和分析耗时（截止统计完成）。可直接用于重建本项目的单样本报告。JSON 不含序列、逐条质量信息或 fastplong 的全部曲线，无法还原 FASTQ 或原版 fastplong 报告。需要保留这些内容时请选 all 或 clean。

## 开发与测试

```bash
python -m unittest discover -v
```

自动测试生成临时合成数据。若 PATH 缺少真实工具，本地集成测试将标记为 skipped。可在 notebooks/01_test.ipynb 中按单元格试跑，使用已安装 requirements.txt 的 Python 内核。

主流程位于 functions/pipeline.py。工具调用集中在 functions/docker.py，字段映射和汇总逻辑分别位于 functions/seqkit.py 和 functions/qc_summary.py。HTML 模板和样式位于 report/templates 和 report/static，PDF 由 report/render.py 通过 ReportLab 绘制。两种报告使用相同的指标和显示精度。

