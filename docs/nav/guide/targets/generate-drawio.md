# Generate Draw.io

Turn a dbt project into an ERD you'd actually want to put in a slide deck: color-coded subject areas, lines that never hide behind tables, and a layout that reads left to right from dimensions to facts. Then keep editing it in draw.io like any other diagram.

## Showcase: a real-world warehouse

Everything below comes from the dimensional layer of [MIT Open Learning's data platform](https://github.com/mitodl/ol-data-platform), straight out of dbterd with no hand-tuning. Drag to pan, scroll to zoom, or open either diagram full screen from its toolbar.

### Up close: the orders star

One fact table, the dimensions it points at, and the fact that hangs off it: 7 tables, 10 relationships. Every line lands on the exact row it joins, `#`/`→` mark keys, and the `1`/`N` at each end tell you which way the cardinality runs.

<div class="drawio-embed"><div class="mxgraph" style="max-width:100%;height:620px;" data-mxgraph='{"highlight":"#1f6f7a","nav":true,"resize":false,"toolbar":"zoom layers lightbox","lightbox":true,"url":"../../../assets/drawio/mit-open-learning-orders.drawio"}'></div></div>

??? example "Zoomed out: the whole dimensional layer (51 tables, 58 relationships)"
    Dimensions and transaction facts together. Subject areas get their own colour, shared dimensions stay neutral, and lines that skip a column thread through the gaps instead of hiding behind tables.

    <div class="drawio-embed"><div class="mxgraph-lazy" style="max-width:100%;height:640px;width:100%;" data-mxgraph='{"highlight":"#1f6f7a","nav":true,"resize":false,"toolbar":"zoom layers lightbox","lightbox":true,"url":"../../../assets/drawio/mit-open-learning-warehouse.drawio"}'></div></div>

<script type="text/javascript" src="https://viewer.diagrams.net/js/viewer-static.min.js"></script>
<script>
  document.addEventListener("toggle", function (event) {
    if (event.target.open && event.target.querySelector(".mxgraph-lazy") && window.GraphViewer) {
      GraphViewer.processElements("mxgraph-lazy");
      event.target.querySelectorAll(".mxgraph-lazy").forEach(function (el) { el.classList.remove("mxgraph-lazy"); });
    }
  }, true);
</script>

??? tip "Can't see the interactive diagrams? Here are snapshots"
    ![The orders star up close: tfact_order with its dimensions and tfact_enrollment_order](./../../../assets/images/drawio-showcase-focus.png){ .drawio-snapshot }
    ![MIT Open Learning dimensional warehouse rendered by dbterd's drawio target](./../../../assets/images/drawio-showcase-overview.png){ .drawio-snapshot }

[:material-download: Orders star .drawio](../../../assets/drawio/mit-open-learning-orders.drawio){ .md-button } [:material-download: Whole layer .drawio](../../../assets/drawio/mit-open-learning-warehouse.drawio){ .md-button }

Open either one in draw.io and poke around: it's a normal diagram, so drag, restyle and annotate to your heart's content.

Want to reproduce them? A manifest from `dbt parse` is all it takes, no warehouse connection needed:

```bash
git clone --depth 1 https://github.com/mitodl/ol-data-platform.git
cd ol-data-platform/src/ol_dbt
dbt deps && dbt parse  # dbt-core>=1.12 and any Trino profile

# the whole dimensional layer
dbterd run -t drawio -enf table -s "wildcard:*.dim_*" -s "wildcard:*.tfact_*"

# the orders star: pick tables by exact name
dbterd run -t drawio -enf table \
  -s exact:model.open_learning.tfact_order \
  -s exact:model.open_learning.tfact_enrollment_order \
  -s exact:model.open_learning.dim_date \
  -s exact:model.open_learning.dim_discount \
  -s exact:model.open_learning.dim_platform \
  -s exact:model.open_learning.dim_product \
  -s exact:model.open_learning.dim_tax_rate
```

<small>Generated from [mitodl/ol-data-platform](https://github.com/mitodl/ol-data-platform) at commit `41fe7f5`, © MIT Open Learning, BSD-3-Clause. Model and column names are theirs; the drawing is dbterd's.</small>

## 1. Produce dbt artifact files

Let's use [Jaffle-Shop](https://github.com/dbt-labs/jaffle-shop) as the example.

Clone it, then perform the `dbt docs generate` in order to generate the `/target` folder containing:

- `manifest.json`
- `catalog.json` (optional, adds warehouse column types; dbt 2.0 no longer writes it)

Or we can use the generated files found in the [samples](https://github.com/datnguye/dbterd/tree/main/samples/jaffle-shop)

## 2. Generate Draw.io (.drawio) file

```bash
dbterd run -t drawio -enf table
```

The output is a plain, uncompressed draw.io XML file, styled after the [drawio-design](https://github.com/MitchStares/drawio-design) ER gallery:

- Each entity is a rounded card with its resource type (`MODEL`, `SOURCE`, ...) as a small tag above the name
- Each subject area gets its own colour on the header, border and tag, so related tables read as a group at a glance. Shared dimensions that join several areas (think `dim_date` sitting between two stars) stay neutral instead of dragging everything into one colour, and tables with no relationships stay neutral too
- Rows show the column name on the left and its type on the right
- `#` marks a primary key, `→` marks a foreign key
- Relationships are orthogonal lines wired row-to-row, with cardinality labels (`1`, `N`, `0..N`) at each end

## 3. Open it

Open `output.drawio` with [app.diagrams.net](https://app.diagrams.net/), the draw.io desktop app, or the draw.io VS Code extension.

## 4. Take it to Visio or Lucidchart

The same file travels, layout and all, so there's no need for a separate target per tool.

**Visio**: export to `.vsdx` with the [draw.io desktop app](https://github.com/jgraph/drawio-desktop), either from `File > Export as > VSDX` or from the command line:

```bash
drawio -x -f vsdx target/output.drawio
```

**Lucidchart**: choose `File > Import`, pick the diagrams.net (draw.io) option, and upload `output.drawio`.

Both conversions are done by those tools, not dbterd, so a style or two may get lost in translation. Give the result a quick look before it lands in the board deck.

## How the layout is decided

No manual dragging required (though nobody will stop you). The same layout engine also draws the [Excalidraw](./generate-excalidraw.md) target, so both formats put every table in the same place:

- **Each connected group of tables gets its own band**, so unrelated subject areas never tangle their lines together. Bands are packed side by side into rows, aiming for a screen-shaped (16:9) canvas rather than an endless scroll
- **Parents sit left, children right**: tables are layered by their relationships, and parents (typically dimensions) are pulled right next to their nearest child to keep lines short
- **Cycles are broken, not obeyed**: when tables reference each other in a loop, one closing relationship is drawn right-to-left so the rest of the diagram keeps its flow
- **Crossings are minimized** by reordering each column around the average position of its neighbours, the classic trick layered-graph tools use
- **Hubs are centered** against their spokes, so a fact table sits in the middle of its dimensions
- **Every parent row owns a vertical channel** in the gutter, so lines from different keys never overlap, while lines from the same key share one trunk
- **Lines never hide behind cards**: a relationship that skips a column travels along a lane above or below its band and drops in through a bus next to the target column, instead of cutting through the tables in between
- **Very tall columns wrap** into side-by-side sub-columns, so a fact table referenced by forty dimensions doesn't turn your ERD into a scroll
- **Tables without relationships** are packed into a screen-shaped grid underneath, each one dropped into the shortest column
- **Unknown column types are left blank**: without a `catalog.json` (e.g. dbt 2.0 or plain `dbt parse`), types are unknown, and printing "unknown" on every row is noise, not information

Prefer a different shape? `Arrange > Layout` in draw.io has plenty of alternatives.
