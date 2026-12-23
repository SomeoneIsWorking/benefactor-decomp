# Benefactor decomp

Reverse engineering of **Benefactor** (Amiga, Digital Illusions and Psygnosis, 1994). It holds a description of the
game's executable images, a symbol map, notes on how the game works, and the tool that unpacks and disassembles your
own copy. No function is rewritten in C yet.

The native port [benefactor](https://github.com/SomeoneIsWorking/benefactor) uses this repository as a submodule.

## Bring your own disks

No game file, and nothing made from one, is ever committed here. You need `Disk.1`, `Disk.2` and `Disk.3` of the
WHDLoad install, version 1.2 (`config/images.toml` has their SHA-256):

```
uv run --frozen python tools/split.py <folder with the disks>
```

It unpacks each image the way the game's own loader does, refuses one whose SHA-256 differs, and writes
`images/<image>.bin` and `asm/<image>.s`. Both folders are ignored by git.

The usual splitter, splat, does not know the 68000, so this repository has its own, `split.py`. It lists the code that can be reached from
an image's start and from the functions in the symbol map. The game calls many routines through tables, so code that is
not found yet is not listed, and it is not counted below.

## The images

Several images use the same addresses, so an address means nothing without its image.

| image | at | what |
|---|---|---|
| `boot` | `$76000` | the loader on the first tracks |
| `main` | `$3000` | the intro: crawl, logos, car, poster |
| `loader` | `$150` | the overlay loader, copied out of `main` |
| `title`, `highscores` | `$3330`, `$50000` | the title, its menu, the high scores |
| `gameplay`, `gameplay_low` | `$577000`, `$3330` | the game, and its data in low memory |
| `gameplay_relocation` | `$6E000` | the addresses the loader adjusts in `gameplay` |
| `credits` | `$3330` | the ending and credits |

## Progress

<!-- progress -->
| image | functions | in C | named | noted |
|---|---:|---:|---:|---:|
| boot | 18 | 0 | 11.1 % | 11.1 % |
| credits | 14 | 0 | 21.4 % | 28.6 % |
| gameplay | 120 | 0 | 66.7 % | 61.7 % |
| loader | 19 | 0 | 5.3 % | 5.3 % |
| main | 27 | 0 | 63.0 % | 18.5 % |
| title | 34 | 0 | 26.5 % | 26.5 % |
| **all** | 232 | 0 | 48.3 % | 40.9 % |
<!-- /progress -->

`tools/progress.py --write` counts it again after a split.

## Layout

| path | what |
|---|---|
| `config/images.toml` | the disks and images: place, size, SHA-256 |
| `config/symbols/<image>.txt` | the symbol map, `name = 0xADDRESS; // type:func note`; `ram.txt` is memory outside every image |
| `docs/notes/` | how the game works: `gameplay`, `drawing`, `audio`, `copper-lists`, and how to analyse the binary |
| `docs/re-frontier.md` | what is proven, in the order things depend on each other |
| `docs/prior-art.md` | other people's work on this game and its licences |
| `tools/images.py` | unpacking and relocation |

## Licence

MIT (`LICENSE`), for this repository's own files only. Benefactor belongs to its owners; nothing of it is distributed
here.

Built with AI assistance (Claude and other LLMs).
