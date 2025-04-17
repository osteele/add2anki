"""Textual UI components for add2anki."""

import asyncio
from dataclasses import dataclass
from typing import Any, TypeVar

from rich.console import Console
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Header, Static, Tree
from textual.widgets._tree import TreeNode

from add2anki.anki_client import AnkiClient

console = Console()

T = TypeVar("T")  # For generic types


@dataclass
class DeckInfo:
    """Information about a deck."""

    name: str
    stats: dict[str, int] | None = None
    note_types: list[tuple[str, int]] | None = None


class DeckSelectionScreen(Screen[DeckInfo | None]):
    """Screen for selecting an Anki deck."""

    BINDINGS = (
        Binding("escape", "cancel", "Cancel"),
        Binding("enter", "select", "Select", key_display="↵"),
    )

    def __init__(
        self,
        anki_client: AnkiClient,
        default_deck: str | None = None,
        field_requirements: dict[str, list[str]] | None = None,
    ) -> None:
        """Initialize the deck selection screen.

        Args:
            anki_client: AnkiClient instance
            default_deck: Optional default deck to select
            field_requirements: Optional field requirements for note types
        """
        super().__init__()
        self.anki_client = anki_client
        self.default_deck = default_deck
        self.field_requirements = field_requirements
        self.selected_deck: DeckInfo | None = None

    def compose(self) -> ComposeResult:
        """Create child widgets for the screen."""
        yield Header()
        yield Container(
            Horizontal(
                Container(
                    Static("Select Deck", classes="title"),
                    Tree[str]("Decks", "folder"),
                    id="left-pane",
                ),
                Container(
                    Static("Deck Details", classes="title"),
                    Static(id="deck-stats"),
                    Static("Note Types in Deck", classes="subtitle"),
                    DataTable(),
                    id="right-pane",
                ),
                id="main-container",
            )
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set up the screen when mounted."""
        # Get the deck tree widget
        tree = self.query_one(Tree[str])
        root = tree.root
        if not root:
            return

        # Get all decks and organize them hierarchically
        decks = self.anki_client.get_deck_names()
        deck_hierarchy: dict[str, dict[str, Any]] = {}

        for deck in decks:
            parts = deck.split("::")
            current = deck_hierarchy
            for i, part in enumerate(parts):
                if i == len(parts) - 1:
                    current[part] = {"name": deck}
                else:
                    if part not in current:
                        current[part] = {}
                    current = current[part]

        # Build the tree
        def add_to_tree(node: TreeNode[str], items: dict[str, dict[str, Any]]) -> None:
            for name, value in sorted(items.items()):
                if "name" in value:
                    # This is a leaf node (actual deck)
                    child = node.add(name, data=value["name"])
                    if value["name"] == self.default_deck:
                        tree.select_node(child)
                        self._update_deck_details(value["name"])
                else:
                    # This is a parent node (category)
                    child = node.add(name, data=None)
                    add_to_tree(child, value)

        add_to_tree(root, deck_hierarchy)
        tree.root.expand()

        # If we have a default deck, select it
        if self.default_deck:

            def find_and_select_node(node: TreeNode[str], target_data: str) -> bool:
                if node.data == target_data:
                    tree.select_node(node)
                    self._update_deck_details(target_data)
                    return True
                return any(find_and_select_node(child, target_data) for child in node.children)

            find_and_select_node(tree.root, self.default_deck)

    def _update_deck_details(self, deck_name: str) -> None:
        """Update the deck details pane.

        Args:
            deck_name: Name of the deck to show details for
        """
        # Get deck stats
        stats = self.anki_client.get_deck_stats(deck_name)
        note_types = self.anki_client.get_deck_note_types(deck_name, self.field_requirements)

        # Update the selected deck info
        self.selected_deck = DeckInfo(deck_name, stats, note_types)

        # Update stats display
        stats_widget = self.query_one("#deck-stats", Static)
        if stats:
            stats_text = (
                f"[b]Deck:[/b] {deck_name}\n\n"
                f"[b]Total Cards:[/b] {stats['total']}\n"
                f"[b]New Cards:[/b] {stats['new']}\n"
                f"[b]Learning:[/b] {stats['learning']}\n"
                f"[b]To Review:[/b] {stats['review']}"
            )
        else:
            stats_text = f"[b]Deck:[/b] {deck_name}\n\n[i]Statistics not available[/i]"
        stats_widget.update(Text.from_markup(stats_text))

        # Update note types table
        try:
            table = self.query_one(DataTable)
        except Exception:
            return
        table.clear()
        table.add_columns("Note Type", "Card Count")
        if note_types:
            for note_type, card_count in note_types:
                table.add_row(note_type, str(card_count))

    def on_tree_node_selected(self, event: Tree.NodeSelected[str]) -> None:
        """Handle tree node selection.

        Args:
            event: The node selection event
        """
        if event.node.data:  # Only handle leaf nodes (actual decks)
            self._update_deck_details(event.node.data)

    def action_select(self) -> None:
        """Handle deck selection."""
        if self.selected_deck:
            self.dismiss(self.selected_deck)

    def action_cancel(self) -> None:
        """Handle cancellation."""
        self.dismiss(None)


class NoteTypeSelectionScreen(Screen[str | None]):
    """Screen for selecting a note type."""

    BINDINGS = (
        Binding("escape", "cancel", "Cancel"),
        Binding("enter", "select", "Select", key_display="↵"),
    )

    def __init__(
        self,
        anki_client: AnkiClient,
        deck_info: DeckInfo,
        default_note_type: str | None = None,
    ) -> None:
        """Initialize the note type selection screen.

        Args:
            anki_client: AnkiClient instance
            deck_info: Information about the selected deck
            default_note_type: Optional default note type to select
        """
        super().__init__()
        self.anki_client = anki_client
        self.deck_info = deck_info
        self.default_note_type = default_note_type
        self.selected_note_type: str | None = None

    def compose(self) -> ComposeResult:
        """Create child widgets for the screen."""
        yield Header()
        yield Container(
            Horizontal(
                Container(
                    Static(f"Select Note Type for Deck: {self.deck_info.name}", classes="title"),
                    DataTable[Any](id="note-types"),
                    id="left-pane",
                ),
                Container(
                    Static("Note Type Details", classes="title"),
                    Static(id="note-type-details"),
                    id="right-pane",
                ),
                id="main-container",
            )
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set up the screen when mounted."""
        # Set up the note types table
        try:
            self.query_one("#note-types", DataTable)
        except Exception:
            # If the table isn't present yet, schedule population after mount
            self.call_after_refresh(self._populate_note_types_table)
            return
        self._populate_note_types_table()

    def _populate_note_types_table(self) -> None:
        try:
            table = self.query_one("#note-types", DataTable)
        except Exception:
            return
        if not getattr(table, "columns", []):
            table.add_columns("Note Type", "Fields")
        # Add rows for each note type
        if self.deck_info.note_types:
            default_row = -1
            for i, (note_type, _) in enumerate(self.deck_info.note_types):
                try:
                    fields = len(self.anki_client.get_field_names(note_type))
                except Exception:
                    fields = 0
                table.add_row(note_type, f"{fields} fields")
                if note_type == self.default_note_type:
                    default_row = i
            if default_row >= 0:
                table.move_cursor(row=default_row)
                if self.default_note_type is not None:
                    self._update_note_type_details(self.default_note_type)

    def _update_note_type_details(self, note_type: str) -> None:
        """Update the note type details pane.

        Args:
            note_type: Name of the note type to show details for
        """
        self.selected_note_type = note_type

        # Get note type details
        fields = self.anki_client.get_field_names(note_type)
        templates = self.anki_client.get_card_templates(note_type)
        sort_field = self.anki_client.get_model_sort_field(note_type)
        first_field = self.anki_client.get_first_field(note_type)

        # Build the details text
        details: list[str] = [
            f"[b]Note Type:[/b] {note_type}\n",
            f"[b]Sort Field:[/b] {sort_field or 'Not set'}\n",
            f"[b]First Field:[/b] {first_field or 'Not set'}\n\n",
            "[b]Fields:[/b]",
        ]

        for field in fields:
            field_type: list[str] = []
            if field == first_field:
                field_type.append("Required (First)")
            if field == sort_field:
                field_type.append("Sort Field")
            field_type_str = f" ({', '.join(field_type)})" if field_type else ""
            details.append(f"\n• {field}{field_type_str}")

        if templates:
            details.extend(["\n\n[b]Card Templates:[/b]"])
            for template in templates:
                details.append(f"\n• {template}")

        # Update the details widget
        details_widget = self.query_one("#note-type-details", Static)
        details_widget.update(Text.from_markup("\n".join(details)))

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Handle note type selection in the table.

        Args:
            event: The row selection event
        """
        note_type = event.row_key.value
        if note_type is not None:
            self._update_note_type_details(note_type)

    def action_select(self) -> None:
        """Handle note type selection."""
        if self.selected_note_type:
            self.dismiss(self.selected_note_type)

    def action_cancel(self) -> None:
        """Handle cancellation."""
        self.dismiss(None)


async def select_deck_and_note_type(
    anki_client: AnkiClient,
    default_deck: str | None = None,
    default_note_type: str | None = None,
    field_requirements: dict[str, list[str]] | None = None,
) -> tuple[str | None, str | None]:
    """Select a deck and note type using the Textual UI.

    Args:
        anki_client: AnkiClient instance
        default_deck: Optional default deck to select
        default_note_type: Optional default note type to select
        field_requirements: Optional field requirements for note types

    Returns:
        A tuple of (selected_deck_name, selected_note_type) or (None, None) if cancelled
    """

    app = App()
    result_future: asyncio.Future[tuple[str | None, str | None]] = asyncio.Future()

    async def run_selection() -> None:
        try:
            deck_screen = DeckSelectionScreen(anki_client, default_deck, field_requirements)
            deck_info = await app.push_screen(deck_screen)
            if not deck_info:
                result_future.set_result((None, None))
                app.exit()
                return
            note_screen = NoteTypeSelectionScreen(anki_client, deck_info, default_note_type)
            note_type = await app.push_screen(note_screen)
            if not note_type:
                result_future.set_result((None, None))
            else:
                result_future.set_result((deck_info.name, note_type))
            app.exit()
        except Exception as e:
            result_future.set_exception(e)
            app.exit()

    app.push_screen(DeckSelectionScreen(anki_client, default_deck, field_requirements))
    asyncio.create_task(run_selection())
    await app.run_async()
    try:
        return await result_future
    except Exception as e:
        console.print(f"[bold red]Error during deck/note type selection:[/bold red] {e}")
        return None, None
