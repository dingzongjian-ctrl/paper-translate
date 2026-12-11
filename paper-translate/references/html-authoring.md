# HTML 组装契约

`build_reader.py` 读取 JSON 配置与 UTF-8 HTML 片段，将本地图片内嵌后生成联动双页；旧配置可兼容输出单页。构建只用 Python 标准库。不要让模型生成 Base64。所有配置内相对路径按配置所在目录解析；图片清单的 path 按清单所在目录解析。

## 双页配置（新的默认）

保留下面已有的翻译配置字段，再加入 `explanation`。根 `sections` 仍是按原文顺序排列的完整翻译；`explanation.sections` 则恰好为 motivation、insight、method 三节，顺序固定，每节有一个或多个讲解节点。节点内可使用自然段、图示、公式或小标题，不另造第四条主线。

```json
{
  "explanation": {
    "problem": "在什么具体条件下，想由什么得到什么，遇到了什么障碍？按原文填写。",
    "thesis": "因为既有路线受某条件限制，作者抓住某关键关系，因此提出某种方法。按原文填写并标识必要的解读。",
    "sections": [
      {
        "role": "motivation",
        "title": "Motivation｜问题为什么难",
        "nodes": [
          {"id": "why-hard", "title": "旧办法卡住的具体位置", "body_file": "story/motivation.html", "sources": [{"id": "p001", "label": "任务设定与既有局限"}]}
        ]
      },
      {
        "role": "insight",
        "title": "Insight｜换一个角度看问题",
        "nodes": [
          {"id": "key-insight", "title": "让新思路成立的关系", "body_file": "story/insight.html", "sources": [{"id": "p002", "label": "关键关系"}, {"id": "e001", "label": "公式（1）"}]}
        ]
      },
      {
        "role": "method",
        "title": "Method｜把洞见落成步骤",
        "nodes": [
          {"id": "how-it-works", "title": "跟随一个样本走完方法", "body_file": "story/method.html", "sources": [{"id": "p003", "label": "方法步骤"}, {"id": "f001", "label": "整体框架图"}]}
        ]
      }
    ]
  }
}
```

这里的 p001、p002、p003、e001、f001 都必须是实际翻译 HTML 中的内容元素 ID；替换为本篇真实标识，不凭示例新增不存在的公式或图。可链接 article、section、figure、div、p、li；优先精确到对应段落、公式或图表，不只链接章节首页。每个节点至少一个 sources 项，每项包含真实 id 与读者能理解的 label。多个节点可共享依据，同一节点也可关联多个原文块。

节点 body_file 与 body_html 二选一，仅提供实际讲解正文，不再重复生成 article.story-node、标题或依据链接。构建器自动生成节点外壳与链接，并在所引用的翻译块插入对应“相关讲解”回链。problem 和 thesis 为必填纯文本；title_zh 可选，默认采用论文中文标题。先阅读 explanation-guide.md，把因果讲解写好，再填此配置；满足 schema 不代表讲解合格。

```bash
python3 <skill-dir>/scripts/build_reader.py <work-dir>/paper.json --output <output-dir>/<论文简称>_中文精读.html
```

自动另生成同目录 `<论文简称>_论文讲解.html`。可用 `--explanation-output <output-dir>/<自定义名称>.html` 指定第二文件名，但两份文件必须不同且在同一目录。相对链接支持中文、空格等文件名；移动或分享时保留两份文件及原文件名。构建前同时校验两页和所有自动生成的跨页目标，链接错误时不写出新页面。

讲解节点可复用根 images/image_manifests 中的图片，也可登记只供讲解页使用的教学图，使用同样的 img[data-key]。教学图须明确标注非原文，宜用 group: illustration。双页模式检查图片是否至少在其中一页使用，统计按每页实际展示计算。讲解页只嵌入所用素材，不重复整套原页图集；需要核对原页时通过 sources 跳到翻译页对应图/公式，再打开原 PDF 页。不要在讲解正文写指向不存在本页页图的 data-view="pageN"。

两页共用外观设置，翻译模式由翻译页单独记忆。顶部页签切换到对页首页，正文依据和回链定位到具体节点。有原始 PDF 时，调用 Skill 内的并排模板，在翻译页同步滚动两栏。“返回上次位置”支持从引用、目录或同目录的配套讲解返回到跳转前的阅读位置。论文插图使用作者原图，中文图注放在 figcaption。讲解主体不要标 kind: extra，原文附录也不要标 extra。详见[对照模板说明](../assets/web_template/README.md)。

缺少 explanation 的旧 JSON 仍生成一个翻译页；这仅用于旧文件或用户明确只要翻译的情形，不能作为完成新的默认双页请求。

