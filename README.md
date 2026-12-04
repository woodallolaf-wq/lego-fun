# lego fun

**Give it a LEGO set and an idea. It builds that idea out of the set's pieces.**

Say you own the Iconic Pirate Ship (31387) and type *"a cool sports car"*. You get a 3D model of a sports car made only from the pirate ship's pieces. It comes with step-by-step building, a list of the parts it used and the ones left over, and an LDraw file you can open in BrickLink Studio, LeoCAD or LDView.

![A sports car built from the Iconic Pirate Ship's pieces](docs/sports-car.png)

- It builds only the thing you asked for.
- It uses as much of the set as it can (this car uses 535 of the pirate ship's 1,074 pieces).
- Nothing has to move unless you say so ("a car with wheels that turn").

## Try it

You need Python 3.9 or newer. There's nothing else to install.

```
python remix.py setup                              # once: downloads the LEGO catalog (~16 MB)
python remix.py app                                # opens a page: pick a set, type an idea, build it
python remix.py build 31387 "a cool sports car"    # or do it from the command line
```

The first build from a new set downloads the shapes of its parts from the [LDraw library](https://library.ldraw.org). That can take a few minutes once; after that it takes seconds. The 3D viewer loads three.js from the internet, so keep a connection.

![The page you get: the idea, the 3D model and how many pieces it used](docs/build-page.jpg)

## What you can ask for

| Say | Example |
|---|---|
| **what to build** | a car (sports, muscle, offroad, pickup), cottage, castle tower, lighthouse, step pyramid, tree, starfighter, robot, mosaic |
| **colors** | "a black car with white stripes and gold wheels" (a color right before a feature goes on that feature) |
| **size** | "a small house" (otherwise it builds the biggest version the pieces can fill well) |
| **extras on or off** | "with a driver", "no wing", "without stripes" |
| **moving parts** | "a car with wheels that turn" (a smaller car on real axles) |

`python remix.py ideas` lists everything it knows.

You can combine sets (`build 31120 10698 "a robot"`) or use your own collection as a CSV parts list (`--parts-csv mybricks.csv`, columns `part,color,quantity`, the format of Rebrickable's parts-list export). The app takes uploads of the same file.

## How it works

```
your pieces + "a cool sports car"
      |
      v
  intent.py      read the idea: a sports car, no colors named, nothing has to move
  objects/       lay out its shape on the LEGO grid, in regions (body, stripe, tyres, seats...),
                 and pick special parts on purpose: curved slopes, rims, lights, the set's minifigures
  colors.py      give each region a color the set has enough of, in shapes that fit
  filler.py      fill the shape with real pieces, bottom-up, outside first, nothing left floating
  builder.py     swap colors so the right ones show, try sizes from big to small and keep the best,
                 then use up leftover pieces inside the model
  export.py      write the 3D page and the LDraw file
```

A few things worth knowing:

- **Grid:** studs across, plates up (a brick is three plates tall).
- **Part shapes:** the real shape of every part (its size, where its studs are, which way a slope falls) is measured from its LDraw file, so special parts can be placed exactly.
- **Passing a size:** a size passes when about 95% of the shape is filled and about 88% of the outside is in the right colors. The biggest size that passes wins.

## Commands

| Command | What it does |
|---|---|
| `setup` | Download the catalog from Rebrickable and build the local database (`--force` to refresh). |
| `app` | The web page, at http://127.0.0.1:8765 (only your computer can reach it). |
| `build SET... "IDEA"` | Build an idea. Writes `out/<set>-<idea>/index.html` and `model.ldr`. Options: `--parts-csv`, `--seed`, `--out`, `--no-open`, `--offline`. |
| `ideas` | What it can build. |
| `search TEXT` | Find a set number by name. |
| `show SET` | What's in a set. |
| `match SET` | Official sets you could build from these pieces. |
| `alternates SET` | Fan-made alternate builds from Rebrickable (needs a free API key in `REBRICKABLE_API_KEY`). |

## Project layout

```
remix.py                    the command line (start here)
legoremix/
  pipeline.py               pieces + idea -> finished model; used by the command line and the app
  app.py, app.html          the local web page
  intent.py                 reading the idea
  objects/                  one blueprint per kind of thing
    car.py                    the main car (sports, muscle, offroad, pickup)
    roadster.py               a smaller car with wheels that really turn
    classic.py                cottage, tower, lighthouse, pyramid, tree, starfighter, robot, mosaic
  colors.py                 color words, and choosing colors for each region
  filler.py                 filling a shape with real pieces
  builder.py                size search, color swaps, retries, using up leftovers
  stock.py, parts.py        the pile of pieces, and what each kind of part is good for
  shape.py, minifig.py      shapes and placed pieces; seated minifigures
  export.py, viewer.html    the LDraw file and the 3D page
  catalog.py, ldraw.py      Rebrickable catalog and set inventories; LDraw part shapes
  matcher.py, api.py        official-set matching; Rebrickable API
docs/                       pictures for this README
data/, out/                 downloaded data and built models (made when you run it; not in the repo)
```

## Limits

- Special parts that aren't brick-shaped and that no blueprint asks for (hinges, clips, flags, minifig accessories...) stay unused.
- Sets with many colors in small amounts give patchier models. Combining sets helps.
- Minifigures are drawn with plain torsos and heads (their prints aren't in the LDraw library under Rebrickable's numbers), and a few parts with no LDraw file are drawn as boxes.

## Credits

Catalog data from [Rebrickable](https://rebrickable.com/downloads/); part shapes from the [LDraw parts library](https://library.ldraw.org); 3D rendering with [three.js](https://threejs.org).

LEGO is a trademark of the LEGO Group, which doesn't sponsor or endorse this project.
