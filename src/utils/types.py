from dataclasses import dataclass, field
from typing import Optional, Any, Dict
from time import time


@dataclass
class Rect:
    pos: tuple[float, float]
    size: tuple[float, float]


@dataclass
class LoopState:
    """State container for loop procedures with strongly typed fields."""

    loop: int = 0
    time_since_success: float = field(default_factory=time)

    # Mode-specific fields
    mode: Optional[str] = None
    current_floor: Optional[int] = None

    # Configuration flags
    do_bosspots: bool = True
    do_ladder_afk: bool = False

    # Swap tracking - using dict to allow dynamic floor/deck combinations
    swap_states: Dict[str, bool] = field(default_factory=dict)

    # Extension point for additional state
    extra: Dict[str, Any] = field(default_factory=dict)

    def get_swap_key(self, floor: int, deck: int) -> str:
        """Generate a consistent key for tracking floor/deck swaps."""
        return f"has_swapped_{floor}_{deck}"

    def has_swapped_floor_deck(self, floor: int, deck: int) -> bool:
        """Check if a specific floor/deck combination has been swapped."""
        return self.swap_states.get(self.get_swap_key(floor, deck), False)

    def mark_swapped(self, floor: int, deck: int) -> None:
        """Mark a specific floor/deck combination as swapped."""
        self.swap_states[self.get_swap_key(floor, deck)] = True
