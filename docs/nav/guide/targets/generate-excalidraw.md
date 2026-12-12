# Generate Excalidraw

Turn a dbt project into an [Excalidraw](https://excalidraw.com) scene: the same layout as the [Draw.io](./generate-drawio.md) target (subject-area colours, parents left of children, lines wired row to row), drawn as shapes you can scribble all over. Crow's-foot ends included, napkin optional.

## Showcase: the dbtresto sample

Straight out of dbterd from the [dbtresto sample](https://github.com/datnguye/dbterd/tree/main/samples/dbtresto), no hand-tuning. Drag to pan, scroll to zoom.

<div id="excalidraw-demo" style="height:640px;border:1px solid #e0e0e0;border-radius:8px;"></div>

<script type="module">
  import React from "https://esm.sh/react@19.1.0";
  import { createRoot } from "https://esm.sh/react-dom@19.1.0/client";
  import { Excalidraw } from "https://esm.sh/@excalidraw/excalidraw@0.18.1?deps=react@19.1.0,react-dom@19.1.0";

  window.EXCALIDRAW_ASSET_PATH = "https://esm.sh/@excalidraw/excalidraw@0.18.1/dist/prod/";
  const scene = await (await fetch("../../../assets/excalidraw/dbtresto.excalidraw")).json();
  createRoot(document.getElementById("excalidraw-demo")).render(
    React.createElement(Excalidraw, {
      initialData: { elements: scene.elements, appState: scene.appState },
      excalidrawAPI: (api) => api && setTimeout(() => api.scrollToContent(undefined, { fitToViewport: true }), 300),
      viewModeEnabled: true,
      zenModeEnabled: true,
    }),
  );
</script>
<link rel="stylesheet" href="https://esm.sh/@excalidraw/excalidraw@0.18.1/dist/prod/index.css">

??? tip "Can't see the interactive diagram? Here is a snapshot"
    ![dbtresto rendered by dbterd's excalidraw target](./../../../assets/images/excalidraw-showcase.png)

[:material-download: dbtresto .excalidraw](../../../assets/excalidraw/dbtresto.excalidraw){ .md-button }

## 1. Produce dbt artifact files

Let's use [Jaffle-Shop](https://github.com/dbt-labs/jaffle-shop) as the example.

Clone it, then perform the `dbt docs generate` in order to generate the `/target` folder containing:

- `manifest.json`
- `catalog.json` (optional, adds warehouse column types; dbt 2.0 no longer writes it)

Or we can use the generated files found in the [samples](https://github.com/datnguye/dbterd/tree/main/samples/jaffle-shop)

## 2. Generate the Excalidraw (.excalidraw) file

```bash
dbterd run -t excalidraw -enf table
```

What you get:

- Each table is a grouped card: a coloured header with its resource type and name, then one row per column, so it moves as one piece
- `#` marks a primary key, `→` marks a foreign key
- Relationships are elbow arrows bound to both cards, leaving and entering at the exact rows they join, with crow's-foot ends for the cardinality
- It looks hand-drawn, the Excalidraw way: sketchy outlines, Excalifont titles, and rows in Comic Shanns, a hand-drawn monospace font, so the type column still lines up. Prefer it crisp? Select all and set the sloppiness to "Architect"

## 3. Open it

Drop `output.excalidraw` onto [excalidraw.com](https://excalidraw.com), or open it with the Excalidraw VS Code extension or the Obsidian Excalidraw plugin. Move cards around and the arrows follow.
