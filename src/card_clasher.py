import datetime
import webbrowser
from time import sleep, time
from typing import final, Callable
from PIL import Image
import numpy as np

from body import (
    roblox,
    click,
    key,
    keys,
    keydown,
    keyup,
    mouse_move,
    pixel_matches,
    scroll,
    until_pixel,
    until_text,
)

from config import (
    BATTLE_STATUS,
    BATTLE_STATUS_COLOR,
    CENTER,
    DECK,
    DECK_SLOTS,
    DISCONNECT,
    DISMISS,
    JOIN_LINK,
    LEAVE_BATTLE,
    SETTINGS,
    START_POTS,
    TELEPORT,
    ScreenRect,
)
from ocr import fetch_screen, read_text
from utils.logging import tprint
from utils.types import Rect, LoopState, Procedure

# TODO: general check for failure and do a top level restart & rejoin


def boss_ready():
    hour = datetime.datetime.now().hour
    start = (hour // 3) * 3
    end = start + 2
    return hour >= start and hour < end


@final
class CardClasher:
    def __init__(self):
        # TODO: possible to remove this state?
        self._is_sprinting = False

    # === LOOP PROCEDURE FUNCTIONS ===

    def _handle_disconnection(self, state: LoopState) -> None:
        """Handle disconnection and reconnection."""
        if not self.is_connected():
            tprint("[bold red]Disconnected, reconnecting...[/bold red]")
            click(DISCONNECT.button)
            sleep(12)
            self.clean()
            # Reset relevant state on disconnect
            state.mode = None
            state.swap_states.clear()  # Clear all swap states on disconnect

    def _periodic_dismiss(self, state: LoopState) -> None:
        """Dismiss popups."""
        self.dismiss()

    def _handle_ladder_afk(self, state: LoopState) -> None:
        """Handle ladder AFK movement."""
        if state.do_ladder_afk:
            keyup("w")
            key("s", 0.5)
            keydown("w")

    def _handle_ui_nav_stuck(self, state: LoopState) -> None:
        """Handle stuck UI navigation mode."""
        if pixel_matches(
            (0.7859375, 0.053703703703703705), "0xFFFFFF"
        ) or pixel_matches((0.9713541666666666, 0.040740740740740744), "0xFFFFFF"):
            tprint(
                "[bold red]UI Nav mode detected stuck on, toggling off...[/bold red]"
            )
            key("\\")

    def _ensure_battle_menu_is_open(self, state: LoopState) -> None:
        """Ensure the battle menu is open."""
        if not pixel_matches(BATTLE_STATUS.while_open, BATTLE_STATUS_COLOR):
            state.extra["_internal_battle_menu_not_open"] = (
                state.extra.get("_internal_battle_menu_not_open", 0) + 1
            )
        else:
            state.extra["_internal_battle_menu_not_open"] = 0

        if state.extra["_internal_battle_menu_not_open"] > 3:
            tprint("[bold red]Battle menu is not open, opening it...[/bold red]")
            self.open_battle_menu()
            state.extra["_internal_battle_menu_not_open"] = 0
            state.time_since_success = time()

    def _handle_battle_timeout(self, state: LoopState) -> None:
        """Handle 5-minute battle timeout."""
        if time() - state.time_since_success >= 300:
            tprint(
                "[bold red]Out of battle for 5m. "
                + "Something has gone seriously wrong. "
                + "Rejoining...[/bold red]"
            )
            self.rejoin()
            sleep(20)
            self.clean()
            state.time_since_success = time()
            # Reset relevant state on timeout
            state.mode = None
            state.swap_states.clear()  # Clear all swap states on timeout

    def _handle_boss_pots_mode(self, state: LoopState) -> None:
        """Handle boss/pots mode switching."""
        if not state.do_bosspots:
            return

        next_mode = "boss" if boss_ready() else "pots"

        if state.mode != next_mode:
            # stop previous
            if state.mode is not None:
                tprint(f"[green bold]Stopping {state.mode}[/green bold]")

            if state.mode == "boss":
                self.stop_boss()
            elif state.mode == "pots":
                self.stop_pots()

            # start next
            tprint(f"[bold green]Starting {next_mode}[/bold green]")

            if next_mode == "boss":
                self.start_boss()
            else:
                self.start_pots()

        state.mode = next_mode

    def _handle_battle_status(self, state: LoopState) -> None:
        """Handle battle status monitoring."""
        if not state.do_bosspots:
            return

        if pixel_matches(BATTLE_STATUS.while_closed, BATTLE_STATUS_COLOR):
            state.time_since_success = time()
        elif pixel_matches(BATTLE_STATUS.while_open, BATTLE_STATUS_COLOR):
            tprint(
                "[bold red]Battle status is detected stuck "
                + "open, will try to close[/bold red]"
            )
            self.try_close_battle(instant=True)
            key("\\")

    def _handle_tower_reset(self, state: LoopState) -> None:
        """Reset swap states when tower floors reset (floors 0-5)."""
        if state.current_floor is not None and state.current_floor in range(0, 6):
            # Only handle reset once per run
            if not state.has_reset_this_run:
                if state.swap_states:  # Only reset if there are swap states to clear
                    # Show time since last reset if available
                    time_since_reset = state.get_time_since_last_reset()
                    if time_since_reset:
                        tprint(
                            f"[yellow]Tower reset detected (floor {state.current_floor}). Previous run took: {time_since_reset}[/yellow]"
                        )
                    else:
                        tprint(
                            f"[yellow]Tower reset detected (floor {state.current_floor}). Starting new run...[/yellow]"
                        )

                    # Clear swap states for new run
                    state.swap_states.clear()
                elif state.last_tower_reset_time is None:
                    # First time seeing early floors, record as start time
                    tprint(
                        f"[cyan]Tower run started at floor {state.current_floor}. Timer begins now...[/cyan]"
                    )

                # Record the reset time and mark as handled
                state.last_tower_reset_time = time()
                state.has_reset_this_run = True
        else:
            # We're out of the reset range, allow reset detection for next run
            if state.current_floor is not None and state.current_floor > 5:
                state.has_reset_this_run = False

    def _detect_current_floor(self, state: LoopState) -> None:
        """Detect and update the current tower floor in state."""
        try:
            reads = read_text(ScreenRect.TOWER_FLOOR_NUMBER)
            current_floor = None

            for text_data in reads:
                text_content = text_data[0].lower().strip()
                # Look for "floor" followed by a number
                if "floor" in text_content:
                    floor_index = text_content.find("floor")
                    # Extract everything after "floor" and try to find a number
                    after_floor = text_content[floor_index + 5 :].strip()
                    # Split by spaces and look for the first number
                    words = after_floor.split()
                    for word in words:
                        if word.isdigit():
                            current_floor = int(word)
                            break
                    if current_floor is not None:
                        break

            # Update state with current floor
            state.current_floor = current_floor

        except Exception as e:
            tprint(f"[yellow]Error detecting current floor: {e}[/yellow]")
            state.current_floor = None

    def _create_deck_swap_procedure(
        self, floor_range: range, swap_deck: int
    ) -> Callable:
        """Create a parameterized deck swap procedure for a floor range and deck."""
        start_floor = floor_range.start
        end_floor = floor_range.stop - 1  # range.stop is exclusive, so subtract 1

        def deck_swap_procedure(state: LoopState) -> None:
            if state.current_floor is None:
                return

            # Check if current floor is in the target range
            if state.current_floor in floor_range:
                # Check if we haven't swapped for this range yet
                if not state.has_swapped_floor_deck(start_floor, swap_deck):
                    tprint(
                        f"[bold green]Floor {state.current_floor} (range {start_floor}-{end_floor}) detected! Swapping to deck {swap_deck}[/bold green]"
                    )
                    for _ in range(5):
                        click(BATTLE_STATUS.while_open)
                        sleep(0.3)
                    self.set_deck(swap_deck)
                    # Mark as swapped using the start floor as the key
                    state.mark_swapped(start_floor, swap_deck)
                    tprint(
                        "[bold blue]Deck swap completed. Continuing to monitor...[/bold blue]"
                    )

        return deck_swap_procedure

    def _run_loop_procedures(
        self, procedures: list[Procedure], state: LoopState
    ) -> bool:
        """
        Run a list of loop procedures with shared state and intervals.
        Returns True if loop should continue, False if it should break.
        """
        # Handle disconnection first (highest priority) - always runs
        self._handle_disconnection(state)

        # Run procedures based on their intervals
        for procedure in procedures:
            try:
                if procedure.should_run(state.loop):
                    procedure.func(state)
            except Exception as e:
                tprint(
                    f"[red]Error in loop procedure {procedure.func.__name__}: {e}[/red]"
                )

        # Increment loop counter and sleep
        state.loop += 1
        sleep(1)
        return True

    # === ORIGINAL METHODS ===

    def dismiss(self):
        roblox()
        click(DISMISS)

    def respawn(self, key=1):
        """
        teleport to another location and back to lobby to reset position
        @param key: specifies the key of the alternate location (it always does lobby)
        """
        roblox()
        click(TELEPORT.button)

        if not until_text(TELEPORT.menu_text, "teleport"):
            tprint("[red bold]Couldn't open the teleport menu[/red bold]")
            return

        lobby = TELEPORT.lobby
        keyed_item = (lobby[0], lobby[1] + TELEPORT.offset * key)

        click(keyed_item)
        sleep(1.5)
        click(TELEPORT.button)

        if not until_text(TELEPORT.menu_text, "teleport"):
            tprint("[red bold]Couldn't open the teleport menu[/red bold]")
            return

        click(lobby)
        sleep(3)

    def close_menu(self):
        roblox()
        keys(["\\", "Right", "Enter", "\\"], interval=0.3)

    def open_battle_menu(self):
        """
        Open the battle menu by clicking the battle status button.
        """
        roblox()
        if not until_pixel(BATTLE_STATUS.while_closed, BATTLE_STATUS_COLOR):
            tprint(
                "[bold red]Battle status is not open, can't open battle menu[/bold red]"
            )
            return
        click(BATTLE_STATUS.while_closed)
        click(BATTLE_STATUS.while_closed)

    def stop_boss(self):
        roblox()

        # def toggle_auto_raid():
        #     mouse_move(SETTINGS.button)
        #     click()
        #     sleep(0.2)
        #     mouse_move(CENTER)
        #     scroll(7)
        #     sleep(0.5)
        #     mouse_move(SETTINGS.raid_restart)
        #     click(double=False)
        #     mouse_move(SETTINGS.close)
        #     click()

        # toggle_auto_raid()
        sleep(13)
        # toggle_auto_raid()
        # sleep(1)

    def set_tower_delay(self, delay: int):
        """
        Set the delay for the tower battle.
        """
        roblox()
        self.dismiss()
        click(SETTINGS.button)
        sleep(0.2)
        mouse_move(CENTER)
        scroll(7)
        sleep(0.5)
        click(SETTINGS.inf)
        click(SETTINGS.inf)
        keys(str(delay), interval=0.1)
        # manual close with mouse so keyboard nav involved in close_menu doesn't
        # get stuck in the input field
        click(SETTINGS.close)

    def stop_pots(self):
        roblox()
        self.set_tower_delay(10)
        # body.click leave battle when it appears
        # wait for battle status
        sleep(1.5)

        try:
            if not until_pixel(BATTLE_STATUS.while_closed, BATTLE_STATUS_COLOR):
                tprint('[bold red]Can\'t find the "open battle" button[/bold red]')
                return

            click(BATTLE_STATUS.while_closed)

            if not until_text(LEAVE_BATTLE, "continue later", timeout=30):
                tprint('[bold red]Can\'t find the "leave battle" button[/bold red]')
                return

            click(LEAVE_BATTLE.pos)
        finally:
            click(BATTLE_STATUS.while_open)  # no harm clicking it while not in battle
            sleep(1.5)
            self.set_tower_delay(1)
            sleep(2)

    def set_deck(self, deck: int):
        roblox()
        self.dismiss()
        click(DECK.button, and_wait=0.5)
        coord = (DECK.deck1[0] + DECK.offset * (deck - 1), DECK.deck1[1])
        click(coord, and_wait=0.5)
        self.close_menu()
        sleep(0.5)

    def start_boss(self):
        roblox()
        self.respawn()
        self.set_deck(DECK_SLOTS.boss)
        keys("as", 1.1, simultaneous=True)
        keys("a", 0.8, simultaneous=True)
        keys("s", 1.53, simultaneous=True)
        keys("as", 7.35, simultaneous=True)
        # to put the boss in better view
        keys("sd", 0.2, simultaneous=True)
        self.dismiss()
        sleep(0.5)
        keys("eeeeeee", interval=0.3)

    def start_pots(self):
        roblox()
        self.respawn(key=3)
        self.set_deck(DECK_SLOTS.potion)
        keys("sd", 1.1, simultaneous=True)
        key("d", 4.4)
        sleep(0.5)
        click(START_POTS)
        self.close_menu()
        key("a", 1)

    def is_connected(self):
        if not pixel_matches(DISCONNECT.left, DISCONNECT.background):
            return True
        if not pixel_matches(DISCONNECT.right, DISCONNECT.background):
            return True
        return False

    def clean(self):
        """
        Initialize the environment to be ready for automation
        """
        self.__init__()
        roblox()
        self.set_tower_delay(1)
        key("i", 1.5)
        key("o", 1.5)
        self.set_sprint(True)

    def align_cam(self):
        key("i", 1.5)
        key("o", 0.3)
        # attempt to put the target at this position
        target_pos = np.array([0.5, 0.1])
        # the amnt of time per screen distance during a step.
        # measured for the horizontal, computed for the vertical with aspect ratio
        step_ratio = 0.82
        # filters for the PLAY text
        color = (40, 169, 255)
        tolerance = 0.1 * 255

        for _ in range(4):
            img = fetch_screen(Rect((0, 0), (1, 1)))
            # filter for pixels within tolerance of the target color
            mask = np.all(np.abs(img[:, :] - color) <= tolerance, axis=2)
            # convert back into an image form
            img = (mask * 255).astype(np.uint8)
            # get the centroid, average of the bounding box
            reads = read_text(img)
            # reads = list(filter(lambda x: x[0].strip().upper() == "PLAY", reads))

            if len(reads) == 0:
                raise RuntimeError(
                    "Make sure the PLAY area's text is entirely in view."
                )

            read = reads[0]
            center = np.array(read[1]).sum(axis=0) / 4
            # normalize for window shape
            _, _, win_width, win_height = roblox(activate=False)
            center /= np.array([win_width, win_height])
            # adjust based on the diff
            diff = target_pos - center
            # convert delta into time
            aspect_ratio = win_height / win_width
            diff *= np.array([step_ratio, step_ratio * aspect_ratio])

            # execute adjustment
            if diff[0] > 0:
                key("left", abs(diff[0]))
            else:
                key("right", abs(diff[0]))
            # TODO: adjust the pitch
        key("o", 1.5)

    def set_sprint(self, sprint: bool):
        roblox()

        if self._is_sprinting == sprint:
            return

        key("Shift", 0.3)
        self._is_sprinting = sprint

    def rejoin(self):
        try:
            webbrowser.open(JOIN_LINK)
            tprint(f"Attempting to join server: {JOIN_LINK}")
        except webbrowser.Error as e:
            tprint(f"[bold red]An error occurred: {e}[/bold red]")
            raise e

    def swap_tower(self):
        """
        Monitor the screen for tower floors and swap decks
        """
        tprint("Starting [cyan bold]Tower Swap Monitor[/cyan bold]")

        state = LoopState()
        procedures = [
            Procedure(self._periodic_dismiss, interval=45),
            Procedure(self._handle_ui_nav_stuck),
            Procedure(self._ensure_battle_menu_is_open),
            Procedure(self._detect_current_floor),
            Procedure(self._handle_tower_reset),
            Procedure(self._create_deck_swap_procedure(range(0, 5), 1)),
            Procedure(self._create_deck_swap_procedure(range(60, 65), 2)),
            Procedure(self._create_deck_swap_procedure(range(83, 90), 3)),
            Procedure(self._handle_battle_timeout),
        ]

        while True:
            # Special handling for tower mode battle status
            if pixel_matches(BATTLE_STATUS.while_open, BATTLE_STATUS_COLOR):
                state.time_since_success = time()

            if not self._run_loop_procedures(procedures, state):
                break

    def main(self, do_bosspots: bool = True, do_ladder_afk: bool = False):
        tprint("Hello from [magenta bold]anime-card-clash[/magenta bold]! :)")
        tprint("[italic]I hope you didn't already press 'shift'[/italic]\n")
        self.clean()

        state = LoopState(do_bosspots=do_bosspots, do_ladder_afk=do_ladder_afk)
        procedures = [
            Procedure(self._handle_boss_pots_mode),
            Procedure(self._handle_ui_nav_stuck),
            Procedure(self._periodic_dismiss, interval=45),
            Procedure(self._handle_ladder_afk, interval=45),
            Procedure(self._handle_battle_status),
            Procedure(self._handle_battle_timeout),
        ]

        while True:
            if not self._run_loop_procedures(procedures, state):
                break
