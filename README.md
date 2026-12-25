# Wire Geist

A proportional font that draws git graphs. Paste the output of `git log --graph` and the lanes join up, refs become badges and Markdown gets formatted. The text stays plain text: all of it happens in the font's own substitution rules (GSUB) and colour layers (COLR), without JavaScript.

![The landing page: plain git log output on the left, the same text in Wire Geist on the right](docs/screenshot.png)

There are two fonts:

| | For | Letters |
| --- | --- | --- |
| **Wire Geist** | git graphs, notes, READMEs | Geist, with Geist Mono where things have to line up |
| **Wire Mono** | code blocks and anything on a grid | Geist Mono, draws lines and formats nothing |

## Use it

Take `WireGeist.woff2` or `WireGeist.ttf` from [`fonts/`](fonts).

```css
@font-face {
  font-family: "Wire Geist";
  src: url("/fonts/WireGeist.woff2") format("woff2");
}
@font-palette-values --wire-dark {
  font-family: "Wire Geist";
  base-palette: 1;
}
.wire {
  font: 16px/1.3 "Wire Geist", monospace;
  text-rendering: geometricPrecision;
  white-space: pre;
  overflow-x: auto;
}
@media (prefers-color-scheme: dark) {
  .wire { font-palette: --wire-dark; }
}
```

The font needs a line height of 1.3 and lines that do not wrap. `geometricPrecision` keeps browsers from rounding the width of every letter, which would push the sides of boxes out of line. Get a graph with:

```sh
git log --graph --oneline --all --decorate --color=never
```

## What it reads

Every line is judged by itself.

- **Git graphs.** Coloured lanes of a fixed width, a small dim hash, badges for HEAD, branches, remotes and tags. Prefixes such as `feat:` and `fix(scope):`, a breaking `!` and `#123` stand out. Merge commits are quieter. `Author:` and `Date:` lines are dim.
- **Markdown.** `#` headings, `**bold**`, `*italic*`, `_italic_`, `~~strike~~`, `` `code` ``, `[links](url)`, lists, `- [ ]` and `- [x]`, `>` quotes and `---`. The marks disappear when a pair is complete. `snake_case`, `2 * 3 * 4`, `src/*.ts` and unmatched marks stay as typed.
- **Drawings.** Boxes and arrows made of `+ - |`, RFC tables and file trees, in ASCII or with Unicode box characters. Labels are set in Geist. The room a label saves goes behind its last letter, so everything after it stays on the grid. Numbers, rulers and labels that would get too wide keep letters of one width.

## Can I use it in my editor or terminal?

- **Terminal:** not Wire Geist. Terminals place letters on a grid, and its letters have different widths. Wire Mono fits a grid, but git colours its output, and a program that shapes each colour separately cuts the line into pieces. Simulated in HarfBuzz, that cut left straight lanes joined, but commits stayed `*`, slopes stayed slashes and lane colours were gone. Try it with `--color=never`. No terminal has been tested.
- **Editor:** untested. It needs an editor that applies font features to whole lines and draws COLR colour fonts. Syntax colours can cut a line in the same way.
- **Web page:** yes, checked in Chrome 159, Firefox 162 and Playwright's WebKit 27.2. Coloured spans inside a line are fine in Chrome and Firefox. WebKit cuts the line at every span.

## Limits

- The font cannot see a code fence from another line. Use Wire Mono for fenced code.
- Lines indented by four spaces are code. That includes list items nested that deep.
- Labels in boxes start where they were typed. A label that was centred with spaces ends up slightly to the left, as the font cannot tell a centred label from a list.
- Markdown tables keep letters of one width and stay as typed.
- A name in brackets right after a hash is taken for a branch, as git prints it. Without `--decorate`, a message that starts with `(wip)` gets a badge too.
- `origin`, `upstream`, `fork` and `remotes` are known as remotes. Any other name before a slash is a branch.
- Lanes are coloured by column, not by branch. The lane goes on below the very first commit.
- A character the font does not have (emoji, Greek, Chinese) cuts a line in two, and each part is judged alone.
- The boxes behind code and badges are solid and made for light and dark pages. They cover the selection colour.
- Bold and italic are part of the font, so CSS `font-weight` does nothing useful. Bold italic is slanted bold. There is no kerning.

## Build

Needs Python 3.11 or newer.

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
./build.sh                      # fonts/ and public/
python tests/ascii_test.py      # Wire Mono against a separate Python program
python tests/geist_test.py      # Wire Geist against another one
python tests/geist_test.py --repo path/to/repo    # with your own git log
```

The names of the fonts are in [`src/names.py`](src/names.py).

## How it works

A shaper goes over a line of text once for every lookup in the font, and each lookup sees what the last one changed. That is enough for a state machine: an invisible glyph next to each letter holds the state.

1. [`src/ascii.py`](src/ascii.py) turns regular expressions into state machines that say whether a line is a drawing, and draws its lines.
2. [`src/labels.py`](src/labels.py) turns regular expressions with names in them into two passes that say what every character is: a hash, a branch, a `#` of a heading, text.
3. [`src/geist.py`](src/geist.py) adds up how much narrower each label in a box is than on the grid, finds the pairs of Markdown marks, picks a face for each letter and hides what is not needed.

[`src/fontvm.py`](src/fontvm.py) and [`src/compiler.py`](src/compiler.py) are the small machine and compiler below that.

## Deploy the page

The page is static. [`public/`](public) goes to Cloudflare Workers as static assets with the [Cloudflare CLI](https://developers.cloudflare.com/cf/):

```sh
npm install
npx cf deploy ./public --dry-run
npx cf deploy ./public
```

## Licences

The fonts are based on [Geist and Geist Mono](https://github.com/vercel/geist-font) and are under the [SIL Open Font License 1.1](OFL.txt). This project is not made or endorsed by Vercel. The code is under the [MIT License](LICENSE).
