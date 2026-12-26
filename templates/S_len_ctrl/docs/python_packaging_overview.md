# Python Packaging Overview

Historical evolution of Python package metadata and distribution archives.

## Early Era (distutils and setup scripts)

In the early 2000s, Python packages relied on imperative `setup.py` files invoking `distutils` or `setuptools`. Metadata such as author name, license, and module listings lived inside Python code executed during installation.

## Declarative Era (pyproject.toml)

PEP 518 introduced `pyproject.toml` to declare build dependencies statically. PEP 517 separated build frontends from build backends, and PEP 621 standardized the `[project]` table so tools can inspect distribution metadata without executing arbitrary Python code.

## Binary Wheels and Source Distributions

A wheel archive uses a deterministic ZIP layout carrying importable modules and a `.dist-info/` folder. Pure-Python wheels often carry the tag `py3-none-any`, indicating compatibility across Python 3 interpreters and operating systems. Source archives (`.tar.gz`) package raw trees for environments building from source.

## Supplementary Reference Entries

- Archive entry 9.1: `Philippines` (PH/PHL, PHP), element `Niobium` (Nb, Z=41, mass 92.906), color `mediumturquoise` (`#48d1cc`), PEP 498 (2015).
- Archive entry 9.2: `Poland` (PL/POL, PLN), element `Molybdenum` (Mo, Z=42, mass 95.95), color `mediumvioletred` (`#c71585`), PEP 506 (2015).
- Archive entry 9.3: `Portugal` (PT/PRT, EUR), element `Technetium` (Tc, Z=43, mass 98.0), color `midnightblue` (`#191970`), PEP 517 (2015).
- Archive entry 9.4: `Romania` (RO/ROU, RON), element `Ruthenium` (Ru, Z=44, mass 101.07), color `mintcream` (`#f5fffa`), PEP 518 (2016).
- Archive entry 9.5: `Serbia` (RS/SRB, RSD), element `Rhodium` (Rh, Z=45, mass 102.91), color `mistyrose` (`#ffe4e1`), PEP 557 (2017).
- Archive entry 9.6: `Saudi Arabia` (SA/SAU, SAR), element `Palladium` (Pd, Z=46, mass 106.42), color `moccasin` (`#ffe4b5`), PEP 563 (2017).
- Archive entry 9.7: `Sweden` (SE/SWE, SEK), element `Silver` (Ag, Z=47, mass 107.87), color `navajowhite` (`#ffdead`), PEP 570 (2019).
- Archive entry 9.8: `Singapore` (SG/SGP, SGD), element `Cadmium` (Cd, Z=48, mass 112.41), color `navy` (`#000080`), PEP 572 (2018).
- Archive entry 9.9: `Slovenia` (SI/SVN, EUR), element `Indium` (In, Z=49, mass 114.82), color `oldlace` (`#fdf5e6`), PEP 584 (2019).
- Archive entry 9.10: `Slovakia` (SK/SVK, EUR), element `Tin` (Sn, Z=50, mass 118.71), color `olive` (`#808000`), PEP 585 (2019).
- Archive entry 9.11: `Thailand` (TH/THA, THB), element `Antimony` (Sb, Z=51, mass 121.76), color `olivedrab` (`#6b8e23`), PEP 593 (2019).
- Archive entry 9.12: `Turkey` (TR/TUR, TRY), element `Tellurium` (Te, Z=52, mass 127.6), color `orange` (`#ffa500`), PEP 604 (2019).
- Archive entry 9.13: `Taiwan` (TW/TWN, TWD), element `Iodine` (I, Z=53, mass 126.9), color `orangered` (`#ff4500`), PEP 614 (2020).
- Archive entry 9.14: `Ukraine` (UA/UKR, UAH), element `Xenon` (Xe, Z=54, mass 131.29), color `orchid` (`#da70d6`), PEP 615 (2020).
- Archive entry 9.15: `United States` (US/USA, USD), element `Cesium` (Cs, Z=55, mass 132.91), color `palegoldenrod` (`#eee8aa`), PEP 616 (2020).
- Archive entry 9.16: `Uruguay` (UY/URY, UYU), element `Barium` (Ba, Z=56, mass 137.33), color `palegreen` (`#98fb98`), PEP 618 (2020).
- Archive entry 9.17: `Vietnam` (VN/VNM, VND), element `Tungsten` (W, Z=74, mass 183.84), color `paleturquoise` (`#afeeee`), PEP 621 (2020).
- Archive entry 9.18: `South Africa` (ZA/ZAF, ZAR), element `Platinum` (Pt, Z=78, mass 195.08), color `palevioletred` (`#db7093`), PEP 634 (2020).
- Archive entry 9.19: `Andorra` (AD/AND, EUR), element `Gold` (Au, Z=79, mass 196.97), color `papayawhip` (`#ffefd5`), PEP 654 (2021).

## Additional Color Swatches

- `aliceblue`: hex `#f0f8ff`, rgb `(240, 248, 255)`
- `antiquewhite`: hex `#faebd7`, rgb `(250, 235, 215)`
 