## 翻译页配置

```json
{
  "short_title": "论文简称",
  "title_zh": "论文中文标题",
  "title_en": "Original Paper Title",
  "subtitle": "中文全文翻译 · 论文精读",
  "source_label": "用户提供的 paper.pdf",
  "authors_html": "First Author<sup>1</sup> · Second Author<sup>2</sup>",
  "affiliations_html": "1 原文机构　2 原文机构<br>已核对的版本和日期",
  "coverage_status": "partial",
  "coverage_note": "示例仅演示结构；正式全文核对后改为 complete 并更新此说明。",
  "edition": ["实际核对的参考文献数量或版本信息"],
  "reading_guide_html": "<p>白色正文为完整中文翻译；蓝色栏为补充讲解。英文可逐段展开。</p><p>按真实情况说明图、表、公式和原页来源。</p>",
  "quick_links": [{"target": "method", "label": "阅读方法"}],
  "image_manifests": ["source/images.json"],
  "images": [],
  "sections": [
    {"id": "abstract", "title": "摘要", "body_file": "sections/abstract.html"},
    {"id": "method", "title": "3 方法", "body_file": "sections/method.html"},
    {"id": "method-a", "title": "3.1 子节", "toc_level": 1, "body_html": "<p>实际内容。</p>"},
    {"id": "walkthrough", "title": "方法流程速查", "kind": "extra", "body_file": "sections/walkthrough.html"},
    {"id": "glossary", "title": "术语与符号", "kind": "extra", "body_file": "sections/glossary.html"}
  ]
}
```

每节恰好提供 body_file 或 body_html 之一。toc_level: 1 为子节；kind: extra 让本节及链接随纯译文模式隐藏。按列表顺序显示，子节可做相邻 section。kicker 可覆盖小标题，默认“全文译文”或“阅读辅助 · 非原文”。

coverage_status 省略时为 partial，必须提供具体 coverage_note；人工核对完整后才设 complete。素材数量自动统计，其他统计核对后填 edition。无 PDF 时省略页图相关字段与承诺。footer_html、storage_key 可选；默认按论文标题派生独立设置记忆键。

## 源图与页图

图片记录放入 images，或放入结构为 `{"images": [...]}` 的清单：

```json
{"key":"fig1","path":"crops/fig1.png","group":"fig","page":3,"rect":[45,90,555,345],"alt":"图 1：实际图意","label":"原文图 1"}
```

key 唯一，以英文字母开头，仅含字母、数字、下划线和连字符。正文用 `<img data-key="fig1">`，支持 PNG/JPEG/WebP/GIF。group 通常为 fig/table/eq/page，同组按正文顺序切换。page 为 PDF 一基页序号，有 page 时须提供对应 pageN 页图。PDF 裁图的 `rect` 描述与预览相同的原文区域，放大时可用内嵌 PDF 重绘。也可在 `source_map.json` 的 `source_crops` 中按图片 key 给出位置。直接使用作者高分辨率素材时，保留图片的原始像素。

页图必须用 key: pageN、group: page、page: N，自动生成末尾图集。来源按钮用 data-view="pageN"，跨页段落可放两个按钮。缺图、重复 ID、断裂锚点或未使用的已注册图片会导致构建报错。

PDF 裁剪 helper 的清单是数组。rect 单位为 PDF point，基于页面显示坐标，左上角为原点，不是预览图片像素坐标。旋转页须先核对 page-text.json 中 rotation 和实际页图，不能直接套用未旋转的 OCR 坐标。

```json
[
  {"key":"fig1","page":3,"rect":[45,90,555,345],"group":"fig","alt":"图 1：实际图意"},
  {"key":"eq1","page":3,"rect":[70,390,530,435],"group":"eq","alt":"公式（1）：按原式描述符号","label":"原文公式（1）"}
]
```

```bash
python3 <skill-dir>/scripts/prepare_pdf.py <source.pdf> --out <work-dir>/source --crops <work-dir>/crops.json
```

输出全部页 PNG、300 DPI 裁剪 PNG、带坐标的 page-text.json 和包含裁剪矩形的 images.json。可用 `--crop-dpi` 调整预览分辨率。需要压缩包含细文字的预览时，可用无损 WebP 并更新路径。保留 crops.json 供回溯。提取文本的阅读顺序仍需核对，扫描页需另行 OCR。

## 无 PDF 输入与工作映射

若输入只是用户粘贴的正文，省略 images 和 image_manifests；逐段给出真实位置，使用普通文字来源标记，不创建 pageN：

