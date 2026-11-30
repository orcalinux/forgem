# ForgeM identity: Wireline M

The Rising Edge concept was rejected. The current direction follows the open-line,
single-weight character of the user's BootWire reference (`bootwire-mark.svg`).
ForgeM uses its own M geometry, not BootWire's B path. Two full-height stems meet
a deep central valley, creating a distinctive, symmetric wireform without a
microchip enclosure or another hexagon.
The navy tile has no gradient. The interface accent and semantic action hues remain
separate from the brand.

![Three independent logo directions](concepts.png)

The three preceding original concepts are retained for comparison:

| Concept | Idea | Assessment |
|---|---|---|
| [A · Rising Edge](concept-a-rising-edge.svg) | A filled monogram drawn as a digital signal. | Rejected after user review; too heavy relative to the requested reference. |
| [B · Crosspoint](concept-b-crosspoint.svg) | Intersecting routing paths and two terminals, inspired by a digital-system interconnect rather than a literal microchip. | Distinctive at large sizes; the crossing becomes busy at small sizes and lacks the monogram's immediate recognition. |
| [C · Forged Joint](concept-c-forged-joint.svg) | Two opposing billets join around a precise negative space, representing construction and transformation. | Bold and compact, but less specific to firmware and less recognizable than the selected M. |

**Selected: [D · Wireline M](concept-d-wireline.svg).** The untiled mark uses a
30-unit grid, a 2.5-unit stroke and round caps/joins. Its scale review below includes
16, 24, 32, 48, 64, 128 and 256 pixels. Earlier concept SVGs remain editable.

The final M was selected over three reviewed M treatments: a standard angular
wireform (selected), a closed "forged fold" with a top rail, and an open dual-chevron.
The standard wireform retained the clearest silhouette at 16 px while keeping the
same single-path, round-cap character as the reference.

## Production assets

- `forgem/ui/assets/brand/forgem-icon.svg`: standalone tile, `#82B9F5` on `#152C45`.
- `forgem-mark.svg`: untiled light-surface mark, `#245B97`.
- `forgem-mark-dark.svg`: untiled dark-surface mark, `#82B9F5`.
- `forgem-mono.svg`: one-colour `currentColor` source.
- `packaging/icons/forgem-{16,24,32,48,64,128,256,512,1024}.png`.
- `packaging/icons/forgem.ico`: seven PNG-backed sizes from 16 through 256 px.
- `packaging/icons/forgem.icns`: seven standard sizes from 16 through 1024 px.

The assets are original ForgeM artwork under the repository's MIT license. They
contain no third-party logos. UI action icons are separately licensed Lucide assets.

## Usage

Use the tile for the application/window/desktop icon and About. Use the untiled mark
on the start page. Keep its proportions; never rotate, stretch, recolour arbitrarily
or put it inside another badge. Leave at least 3 grid units around the untiled mark.

The same icon is used in both desktop themes. The untiled mark adapts to its background.
The distribution icon and the brighter dark-theme focus accent have different jobs.

Regenerate all outputs with:

```sh
.venv/bin/python scripts/export_brand.py
./run.sh --install-desktop
```

The latter installs a source-checkout launcher and icon theme entries for the current
Linux user. `.ico` and `.icns` are distribution inputs; this phase does not build signed
Windows or macOS application bundles.

## Size and background review

Each row below is actual SVG output at 16, 24, 32, 48, 64, 128 and 256 px, left to right:
application tile on dark/light, untiled mark on dark/light, monochrome on dark/light.
This is a logo study, not a screenshot of the IDE.

![Production mark at required sizes and backgrounds](icon-sizes.png)
