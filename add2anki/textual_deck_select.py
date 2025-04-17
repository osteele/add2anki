import argparse
import asyncio
import json
import sys
from typing import Any, ClassVar

from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Label, ListItem, ListView, Static

from add2anki.anki_client import AnkiClient


class DeckSelectionScreen(Screen[None]):
    def __init__(self, anki_port: int, default_deck: str | None = None):
        super().__init__()
        self.client = AnkiClient(port=anki_port)
        self.default_deck = default_deck
        self.decks: list[str] = []
        self.deck_info: dict[str, Any] = {}
        self.selected_deck: str | None = None

    async def on_mount(self) -> None:
        print("[DEBUG] DeckSelectionScreen.on_mount called", file=sys.stderr)
        try:
            self.decks = await asyncio.to_thread(self.client.get_deck_names)
            print(f"[DEBUG] Decks: {self.decks}", file=sys.stderr)
            self.deck_info = {}
            self.query_one("#deck-list", ListView).clear()
            for deck in self.decks:
                self.query_one("#deck-list", ListView).append(ListItem(Label(deck)))
            list_view = self.query_one("#deck-list", ListView)
            if self.default_deck and self.default_deck in self.decks:
                idx = self.decks.index(self.default_deck)
                list_view.index = idx
            elif self.decks:
                list_view.index = 0  # Select the first deck by default
            list_view.focus()
            if list_view.index is not None:
                await self.show_deck_info(list_view.index)
        except Exception as e:
            print(f"[ERROR] Exception in DeckSelectionScreen.on_mount: {e}", file=sys.stderr)
            raise

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        print(f"[DEBUG] DeckSelectionScreen.on_button_pressed: {event.button.id}", file=sys.stderr)
        if event.button.id == "cancel-btn":
            self.app.exit(None)

    def compose(self) -> ComposeResult:
        print("[DEBUG] DeckSelectionScreen.compose called", file=sys.stderr)
        yield Header()
        with Vertical():
            yield Label("Select a deck:", id="select-label")
            yield ListView(id="deck-list")
            yield Static("If you see this, compose ran.", id="deck-info")
            yield Button("Cancel", id="cancel-btn")
        yield Footer()

    async def show_deck_info(self, idx: int) -> None:
        if 0 <= idx < len(self.decks):
            deck = self.decks[idx]
            stats = await asyncio.to_thread(self.client.get_deck_stats, deck)
            if stats:
                self.deck_info[deck] = {"card_count": stats["total"]}
                info = (
                    f"Cards: {stats['total']} (New: {stats['new']}, Learning: {stats['learning']}, "
                    f"Review: {stats['review']})"
                )
            else:
                info = "Card statistics not available"
        else:
            info = ""
        self.query_one("#deck-info", Static).update(info)

    async def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        list_view = self.query_one("#deck-list", ListView)
        idx = list_view.index
        if idx is not None:
            await self.show_deck_info(idx)

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        list_view = self.query_one("#deck-list", ListView)
        idx = list_view.index
        if idx is not None:
            self.selected_deck = self.decks[idx]
            print(f"Selected deck: {self.selected_deck}", file=sys.stderr)
            self.app.exit(self.selected_deck)


class NoteTypeSelectScreen(Screen[str | None]):
    def __init__(self, note_types: list[str], default_note_type: str | None = None):
        super().__init__()
        self.note_types = note_types
        self.default_note_type = default_note_type
        self.selected_note_type: str | None = None

    async def on_mount(self) -> None:
        print("[DEBUG] NoteTypeSelectScreen.on_mount called", file=sys.stderr)
        try:
            self.query_one("#note-type-list", ListView).clear()
            for nt in self.note_types:
                self.query_one("#note-type-list", ListView).append(ListItem(Label(nt)))
            list_view = self.query_one("#note-type-list", ListView)
            if self.default_note_type and self.default_note_type in self.note_types:
                idx = self.note_types.index(self.default_note_type)
                list_view.index = idx
            elif self.note_types:
                list_view.index = 0
            list_view.focus()
        except Exception as e:
            print(f"[ERROR] Exception in NoteTypeSelectScreen.on_mount: {e}", file=sys.stderr)
            raise

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        print(f"[DEBUG] NoteTypeSelectScreen.on_button_pressed: {event.button.id}", file=sys.stderr)
        if event.button.id == "cancel-btn":
            self.app.exit(None)

    def compose(self) -> ComposeResult:
        print("[DEBUG] NoteTypeSelectScreen.compose called", file=sys.stderr)
        yield Header()
        with Vertical():
            yield Label("Select a note type:", id="note-type-label")
            yield ListView(id="note-type-list")
            yield Button("Cancel", id="cancel-btn")
        yield Footer()

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        list_view = self.query_one("#note-type-list", ListView)
        idx = list_view.index
        if idx is not None:
            self.selected_note_type = self.note_types[idx]
            print(f"Selected note type: {self.selected_note_type}", file=sys.stderr)
            self.app.exit(self.selected_note_type)


