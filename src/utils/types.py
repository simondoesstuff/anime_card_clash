from dataclasses import dataclass, field
from typing import Optional, Any, Dict, Callable
from time import time


@dataclass
class Rect:
    pos: tuple[float, float]
    size: tuple[float, float]


@dataclass
class Procedure:
    """A procedure that runs at specified intervals during the loop."""

    func: Callable[[Any], None]  # Function that takes LoopState as parameter
    interval: int = 1  # Run every N loops (1 = every loop, 45 = every 45 loops)

    def should_run(self, loop_count: int) -> bool:
        """Check if this procedure should run on the given loop count."""
        return loop_count % self.interval == 0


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

    # Tower reset tracking
    last_tower_reset_time: Optional[float] = None
    has_reset_this_run: bool = False  # Track if we've already processed this reset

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

    def get_time_since_last_reset(self) -> Optional[str]:
        """Get formatted time since last tower reset (e.g., '10m 7s')."""
        if self.last_tower_reset_time is None:
            return None

        elapsed = time() - self.last_tower_reset_time
        minutes = int(elapsed // 60)
        seconds = int(elapsed % 60)
        return f"{minutes}m {seconds}s"
