# Generate Draw.io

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
- Rows show the column name on the left and its type on the right
- `#` marks a primary key, `→` marks a foreign key
- Relationships are orthogonal lines wired row-to-row, with cardinality labels (`1`, `N`, `0..N`) at each end

## 3. Open it

Open `output.drawio` with [app.diagrams.net](https://app.diagrams.net/), the draw.io desktop app, or the draw.io VS Code extension.

## How the layout is decided

No manual dragging required (though nobody will stop you):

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
