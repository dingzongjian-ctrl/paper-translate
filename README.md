# Paper Translate · 论文翻译与精读

用 Codex 把论文 PDF、网页或正文做成两份可离线阅读、可以互相跳转的中文 HTML。

| 输出 | 内容 |
| --- | --- |
| `<论文简称>_论文讲解.html` | 沿 **Motivation → Insight → Method** 讲清问题、洞见与方法，每个关键讲解点链接到对应的原文依据。 |
| `<论文简称>_中文精读.html` | 按原文顺序呈现完整中文译文、可展开的英文、图表与公式。有 PDF 时，可在同一页并排阅读原 PDF 和译文，滚动任意一栏都会同步另一栏。 |

用浏览器打开讲解页即可开始阅读。移动或分享成品时，把两份 HTML 放在同一目录，并保留文件名。

## 在 Codex 中使用

1. 克隆仓库。首次安装时，把完整的 `lato-paper-reader` 目录复制到 Codex 的用户 skills 目录。模板与 PDF.js 资源都随该目录安装。

   ```bash
   git clone https://github.com/dingzongjian-ctrl/paper-translate.git
   cd paper-translate
   mkdir -p "$HOME/.agents/skills"
   cp -R lato-paper-reader "$HOME/.agents/skills/"
   ```

2. PDF 工作流需要 Python 3 和以下依赖。在 Codex 可用的 Python 环境中安装它们。

   ```bash
   python3 -m pip install PyMuPDF beautifulsoup4 lxml
   ```

3. 在 Codex 中提供论文文件或链接，然后调用 skill。

   ```text
   请使用 $lato-paper-reader 讲解并完整翻译这篇论文。保留英文原文、图表和公式，并制作 PDF 与译文同步滚动的对照页。
   ```

## 单独构建网页

已有符合格式的译文与讲解 HTML 片段时，可按配置说明编写 `paper.json`，再从仓库根目录生成联动双页。[查看配置格式](lato-paper-reader/references/html-authoring.md)

```bash
python3 lato-paper-reader/scripts/build_reader.py work/paper.json \
  --output 'output/论文_中文精读.html'
```

已有原始 PDF 和中文精读 HTML 时，可直接运行对照模板。`--source-map` 可提供译文块对应的 PDF 页码、原文和矩形坐标。命令默认更新传入的精读 HTML。要保留原文件，可用 `--output` 指定同目录的新文件。[查看模板用法与定位格式](lato-paper-reader/assets/web_template/README.md)

```bash
python3 lato-paper-reader/assets/web_template/build.py \
  --pdf paper.pdf \
  --reader 'output/论文_中文精读.html' \
  --source-map work/source_map.json
```

## 仓库内容

- **翻译 skill**包含讲解与翻译流程、内容规范、PDF 取材脚本和双页构建脚本。[查看 SKILL.md](lato-paper-reader/SKILL.md)
- **网页模板**包含 PDF 对照页面、同步滚动逻辑、阅读历史和随包分发的 PDF.js 运行资源。[查看模板目录](lato-paper-reader/assets/web_template/)