class DeckAndNoteTypeSelectionApp(App):
    print(f"[DEBUG] Base class: {App.__module__}.{App.__name__}", file=sys.stderr)
    BINDINGS: ClassVar[list[BindingType]] = [("q", "quit", "Quit")]

    def __init__(
        self,
        anki_port: int,
        default_deck: str | None = None,
        note_types: list[str] | None = None,
        default_note_type: str | None = None,
        skip_deck_selection: bool = False,
        skip_note_selection: bool = False,
    ):
        super().__init__()
        self.anki_port = anki_port
        self.default_deck = default_deck
        self.note_types = note_types
        self.default_note_type = default_note_type
        self.skip_deck_selection = skip_deck_selection
        self.skip_note_selection = skip_note_selection
        self.selected_deck: str | None = None
        self.selected_note_type: str | None = None
        print("[DEBUG] DeckAndNoteTypeSelectionApp.__init__ called", file=sys.stderr)

    async def on_mount(self) -> None:
        print("[DEBUG] DeckAndNoteTypeSelectionApp.on_mount called", file=sys.stderr)
        client = AnkiClient(port=self.anki_port)
        decks = client.get_deck_names()
        print(f"[DEBUG] Decks available: {decks}", file=sys.stderr)
        if not decks:
            print("[DEBUG] No decks found. Exiting.", file=sys.stderr)
            self.exit({"deck": None, "note_type": None})
            return
        # Deck selection logic with skip flag
        if self.skip_deck_selection:
            print("[DEBUG] Skipping deck selection screen.", file=sys.stderr)
            self.selected_deck = self.default_deck if self.default_deck is not None else None
        elif len(decks) == 1:
            print("[DEBUG] Only one deck found, selecting it.", file=sys.stderr)
            self.selected_deck = decks[0]
        else:
            print("[DEBUG] Showing deck selection screen.", file=sys.stderr)
            deck_screen = DeckSelectionScreen(self.anki_port, default_deck=self.default_deck)
            result = await self.push_screen(deck_screen)
            print(f"[DEBUG] Deck selection result: {result}", file=sys.stderr)
            self.selected_deck = result
        if not self.selected_deck:
            print("[DEBUG] Deck selection cancelled or empty.", file=sys.stderr)
            self.exit({"cancelled": "true"})
            return
        # Note type selection logic with skip flag
        note_types = self.note_types
        if note_types is None:
            note_types = client.get_note_types()
        print(f"[DEBUG] Note types available: {note_types}", file=sys.stderr)
        if not note_types:
            print("[DEBUG] No note types found. Exiting.", file=sys.stderr)
            self.exit({"deck": self.selected_deck, "note_type": None})
            return
        if self.skip_note_selection:
            print("[DEBUG] Skipping note type selection screen.", file=sys.stderr)
            self.selected_note_type = self.default_note_type if self.default_note_type is not None else None
        elif len(note_types) == 1:
            print("[DEBUG] Only one note type found, selecting it.", file=sys.stderr)
            self.selected_note_type = note_types[0]
        else:
            print("[DEBUG] Showing note type selection screen.", file=sys.stderr)
            note_type_screen = NoteTypeSelectScreen(note_types, default_note_type=self.default_note_type)
            note_type_result = await self.push_screen(note_type_screen)
            print(f"[DEBUG] Note type selection result: {note_type_result}", file=sys.stderr)
            self.selected_note_type = note_type_result
        if not self.selected_note_type:
            print("[DEBUG] Note type selection cancelled or empty.", file=sys.stderr)
            self.exit({"cancelled": "true"})
        else:
            print(
                f"[DEBUG] Exiting with deck: {self.selected_deck}, note_type: {self.selected_note_type}",
                file=sys.stderr,
            )
            self.exit({"deck": self.selected_deck, "note_type": self.selected_note_type})

    def compose(self) -> ComposeResult:
        print("[DEBUG] DeckAndNoteTypeSelectionApp.compose called", file=sys.stderr)
        # Yield a dummy container; the app will immediately push the real screens
        yield Static("")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=False, default=8765)
    parser.add_argument("--default_deck", type=str, required=False)
    parser.add_argument("--default_note_type", type=str, required=False)
    parser.add_argument("--note-types-json", type=str, required=False)
    parser.add_argument(
        "--skip-deck-selection", action="store_true", help="Skip deck selection screen and use default deck or None."
    )
    parser.add_argument(
        "--skip-note-selection",
        action="store_true",
        help="Skip note type selection screen and use default note type or None.",
    )
    args = parser.parse_args()
    note_types = json.loads(args.note_types_json) if args.note_types_json else None
    print("[DEBUG] about to create app", file=sys.stderr)
    app = DeckAndNoteTypeSelectionApp(
        anki_port=args.port,
        default_deck=args.default_deck,
        note_types=note_types,
        default_note_type=args.default_note_type,
        skip_deck_selection=args.skip_deck_selection,
        skip_note_selection=args.skip_note_selection,
    )
    result = app.run()
    json.dump(result, sys.stdout)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
