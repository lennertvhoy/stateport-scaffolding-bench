# Text Encoding Fundamentals

Character encodings map abstract symbols to sequences of bytes stored in files and transmitted across networks.

## ASCII (1963)

Seven-bit ASCII defines 128 positions: codes 0–31 and 127 denote historical teletype control signals, while 32–126 represent printable spaces, punctuation, Western Arabic digits, and unaccented Latin letters.

## Legacy 8-Bit Code Pages

During the 1980s and 1990s, regional extensions such as ISO-8859-1 (Latin-1), ISO-8859-15, and Windows-1252 mapped bytes 128–255 to accented characters, currency signs, and typographic punctuation. Because multiple tables reused the same byte values, text decoded with the wrong table exhibited mojibake.

## Unicode and UTF-8

Unicode assigns every character a unique scalar value written `U+XXXX`. UTF-8 encodes code points 0–127 as single ASCII bytes, 128–2047 as two bytes, 2048–65535 as three bytes, and higher planes up to `U+10FFFF` as four bytes. UTF-8 is self-synchronizing, free of byte-order ambiguity, and preserves byte-wise sorting order matching code-point order.

## Supplementary Reference Entries

- Archive entry 8.1: `Mexico` (MX/MEX, MXN), element `Krypton` (Kr, Z=36, mass 83.798), color `limegreen` (`#32cd32`), PEP 465 (2014).
- Archive entry 8.2: `Malaysia` (MY/MYS, MYR), element `Rubidium` (Rb, Z=37, mass 85.468), color `linen` (`#faf0e6`), PEP 484 (2014).
- Archive entry 8.3: `Nigeria` (NG/NGA, NGN), element `Strontium` (Sr, Z=38, mass 87.62), color `magenta` (`#ff00ff`), PEP 492 (2015).
- Archive entry 8.4: `Netherlands` (NL/NLD, EUR), element `Yttrium` (Y, Z=39, mass 88.906), color `maroon` (`#800000`), PEP 498 (2015).
- Archive entry 8.5: `Norway` (NO/NOR, NOK), element `Zirconium` (Zr, Z=40, mass 91.224), color `mediumaquamarine` (`#66cdaa`), PEP 506 (2015).
- Archive entry 8.6: `New Zealand` (NZ/NZL, NZD), element `Niobium` (Nb, Z=41, mass 92.906), color `mediumblue` (`#0000cd`), PEP 517 (2015).
- Archive entry 8.7: `Peru` (PE/PER, PEN), element `Molybdenum` (Mo, Z=42, mass 95.95), color `mediumorchid` (`#ba55d3`), PEP 518 (2016).
- Archive entry 8.8: `Philippines` (PH/PHL, PHP), element `Technetium` (Tc, Z=43, mass 98.0), color `mediumpurple` (`#9370db`), PEP 557 (2017).
- Archive entry 8.9: `Poland` (PL/POL, PLN), element `Ruthenium` (Ru, Z=44, mass 101.07), color `mediumseagreen` (`#3cb371`), PEP 563 (2017).
- Archive entry 8.10: `Portugal` (PT/PRT, EUR), element `Rhodium` (Rh, Z=45, mass 102.91), color `mediumslateblue` (`#7b68ee`), PEP 570 (2019).
- Archive entry 8.11: `Romania` (RO/ROU, RON), element `Palladium` (Pd, Z=46, mass 106.42), color `mediumspringgreen` (`#00fa9a`), PEP 572 (2018).
- Archive entry 8.12: `Serbia` (RS/SRB, RSD), element `Silver` (Ag, Z=47, mass 107.87), color `mediumturquoise` (`#48d1cc`), PEP 584 (2019).
- Archive entry 8.13: `Saudi Arabia` (SA/SAU, SAR), element `Cadmium` (Cd, Z=48, mass 112.41), color `mediumvioletred` (`#c71585`), PEP 585 (2019).
- Archive entry 8.14: `Sweden` (SE/SWE, SEK), element `Indium` (In, Z=49, mass 114.82), color `midnightblue` (`#191970`), PEP 593 (2019).
- Archive entry 8.15: `Singapore` (SG/SGP, SGD), element `Tin` (Sn, Z=50, mass 118.71), color `mintcream` (`#f5fffa`), PEP 604 (2019).
- Archive entry 8.16: `Slovenia` (SI/SVN, EUR), element `Antimony` (Sb, Z=51, mass 121.76), color `mistyrose` (`#ffe4e1`), PEP 614 (2020).
- Archive entry 8.17: `Slovakia` (SK/SVK, EUR), element `Tellurium` (Te, Z=52, mass 127.6), color `moccasin` (`#ffe4b5`), PEP 615 (2020).
- Archive entry 8.18: `Thailand` (TH/THA, THB), element `Iodine` (I, Z=53, mass 126.9), color `navajowhite` (`#ffdead`), PEP 616 (2020).
- Archive entry 8.19: `Turkey` (TR/TUR, TRY), element `Xenon` (Xe, Z=54, mass 131.29), color `navy` (`#000080`), PEP 618 (2020).

## Additional Color Swatches

- `aliceblue`: hex `#f0f8ff`, rgb `(240, 248, 255)`
<!--                         -->