```html
<article class="paragraph" id="p001">
  <div class="block-meta"><span>来源：用户提供正文，第 1 节第 1 段</span></div>
  <div class="zh"><p>该段的完整中文译文。</p></div>
  <details class="english"><summary>展开英文原文</summary><div lang="en"><p>Exact supplied paragraph.</p></div></details>
</article>
```

讲解节点的 sources 仍引用 p001，联动不依赖 PDF。若有真实来源 HTML 链接，可另外加入对应链接，但不能伪造原页入口。

source_map.json 记录全文核对结果，也是项目并排模板的可选位置输入。可采用这个最小格式，并随制作更新：

```json
{
  "source": {"type": "provided_text", "label": "用户提供的正文"},
  "blocks": [
    {"id": "p001", "type": "paragraph", "source_locator": "第 1 节第 1 段", "original": "实际原文", "translation": "实际译文", "translation_status": "pending"}
  ],
  "explanation_links": [{"node_id": "why-hard", "source_ids": ["p001"]}]
}
```

核对过的块将 translation_status 更新为 checked；遗漏或不清楚的内容保留并注明原因。PDF 来源可增添 page 和 rect，编号图表/公式可增添原编号。最终以 paper.json 的 nodes[].sources 生成链接，检查它与工作映射一致。

## 标准内容块

以下仅演示标记结构。替换文字、编号、源页与解释。只写 body 片段，不加 section 外壳、全局 CSS 或 script。

```html
<article class="paragraph" id="p001">
  <div class="block-meta"><span>中文译文</span><button class="source-link" data-view="page1">原 PDF · 第 1 页 ↗</button></div>
  <div class="zh"><p>忠实完整译文。</p></div>
  <details class="english"><summary>展开英文原文</summary><div lang="en"><p>Exact source paragraph.</p></div></details>
  <aside class="explanation"><div class="note-label">精读讲解 · 非原文</div><p>具体解释。</p></aside>
</article>

<article class="paper-figure" id="f001">
  <div class="block-meta"><span>原文图 1</span><button class="source-link" data-view="page3">原 PDF · 第 3 页 ↗</button></div>
  <figure><button class="image-button" data-view="fig1" aria-label="放大论文图 1"><img data-key="fig1"><span class="zoom-hint">点击放大</span></button><figcaption>完整中文图注。</figcaption></figure>
  <details class="english"><summary>展开英文原文</summary><div lang="en">Exact original caption.</div></details>
  <aside class="explanation"><div class="note-label">精读讲解 · 非原文</div><p>面板、图例、阅读方式与结论边界。</p></aside>
</article>

<figure class="equation" id="e001">
  <div class="equation-heading"><span>公式（1）</span><button class="source-link" data-view="page3">原 PDF · 第 3 页 ↗</button></div>
  <button class="image-button" data-view="eq1" aria-label="放大公式（1）"><img data-key="eq1"></button>
  <figcaption>精读讲解 · 非原文：符号、维度与直觉。</figcaption>
</figure>

<article class="paper-table" id="t001">
  <div class="block-meta"><span>原文表 1</span><button class="source-link" data-view="page3">原 PDF · 第 3 页 ↗</button></div>
  <p class="table-caption">完整中文表注。</p>
  <div class="table-scroll"><table><thead><tr><th>方法</th><th>误差 ↓</th></tr></thead><tbody><tr><td>原方法名</td><td>原数值</td></tr></tbody></table></div>
  <details class="table-original"><summary>核对原表截图</summary><button class="image-button" data-view="table1"><img data-key="table1"></button></details>
  <details class="english"><summary>展开英文原文</summary><div lang="en">Exact original table caption.</div></details>
  <aside class="explanation"><div class="note-label">精读讲解 · 非原文</div><p>比较条件与指标含义。</p></aside>
</article>

<article class="reference" id="ref1"><div class="reference-num">[1]</div><div><h3>参考文献中文题名</h3><div class="reference-original" lang="en">完整原始著录信息。</div></div></article>
<dl class="glossary"><dt>术语 / English</dt><dd>本文语境中的定义。</dd></dl>
```

引文使用真实局部锚点，如 `<a href="#ref1">[1]</a>`；复制源 HTML 时重映射原 ID。普通文本里的 `<`、`&` 使用 HTML 转义。保留可信 MathML/语义标记；不要带入源网站脚本、事件属性、iframe 或外部资源。构建器拒绝这些内容，但不是面向任意恶意 HTML 的完整安全清洗器，只传入代理编写和核对过的片段。

三模式由模板统一处理：默认中文+讲解、纯中文、全展开中英+讲解。extra 必须显式标注；原文附录或影响声明不是 extra，纯译文模式也需保留。
