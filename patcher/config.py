"""JSON configuration loader and option schema for the SaGa 2 (NDS) patcher."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_FILENAME = 'patch_config.json'


@dataclass(frozen=True)
class PatchOptions:
    """Toggleable features for the SaGa 2 (EN v2.12) patcher."""

    tutorial_text_fix: bool = True
    translation_bug_fixes: bool = True
    battle_r_60fps: bool = True
    field_b_speed: bool = True
    field_b_speed_percent: int = 60
    fast_loading_60fps: bool = True
    fast_menus_and_fades: bool = True
    enemy_draw_distance_multiplier: float = 2.0
    minimap_enemy_dot_radius: float = 3.0
    minimap_energy_icon_size: int = 9
    energy_extract_reduction_percent: int = 40
    final_boss_teleport: bool = True

    def __post_init__(self) -> None:
        for name in (
            'tutorial_text_fix',
            'translation_bug_fixes',
            'battle_r_60fps',
            'field_b_speed',
            'fast_loading_60fps',
            'fast_menus_and_fades',
            'final_boss_teleport',
        ):
            val = getattr(self, name)
            if not isinstance(val, bool):
                raise ValueError(f'Option {name!r} must be a boolean (true/false), got {val!r}')
        pct = self.field_b_speed_percent
        if isinstance(pct, bool) or not isinstance(pct, int) or not (1 <= pct <= 200):
            raise ValueError(
                f"Option 'field_b_speed_percent' must be an integer between 1 and 200, got {pct!r}"
            )
        mult = self.enemy_draw_distance_multiplier
        if isinstance(mult, bool) or not isinstance(mult, (int, float)) or not (1.0 <= float(mult) <= 8.0):
            raise ValueError(
                f"Option 'enemy_draw_distance_multiplier' must be a number between 1.0 and 8.0 "
                f'(1.0 = vanilla/off), got {mult!r}'
            )
        object.__setattr__(self, 'enemy_draw_distance_multiplier', float(mult))
        rad = self.minimap_enemy_dot_radius
        if (
            isinstance(rad, bool)
            or not isinstance(rad, (int, float))
            or not (float(rad) * 2.0).is_integer()
            or not (1 <= int(float(rad) * 2.0) <= 8)
        ):
            raise ValueError(
                f"Option 'minimap_enemy_dot_radius' must be a number between 0.5 and 4.0 "
                f'in 0.5 px steps (4 = vanilla/off), got {rad!r}'
            )
        object.__setattr__(self, 'minimap_enemy_dot_radius', float(rad))
        esize = self.minimap_energy_icon_size
        if isinstance(esize, bool) or not isinstance(esize, int) or esize not in (7, 9, 11, 13):
            raise ValueError(
                f"Option 'minimap_energy_icon_size' must be 7, 9, 11, or 13 "
                f'(13 = vanilla/off), got {esize!r}'
            )
        ep_red = self.energy_extract_reduction_percent
        if isinstance(ep_red, bool) or not isinstance(ep_red, int) or not (0 <= ep_red <= 90):
            raise ValueError(
                f"Option 'energy_extract_reduction_percent' must be an integer between 0 and 90 "
                f'(0 = vanilla/off), got {ep_red!r}'
            )

    @property
    def energy_extract_enabled(self) -> bool:
        return self.energy_extract_reduction_percent > 0

    @property
    def minimap_enemy_dot_diameter(self) -> int:
        return int(round(self.minimap_enemy_dot_radius * 2.0))

    @property
    def minimap_enemy_dot_enabled(self) -> bool:
        return self.minimap_enemy_dot_diameter < 8

    @property
    def minimap_energy_icon_enabled(self) -> bool:
        return self.minimap_energy_icon_size < 13

    @property
    def minimap_mark_patched(self) -> bool:
        return self.minimap_enemy_dot_enabled or self.minimap_energy_icon_enabled

    @property
    def enemy_draw_distance_enabled(self) -> bool:
        return self.enemy_draw_distance_multiplier > 1.0

    @property
    def needs_clock_hook(self) -> bool:
        return self.battle_r_60fps or self.fast_loading_60fps

    @property
    def needs_itcm(self) -> bool:
        return (
            self.needs_clock_hook
            or self.enemy_draw_distance_enabled
            or self.field_b_speed
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PatchPaths:
    """Optional default file paths stored in patch_config.json."""

    input_rom: Path | None = None
    output_rom: Path | None = None
    xdelta: Path | None = None


@dataclass(frozen=True)
class PatchConfig:
    """Complete build configuration loaded from patch_config.json."""

    options: PatchOptions = field(default_factory=PatchOptions)
    paths: PatchPaths = field(default_factory=PatchPaths)
    source_path: Path | None = None


def _resolve_optional_path(raw: Any, base_dir: Path, field_name: str) -> Path | None:
    if raw is None or raw == '':
        return None
    if not isinstance(raw, str):
        raise ValueError(f'paths.{field_name} must be a string or null, got {raw!r}')
    p = Path(raw)
    return p if p.is_absolute() else (base_dir / p).resolve()


def load_config(config_path: Path) -> PatchConfig:
    """Load and validate a JSON patch configuration file."""
    resolved = config_path.resolve()
    data = json.loads(resolved.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError(f'Config file {resolved} must contain a JSON object at top level.')

    # Support either {"options": {...}, "paths": {...}} or a flat options dict
    raw_opts = data.get('options', data)
    if not isinstance(raw_opts, dict):
        raise ValueError(f"Config 'options' in {resolved} must be a JSON object.")

    valid_opt_keys = set(PatchOptions.__dataclass_fields__.keys())
    unknown_opts = {
        k
        for k in raw_opts
        if k not in valid_opt_keys
        and not k.startswith('_')
        and ('options' in data or k != 'paths')
    }
    if unknown_opts:
        raise ValueError(f'Unknown option key(s) in {resolved}: {sorted(unknown_opts)}')
    filtered_opts = {k: v for k, v in raw_opts.items() if k in valid_opt_keys}
    options = PatchOptions(**filtered_opts)

    raw_paths = data.get('paths', {})
    if not isinstance(raw_paths, dict):
        raise ValueError(f"Config 'paths' in {resolved} must be a JSON object.")
    base_dir = resolved.parent
    paths = PatchPaths(
        input_rom=_resolve_optional_path(raw_paths.get('input_rom'), base_dir, 'input_rom'),
        output_rom=_resolve_optional_path(raw_paths.get('output_rom'), base_dir, 'output_rom'),
        xdelta=_resolve_optional_path(raw_paths.get('xdelta'), base_dir, 'xdelta'),
    )
    return PatchConfig(options=options, paths=paths, source_path=resolved)
