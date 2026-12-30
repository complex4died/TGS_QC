# TGS QC

面向 ONT 单样本的 FASTQ 清洗、统计与报告工具。支持多分片合并、SeqKit 双阶段统计、fastplong 过滤、按需保留结果、离线重建报告和多样本汇总。

## 安装

使用 Python 3.10 及以上版本，支持 macOS 和 Linux。以下命令在项目根目录运行。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py --help
```

默认使用 Docker，请先启动 Docker，并确保配置的镜像可拉取。Mac 使用 Docker Desktop 时，输出目录需允许 Docker 挂载。使用已有 Conda 环境时，将 seqkit 和 fastplong 放入 PATH，加上 `--runtime local`。单独运行 report 和 summary 不需要 Docker、SeqKit 或 fastplong。

## 分析一个样本

```bash
python main.py run -i /data/fastq_pass/barcode01 -s S1 -o output --project-id P01
python main.py run -i /data/fastq_pass/barcode02 -s S2 -o output --keep json
python main.py report -i output/S2.QC.json -o output/S2-report --format both
python main.py summary -i output -o output/summary.xlsx
```

- `-i` 接受一个 .fastq.gz / .fq.gz 文件，或仅包含同一样本各分片的目录。只读取当前层，按文件名排序。请勿将多个 barcode 混放。要求标准四行 FASTQ，分片末尾有换行。
- `-s` 使用英文字母或数字开头的样本名，最多 100 字符，允许下划线、点和连字符。每次运行只处理一个样本。
- 不覆盖已有样本目录或同名 QC JSON。若失败，先查看样本目录下的 logs/pipeline.log，重试请换输出目录。单独生成报告或汇总也需指定未占用的文件名。
- 汇总递归查找 `*.QC.json`，同一项目内不允许重复样本名。支持 .csv 和 .xlsx。
- 建议输入和输出目录分离。执行期间仍需要存放合并及清洗文件的磁盘空间。输出文件系统需要支持硬链接。

## 参数与版本

优先级从高到低依次为 CLI、`-c` 目录中的覆盖配置、项目 config 目录默认配置。覆盖目录允许只提供一个文件或部分字段。配置文件本身不随运行改写。

| 文件 | 内容 |
| --- | --- |
| config/tools.json | 运行方式、镜像、版本标签、可执行文件 |
| config/parameters.json | 线程、长度、质量、保留模式、MD5 开关 |
| config/report.json | 标题、单位名称、报告格式和小数位数 |
| schemas/qc_summary.schema.json | 最终 JSON 的结构与必填字段 |

例如临时切回旧 proGAT 的碱基质量规则：

```bash
python main.py run -i /data/S3 -s S3 -o output --runtime local \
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
| 合并的 Raw FASTQ 和 MD5 | ✓ | | | |
| Clean FASTQ 和 MD5 | ✓ | ✓ | | |
| SeqKit TSV、fastplong JSON | ✓ | ✓ | | |
| fastplong HTML、QC CSV、配置快照和日志 | ✓ | ✓ | ✓ | |
| 自定义报告（默认 HTML 和 PDF） | ✓ | ✓ | ✓ | |
| 最终 QC JSON | ✓ | ✓ | ✓ | ✓ |

`--no-md5` 可跳过校验文件生成。`--json-only` 等同于 `--keep json`，跳过自定义报告生成，结果为 `output/S1.QC.json`。其他模式使用以下目录。

- `output/S1/01.RawData/` 存放合并的压缩文件。
- `output/S1/02.CleanData/` 存放过滤后的压缩文件。
- `output/S1/03.QC/` 存放 `S1.QC.json`、原始统计和对照表。
- `output/S1/04.Report/` 存放可独立打开的 HTML 和 PDF。
- `output/S1/logs/` 存放运行命令和配置快照。

合并时逐片校验 gzip 和行数。程序比较 SeqKit 与 fastplong 的读数和总碱基数，再按 JSON Schema 和指标关系复核。分析或渲染失败、清洗后没有 reads 时返回非零状态并保留工作文件。清理前再次读取已落盘的 JSON，只删除此次登记的文件，保留用户输入和未登记的文件。失败现场中的 pending.json 代表报告尚未确认完成，不纳入批量汇总。

## 指标与报告

Reads 取自 num_seqs，Bases 取自 sum_len。Q20、Q30、GC、AvgQual 和 N50 均按 SeqKit 表头读取，保留其输出精度。读数保留率和碱基保留率分别为对应 Clean 数值除以 Raw 数值再乘 100。旧表的 Efficient_rate 对应 bases_pct。

最终 JSON 含样本信息、参数、版本、汇总指标、过滤原因和分析耗时（截止统计完成）。可直接用于重建本项目的单样本报告。JSON 不含序列、逐条质量信息或 fastplong 的全部曲线，无法还原 FASTQ 或原版 fastplong 报告。需要保留这些内容时请选 all 或 clean。

## 开发与测试

```bash
python -m unittest discover -v
```

自动测试生成临时合成数据。若 PATH 缺少真实工具，本地集成测试将标记为 skipped。可在 notebooks/01_test.ipynb 中按单元格试跑，使用已安装 requirements.txt 的 Python 内核。

主流程位于 functions/pipeline.py。工具调用集中在 functions/docker.py，字段映射和汇总逻辑分别位于 functions/seqkit.py 和 functions/qc_summary.py。HTML 模板和样式位于 report/templates 和 report/static，PDF 由 report/render.py 通过 ReportLab 绘制。两种报告使用相同的指标和显示精度。

## 首次连接 GitHub

仅适用于项目所有者在本机首次发布。先检查配置、测试文件及 Notebook 中不含真实项目数据或执行输出。脚本使用已登录 GitHub CLI 的 complex4died 账号，只接受私有空仓库，拒绝覆盖已有分支和提交。

- 已手动创建私有空仓库时运行 `bash scripts/connect_github.sh`。
- 尚未创建仓库时运行 `bash scripts/connect_github.sh --create`。
- 若 GitHub CLI 尚未登录，在本地终端执行 `gh auth login`。脚本不会写入令牌或修改全局 Git 配置。
