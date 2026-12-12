<div style="display: flex; align-items: center; justify-content: space-between;">
  <div>
    <h1 style="margin: 0;">dbterd</h1>
    <p style="margin: 0; font-weight: bold;">Generate ERD-as-a-code from your dbt projects</p>
  </div>
  <img src="docs/assets/logo.svg" alt="dbterd logo" width="200" height="80">
</div>

Transform your dbt artifact files or metadata into stunning Entity Relationship Diagrams using multiple formats: DBML, Mermaid, PlantUML, GraphViz, D2, DrawDB, Draw.io, Excalidraw, and a canonical JSON payload

[![docs](https://img.shields.io/badge/docs-visit%20site-blue?style=flat&logo=gitbook&logoColor=white)](https://dbterd.datnguye.me/)
[![PyPI version](https://badge.fury.io/py/dbterd.svg)](https://pypi.org/project/dbterd/)
![python-cli](https://img.shields.io/badge/CLI-Python-FFCE3E?labelColor=14354C&logo=python&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![python](https://img.shields.io/badge/Python-3.10|3.11|3.12|3.13-3776AB.svg?style=flat&logo=python&logoColor=white)](https://www.python.org)
[![codecov](https://codecov.io/gh/datnguye/dbterd/graph/badge.svg?token=N7DMQBLH4P)](https://codecov.io/gh/datnguye/dbterd)

[![dbterd stars](https://img.shields.io/github/stars/datnguye/dbterd.svg?logo=github&style=for-the-badge&label=Star%20this%20repo)](https://github.com/datnguye/dbterd)

<div align="center">

### Sponsored by GitAds
[![Sponsored by GitAds](https://gitads.dev/v1/ad-serve?source=datnguye/dbterd@github)](https://gitads.dev/v1/ad-track?source=datnguye/dbterd@github)

<!-- GitAds-Verify: KHY1BVKH7W6UIGSKX7AOWMA6LBQH9FVS -->

</div>

![dbt parse, dbterd run, then the ERD of a 900-model project in Excalidraw](docs/assets/images/demo.gif)

## 🚀 Quick Start

```bash
pip install dbterd --upgrade
dbterd run -ad samples/dbtresto
```

That's the whole ritual. Prefer clicking? The **[dbterd for VS Code](https://github.com/datnguye/dbterd-vscode)** extension draws interactive ERDs right in your editor.

> Requires Python 3.10+ (on 3.9, pin `dbterd==1.25.*`). Keep [`artifact-parser`](https://github.com/datnguye/artifact-parser) current so new dbt versions parse: `pip install "artifact-parser[dbt]" --upgrade`.

## 🎯 Relationship Detection

- **[Test relationships](https://docs.getdbt.com/reference/resource-properties/data-tests#relationships)** *(default)*: dbt `relationships` data tests
- **[Semantic entities](https://docs.getdbt.com/docs/build/entities)** (`-a semantic`): dbt Semantic Layer entities
- **[Model contracts](https://docs.getdbt.com/docs/collaborate/govern/model-contracts)** (`-a model_contract`): `foreign_key` constraints (dbt 1.9+)

Reads `manifest.json`/`catalog.json`, or the dbt 2.0 info schema with `--info-schema`. See [Choose the Parser](https://dbterd.datnguye.me/latest/nav/guide/choose-algo.html).

## 🎨 Supported Output Formats

| Format | Description | Use Case |
|--------|-------------|----------|
| **[DBML](https://dbdiagram.io/d)** | Database Markup Language | Interactive web diagrams |
| **[Mermaid](https://mermaid-js.github.io/mermaid-live-editor/)** | Markdown-friendly diagrams | Documentation, GitHub |
| **[PlantUML](https://plantuml.com/ie-diagram)** | Text-based UML | Technical documentation |
| **[GraphViz](https://graphviz.org/)** | DOT graph description | Complex relationship visualization |
| **[D2](https://d2lang.com/)** | Modern diagram scripting | Beautiful, customizable diagrams |
| **[DrawDB](https://drawdb.vercel.app/)** | Web-based database designer | Interactive database design |
| **[Draw.io](https://app.diagrams.net/)** | diagrams.net XML | Polished, hand-tweakable diagrams; exports to Visio, imports into Lucidchart |
| **[Excalidraw](https://excalidraw.com/)** | Hand-drawn-style whiteboard scene | Sketching and annotating around the model |
| **[JSON](https://dbterd.datnguye.me/latest/nav/guide/targets/generate-json.html)** | Canonical, schema-validated ERD payload | Tooling & integrations (VS Code extension, custom apps) |

## 💡 Usage

```bash
dbterd init                                    # save your options to .dbterd.yml, then just `dbterd run`
dbterd run -ad samples/dbtresto -t mermaid -s schema:mart -ns model.dbt_resto.staging
dbterd run -ad samples/dbtresto -t excalidraw -enf table
```

```python
from dbterd.api import DbtErd

erd = DbtErd(target="mermaid").get_erd()  # the whole project
dim_prize = DbtErd(target="mermaid").get_model_erd(node_unique_id="model.dbt_resto.dim_prize")  # one model and its neighbours
```

Every flag is in the [CLI reference](https://dbterd.datnguye.me/latest/nav/guide/cli-references.html); config files in the [configuration guide](https://dbterd.datnguye.me/latest/nav/guide/configuration-file.html).

## 🌟 Ecosystem

Companion projects that build on `dbterd`:

| Project                  | What it does |
|--------------------------|--------------|
| [<img src="https://github.com/datnguye/dbterd-vscode/raw/main/extension/icon.png" alt="dbterd-vscode" width="40" height="40">](https://github.com/datnguye/dbterd-vscode) | **[dbterd-vscode](https://github.com/datnguye/dbterd-vscode)** — a VS Code extension that turns your dbt project into interactive ERDs without ever leaving your editor, powered by `dbterd` under the hood. |
| [<img src="https://dbdocs.datnguye.me/latest/assets/logo.svg" alt="dbdocs" height="40">](https://dbdocs.datnguye.me/latest/) | **[`dbdocs`](https://dbdocs.datnguye.me/latest/)** — an alternative dbt docs site — catalog, ERD, and column-level lineage baked into a single self-contained HTML file. |
| [<img src="https://raw.githubusercontent.com/datnguye/dbterd-diff/main/docs/assets/logo.svg" alt="dbterd-diff" height="40">](https://github.com/datnguye/dbterd-diff) | **[`dbterd-diff`](https://github.com/datnguye/dbterd-diff)** — shows what a pull request changes in your ERD, as an HTML page and a PR comment. See a [sample run](https://github.com/datnguye/dbterd-diff/actions/runs/47073626255) and [its HTML diff](https://dbterd.datnguye.me/latest/assets/erd-diff/jaffle-shop.html). |
| [<img src="https://raw.githubusercontent.com/datnguye/artifact-parser/main/docs/assets/logo.svg" alt="artifact-parser" height="40">](https://github.com/datnguye/artifact-parser) | **[`artifact-parser`](https://github.com/datnguye/artifact-parser)** — a pluggable framework that converts JSON artifacts into typed, validated Python objects |

## 🤝 Contributing

Bugs, ideas, typo fixes: all welcome. Start with the **[Contributing Guide](https://dbterd.datnguye.me/latest/nav/development/contributing-guide.html)**, ask in [Discussions](https://github.com/datnguye/dbterd/discussions), or [report an issue](https://github.com/datnguye/dbterd/issues). Enjoying it? ⭐ the repo or [buy me a coffee](https://www.buymeacoffee.com/datnguye).

[![buy me a coffee](https://img.shields.io/badge/buy%20me%20a%20coffee-donate-yellow.svg?logo=buy-me-a-coffee&logoColor=white&labelColor=ff813f&style=for-the-badge)](https://www.buymeacoffee.com/datnguye)

## 👥 Contributors

Thanks to everyone who turned "wouldn't it be nice if..." into working code. 🙏

<a href="https://github.com/datnguye/dbterd/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=datnguye/dbterd" />
</a>

<a href="https://star-history.dera.page/#datnguye/dbterd&type=date">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://star-history.dera.page/svg?repos=datnguye/dbterd&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://star-history.dera.page/svg?repos=datnguye/dbterd&type=date&legend=top-left" />
   <img alt="Star History Chart" src="https://star-history.dera.page/svg?repos=datnguye/dbterd&type=date&legend=top-left" />
 </picture>
</a>

---

<div align="center">

**Made with ❤️ by the dbterd community**

</div>
