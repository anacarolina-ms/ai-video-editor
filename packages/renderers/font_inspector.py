"""Leitor leve de metadados binários SFNT (tabela OS/2) para fontes TTF/OTF.

Permite descobrir o peso real (usWeightClass: 100..900) e estilo (normal/italic)
de cada arquivo de fonte sem dependências externas.
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

# Mapeamento canônico de prefixos de arquivo -> nome de família CSS
_KNOWN_FAMILY_PREFIXES: list[tuple[str, str]] = [
    ("montserrat", "Montserrat"),
    ("inter", "Inter"),
    ("jetbrainsmono", "JetBrains Mono"),
    ("vt323", "VT323"),
    ("pressstart2p", "Press Start 2P"),
    ("caveat", "Caveat"),
    ("patrickhand", "Patrick Hand"),
    ("playfairdisplay", "Playfair Display"),
]


def read_font_os2_metrics(path: Path) -> tuple[int, str]:
    """Lê `(weight, style)` diretamente da tabela binária `OS/2` de um TTF/OTF.

    Retorna `(400, "normal")` caso o arquivo não possua tabela `OS/2` válida.
    """
    try:
        data = path.read_bytes()
        if len(data) < 12:
            return 400, "normal"

        _sfnt_ver, num_tables = struct.unpack_from(">IH", data, 0)
        offset = 12
        os2_offset: int | None = None
        os2_length = 0

        for _ in range(num_tables):
            if offset + 16 > len(data):
                break
            tag, _checksum, tbl_offset, tbl_length = struct.unpack_from(">4sIII", data, offset)
            offset += 16
            if tag == b"OS/2":
                os2_offset = tbl_offset
                os2_length = tbl_length
                break

        if os2_offset is None or os2_offset + 6 > len(data) or os2_length < 6:
            return 400, "normal"

        # OS/2: version(H), xAvgCharWidth(h), usWeightClass(H) -> offset + 4
        raw_weight = struct.unpack_from(">H", data, os2_offset + 4)[0]
        weight = max(100, min(900, int(raw_weight))) if raw_weight else 400

        style = "normal"
        # fsSelection fica em offset + 62 (bit 0 = ITALIC)
        if os2_length >= 64 and os2_offset + 64 <= len(data):
            fs_selection = struct.unpack_from(">H", data, os2_offset + 62)[0]
            if fs_selection & 0x0001:
                style = "italic"

        return weight, style
    except Exception:
        return 400, "normal"


def infer_font_family(path: Path) -> str:
    """Infere o nome de família CSS a partir do nome do arquivo da fonte."""
    stem_clean = path.stem.lower().replace("_", "-")
    for prefix, family in _KNOWN_FAMILY_PREFIXES:
        if stem_clean.startswith(prefix):
            return family
    # Fallback genérico para novas fontes adicionadas no Drive (ex: "Roboto-Bold.ttf" -> "Roboto")
    base = path.stem.split("-")[0].split("_")[0].strip()
    return base or path.stem


def discover_brand_fonts(
    assets_dir: Path,
    register_url: Callable[[Path], str],
) -> tuple[list[dict[str, Any]], dict[str, list[int]]]:
    """Descobre fontes locais, lê seus pesos reais via OS/2 e retorna `(fonts, fontWeights)`."""
    fonts: list[dict[str, Any]] = []
    weights_by_family: dict[str, set[int]] = {}

    if not assets_dir.exists():
        return fonts, {}

    font_files = sorted(
        p for p in assets_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".ttf", ".otf"}
    )

    seen: set[tuple[str, int, str]] = set()
    for font_file in font_files:
        family = infer_font_family(font_file)
        weight, style = read_font_os2_metrics(font_file)
        key = (family, weight, style)
        if key in seen:
            continue
        seen.add(key)

        weights_by_family.setdefault(family, set()).add(weight)
        fonts.append(
            {
                "family": family,
                "weight": str(weight),
                "style": style,
                "url": register_url(font_file),
            }
        )

    font_weights_map = {
        fam: sorted(weights)
        for fam, weights in sorted(weights_by_family.items())
    }
    return fonts, font_weights_map
