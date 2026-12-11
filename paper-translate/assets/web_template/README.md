# 论文原文对照模板

以下命令从仓库根目录运行。输入是同一版本的原始 PDF 和已经生成的 中文精读 HTML。成品默认更新原精读文件，保留原文件名及讲解页的链接。需要保留独立副本时，可用 `--output` 指定同目录的新 HTML。

```bash
python3 paper-translate/assets/web_template/build.py \
  --pdf paper.pdf \
  --reader 'output/论文_中文精读.html' \
  --source-map work/source_map.json
```

每篇论文替换这三个输入路径即可。同一条命令可重复运行。构建使用 Python 3、PyMuPDF、beautifulsoup4 和 lxml。左侧按需渲染嵌入的 PDF，右侧复用现有译文里的文本、图表与公式。PDF.js、字体资源和脚本均随成品内嵌，可直接离线打开。阅读器右上角可打开原始 PDF。

也可以通过 Python 调用构建函数。将 `paper-translate/assets` 加入 `PYTHONPATH` 后导入 `web_template.build`。

```python
from web_template.build import build_reader

result = build_reader(
    "paper.pdf",
    "output/论文_中文精读.html",
    source_map="work/source_map.json",
)
```

## 指定对应位置

`--source-map` 接受已有的 `blocks` 列表。每块的 `id` 对应精读 HTML 中的元素 ID。`pages` 使用从 1 开始的 PDF 物理页序号。`original` 是该块英文原文。模板在指定页内匹配文字，根据原文行的坐标处理双栏和跨页段落。页图采用 PDF 旋转后的显示坐标。

对于公式、图表或扫描页，可直接给出 `rect`，单位为 PDF 点，原点在页面左上角。已有的裁图映射 `source_crops: {"fig1": [1, [53, 228, 560, 390]]}` 也可直接使用。跨页或跨栏处需要手动指定时，用 `regions` 给出各段的页码、矩形与译文切分位置。`start` 是本段在整块译文中的字符比例，第一段为 0。需要校正特殊版式时，可在块或矩形条目中用 `lane` 指定 `left`、`right` 或 `full`。切分会就近选择标点，并保留完整的行内公式。

```json
{
  "blocks": [
    {"id": "p1", "original": "Exact source paragraph.", "pages": [2]},
    {"id": "f1", "kind": "fig", "pages": [3], "rect": [52, 75, 292, 226]},
    {"id": "p2", "pages": [3, 4], "regions": [
      {"page": 3, "rect": [312, 650, 555, 720], "start": 0},
      {"page": 4, "rect": [53, 67, 290, 131], "start": 0.56}
    ]}
  ]
}
```

已有逐块原页按钮和英文原文时，也可以省略 `--source-map`。仅有页码的块按页对齐，并按相邻锚点估算页内位置。构建结果中的 `rect`、`text`、`outline` 和 `page` 分别统计明确坐标、文字匹配、PDF 书签以及仅页码定位的片段。

桌面滚动任意一栏均带动另一栏。点击原文段落可定位到译文，点击译文可标记对应的原文区域。插图沿用 PDF 裁图或作者原图，图内文字与图例保留原样，图注另行翻译。窄屏用“原文 PDF / 中文译文”切换，保留阅读位置。“中文精读”进入原有阅读模式。用 `#pair-page-3` 这样的链接可直接定位到原 PDF 第 3 页。

点击译文中的图、表或公式，选择“适应宽度”或 150%–400% 缩放。查看器依据图片清单中的 `rect` 或按图片 key 提供的 `source_crops`，从嵌入的 PDF 重新渲染对应区域。原页图也支持重新渲染。未提供裁剪位置时，查看器使用内嵌图片。已有成品可以从 `paper.json` 重新生成两页，再运行对照构建来启用这项功能。

两栏共用页高。原文栏上方的“原文对齐”默认选“自动”，在页边空间充足时等比放大，最多 10%。选“只加留白”可保留原始显示比例，选“优先放大”可利用更多空白页边，最多放大 25%。系统从原始 PDF 检测空白行和栏间空隙，在合适的位置补白，让对应段落和图表从同一高度开始。密集插图、通栏表格或扫描页缺少可靠分界时，保留整个图文区域，在其边界对齐。右上角“打开 PDF”可查看原始分页。

点开 PDF 内部引用、译文中的引文号、图表或目录后，用“返回上次位置”回到跳转前的阅读位置。连续跳转时可逐次返回。默认原位构建时，也为同目录下有双向链接的 讲解页加入这个按钮。

模板在本目录统一维护。`template.html` 提供页面结构，`reader.css`、`reader.js` 和 `pdf-renderer.js` 提供样式与阅读逻辑。PDF.js 的固定发行版与许可证打包在同目录的 zip 中。
