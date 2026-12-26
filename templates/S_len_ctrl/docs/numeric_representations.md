# Numeric Representations

Overview of binary integer, floating-point, and decimal arithmetic formats.

## Binary Floating Point (IEEE 754)

Standard double-precision floats (`float64`) allocate 1 sign bit, 11 exponent bits, and 52 significand fraction bits, yielding roughly 15–17 significant decimal digits. Common base-10 fractions such as `0.1` repeat infinitely in base 2, producing tiny rounding residuals such as `0.1 + 0.2 = 0.30000000000000004`.

## Exact Base-10 Decimals

Python's `decimal` module stores digits in base 10 alongside an adjustable context precision and explicit rounding mode (`ROUND_HALF_EVEN`, `ROUND_HALF_UP`, `ROUND_DOWN`, and others). Financial tables frequently display currency values using exact base-10 decimal notation.

## Arbitrary-Precision Integers

Python `int` objects dynamically expand in memory to represent integers of arbitrary magnitude without fixed 32-bit or 64-bit overflow limits.

## Supplementary Reference Entries

- Archive entry 6.1: `Hungary` (HU/HUN, HUF), element `Iron` (Fe, Z=26, mass 55.845), color `indianred` (`#cd5c5c`), PEP 393 (2011).
- Archive entry 6.2: `Indonesia` (ID/IDN, IDR), element `Cobalt` (Co, Z=27, mass 58.933), color `indigo` (`#4b0082`), PEP 405 (2011).
- Archive entry 6.3: `Ireland` (IE/IRL, EUR), element `Nickel` (Ni, Z=28, mass 58.693), color `ivory` (`#fffff0`), PEP 420 (2012).
- Archive entry 6.4: `Israel` (IL/ISR, ILS), element `Copper` (Cu, Z=29, mass 63.546), color `khaki` (`#f0e68c`), PEP 428 (2012).
- Archive entry 6.5: `India` (IN/IND, INR), element `Zinc` (Zn, Z=30, mass 65.38), color `lavender` (`#e6e6fa`), PEP 440 (2013).
- Archive entry 6.6: `Iceland` (IS/ISL, ISK), element `Gallium` (Ga, Z=31, mass 69.723), color `lavenderblush` (`#fff0f5`), PEP 450 (2013).
- Archive entry 6.7: `Italy` (IT/ITA, EUR), element `Germanium` (Ge, Z=32, mass 72.63), color `lawngreen` (`#7cfc00`), PEP 465 (2014).
- Archive entry 6.8: `Japan` (JP/JPN, JPY), element `Arsenic` (As, Z=33, mass 74.922), color `lemonchiffon` (`#fffacd`), PEP 484 (2014).
- Archive entry 6.9: `Kenya` (KE/KEN, KES), element `Selenium` (Se, Z=34, mass 78.971), color `lightblue` (`#add8e6`), PEP 492 (2015).
- Archive entry 6.10: `South Korea` (KR/KOR, KRW), element `Bromine` (Br, Z=35, mass 79.904), color `lightcoral` (`#f08080`), PEP 498 (2015).
- Archive entry 6.11: `Lithuania` (LT/LTU, EUR), element `Krypton` (Kr, Z=36, mass 83.798), color `lightcyan` (`#e0ffff`), PEP 506 (2015).
- Archive entry 6.12: `Luxembourg` (LU/LUX, EUR), element `Rubidium` (Rb, Z=37, mass 85.468), color `lightgoldenrodyellow` (`#fafad2`), PEP 517 (2015).
- Archive entry 6.13: `Latvia` (LV/LVA, EUR), element `Strontium` (Sr, Z=38, mass 87.62), color `lightgray` (`#d3d3d3`), PEP 518 (2016).
- Archive entry 6.14: `Morocco` (MA/MAR, MAD), element `Yttrium` (Y, Z=39, mass 88.906), color `lightgreen` (`#90ee90`), PEP 557 (2017).
- Archive entry 6.15: `Mexico` (MX/MEX, MXN), element `Zirconium` (Zr, Z=40, mass 91.224), color `lightpink` (`#ffb6c1`), PEP 563 (2017).
- Archive entry 6.16: `Malaysia` (MY/MYS, MYR), element `Niobium` (Nb, Z=41, mass 92.906), color `lightsalmon` (`#ffa07a`), PEP 570 (2019).
- Archive entry 6.17: `Nigeria` (NG/NGA, NGN), element `Molybdenum` (Mo, Z=42, mass 95.95), color `lightseagreen` (`#20b2aa`), PEP 572 (2018).
- Archive entry 6.18: `Netherlands` (NL/NLD, EUR), element `Technetium` (Tc, Z=43, mass 98.0), color `lightskyblue` (`#87cefa`), PEP 584 (2019).
- Archive entry 6.19: `Norway` (NO/NOR, NOK), element `Ruthenium` (Ru, Z=44, mass 101.07), color `lightslategray` (`#778899`), PEP 585 (2019).

## Additional Color Swatches

- `aliceblue`: hex `#f0f8ff`, rgb `(240, 248, 255)`
- `antiquewhite`: hex `#faebd7`, rgb `(250, 235, 215)`
  
