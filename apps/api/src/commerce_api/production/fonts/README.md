# Fonts used for proofs, print files and PDFs

All are licensed under the SIL Open Font License 1.1 (`OFL-1.1.txt`). They come from
[google/fonts](https://github.com/google/fonts) at commit `97b86ff6f36da243cc5de16185f9e82eebec2970`.
These are the same faces the storefront self-hosts for the live preview
(`apps/web/src/lib/lettering-fonts.ts`), so a proof matches what the customer saw.

| File                           | Source                                | Copyright                                     |
| ------------------------------ | ------------------------------------- | --------------------------------------------- |
| `CormorantGaramond-Medium.ttf` | `CormorantGaramond[wght].ttf`, wght 500, subset (see below) | 2015 The Cormorant Project Authors            |
| `BodoniModa-Medium.ttf`        | `BodoniModa[opsz,wght].ttf`, wght 500 | 2020 The Bodoni Moda Project Authors          |
| `Cinzel-Medium.ttf`            | `Cinzel[wght].ttf`, wght 500          | 2020 The Cinzel Project Authors               |
| `PlayfairDisplay-Variable.ttf` | unmodified; weight chosen at render   | 2017 The Playfair Display Project Authors (Reserved Font Name "Playfair Display") |
| `PinyonScript-Regular.ttf`     | unmodified                            | 2022 The PinyonScript Project Authors         |
| `GreatVibes-Regular.ttf`       | unmodified                            | 2010 The Great Vibes Pro Project Authors      |
| `Inter-Regular.ttf`            | `Inter[opsz,wght].ttf`, wght 400      | 2016 The Inter Project Authors                |
| `Inter-SemiBold.ttf`           | `Inter[opsz,wght].ttf`, wght 600      | 2016 The Inter Project Authors                |

The static files were cut from the variable sources with `fontTools.varLib.instancer`. None of
those fonts has a Reserved Font Name. Playfair Display has one, so it is shipped unchanged.

`CormorantGaramond-Medium.ttf` was then subset with `pyftsubset` to Basic Latin, Latin-1,
general punctuation and ₹ (`U+0020-007E,U+00A0-00FF,U+2010-2027,U+2030-203A,U+20B9`), keeping
every layout feature and name record. Lettering accepts only Basic Latin, and the full font
exceeded the repository's 500 KB file limit. Its name has no Reserved Font Name, so the OFL
allows a modified copy under the same name.
