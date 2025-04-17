"""Tests for the textual UI components."""

import asyncio
from typing import cast
from unittest.mock import MagicMock

import pytest
from textual.app import App
from textual.widgets import DataTable, Tree

from add2anki.anki_client import AnkiClient
from add2anki.textual_ui import (
    DeckInfo,
    DeckSelectionScreen,
    NoteTypeSelectionScreen,
    select_deck_and_note_type,
)


@pytest.fixture
def anki_client() -> MagicMock:
    """Create a mock AnkiClient for testing."""
    client = MagicMock(spec=AnkiClient)
    client.get_deck_names = MagicMock(
        return_value=[
            "Chinese::HSK 1",
            "Chinese::HSK 2",
            "French::Beginner",
        ]
    )
    client.get_deck_stats = MagicMock(
        side_effect=lambda deck_name: {
            "Chinese::HSK 1": {"total": 450, "new": 50, "learning": 20, "review": 30},
            "Chinese::HSK 2": {"total": 200, "new": 20, "learning": 5, "review": 10},
            "French::Beginner": {"total": 200, "new": 20, "learning": 5, "review": 10},
        }[deck_name]
    )
    client.get_deck_note_types = MagicMock(
        side_effect=lambda deck_name, *_: {
            "Chinese::HSK 1": [("Chinese Basic", 300), ("Chinese Audio", 150)],
            "Chinese::HSK 2": [("Chinese Basic", 200)],
            "French::Beginner": [("French Basic", 200)],
        }[deck_name]
    )
    client.get_field_names = MagicMock(return_value=["Chinese", "Pinyin", "English"])
    client.get_card_templates = MagicMock(return_value=["Chinese -> English", "English -> Chinese"])
    client.get_model_sort_field = MagicMock(return_value="Chinese")
    client.get_first_field = MagicMock(return_value="Chinese")
    return cast(MagicMock, client)  # Cast to help type checker


@pytest.mark.asyncio
async def test_deck_selection_screen() -> None:
    # Fully explicit mock setup BEFORE screen construction
    anki_client = MagicMock(spec=AnkiClient)
    anki_client.get_deck_names = MagicMock(return_value=["Chinese::HSK 1", "French::Beginner"])
    anki_client.get_deck_stats = MagicMock(
        side_effect=lambda deck_name: {
            "Chinese::HSK 1": {"total": 450, "new": 50, "learning": 20, "review": 30},
            "French::Beginner": {"total": 200, "new": 20, "learning": 5, "review": 10},
        }[deck_name]
    )
    anki_client.get_deck_note_types = MagicMock(
        side_effect=lambda deck_name, *_: {
            "Chinese::HSK 1": [("Chinese Basic", 300), ("Chinese Audio", 150)],
            "French::Beginner": [("French Basic", 200)],
        }[deck_name]
    )
    app = App[DeckInfo | None]()
    screen = DeckSelectionScreen(cast(AnkiClient, anki_client))
    async with app.run_test():

        async def simulate_user():
            await asyncio.sleep(0.01)
            # Wait for the tree to be populated
            for _ in range(20):
                try:
                    tree = screen.query_one(Tree[str])
                    if tree.root and tree.root.children:
                        break
                except Exception:
                    pass
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("Tree not populated")
            assert len(tree.root.children) == 2  # Chinese and French
            chinese_node = tree.root.children[0]  # Chinese
            hsk1_node = chinese_node.children[0]  # HSK 1
            tree.select_node(hsk1_node)
            # Explicitly call the event handler to set selected_deck
            screen.on_tree_node_selected(Tree.NodeSelected(hsk1_node))
            # Wait for the DataTable to be populated
            for _ in range(20):
                table = screen.query_one(DataTable)
                if len(table.rows) == 2:
                    break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("DataTable not populated")
            screen.action_select()

        user_task = asyncio.create_task(simulate_user())
        result = await app.push_screen(screen)
        await user_task
        assert isinstance(result, DeckInfo)
        assert result.name == "Chinese::HSK 1"


@pytest.mark.asyncio
async def test_note_type_selection_screen(anki_client: MagicMock) -> None:
    # Set up async mock return values FIRST
    anki_client.get_deck_note_types = MagicMock(
        side_effect=lambda deck_name, *_: {
            "Chinese::HSK 1": [("Chinese Basic", 300), ("Chinese Audio", 150)],
            "French::Beginner": [("French Basic", 200)],
        }[deck_name]
    )
    anki_client.get_field_names = MagicMock(return_value=["Chinese", "Pinyin", "English"])
    anki_client.get_card_templates = MagicMock(return_value=["Chinese -> English", "English -> Chinese"])
    anki_client.get_model_sort_field = MagicMock(return_value="Chinese")
    anki_client.get_first_field = MagicMock(return_value="Chinese")
    app = App[str | None]()
    deck_info = DeckInfo(
        name="Chinese::HSK 1",
        stats={
            "total": 450,
            "new": 50,
            "learning": 20,
            "review": 30,
        },
        note_types=[
            ("Chinese Basic", 300),
            ("Chinese Audio", 150),
        ],
    )
    screen = NoteTypeSelectionScreen(cast(AnkiClient, anki_client), deck_info)
    async with app.run_test():

        async def simulate_user():
            await asyncio.sleep(0.01)
            for _ in range(20):
                try:
                    table = screen.query_one(DataTable)
                    break
                except Exception:
                    await asyncio.sleep(0.05)
            else:
                raise AssertionError("DataTable not present on screen after waiting")
            assert len(table.rows) == 2  # Two note types
            table.move_cursor(row=0)
            screen.action_select()

        user_task = asyncio.create_task(simulate_user())
        result = await app.push_screen(screen)
        await user_task
        assert result == "Chinese Basic"


@pytest.mark.asyncio
async def test_select_deck_and_note_type(anki_client: MagicMock) -> None:
    # Set up mock return values FIRST
    anki_client.get_deck_names = MagicMock(return_value=["Chinese::HSK 1", "French::Beginner"])
    anki_client.get_deck_stats = MagicMock(
        side_effect=lambda deck_name: {
            "Chinese::HSK 1": {"total": 450, "new": 50, "learning": 20, "review": 30},
            "French::Beginner": {"total": 200, "new": 20, "learning": 5, "review": 10},
        }[deck_name]
    )
    anki_client.get_deck_note_types = MagicMock(
        side_effect=lambda deck_name, *_: {
            "Chinese::HSK 1": [("Chinese Basic", 300), ("Chinese Audio", 150)],
            "French::Beginner": [("French Basic", 200)],
        }[deck_name]
    )
    anki_client.get_field_names = MagicMock(return_value=["Chinese", "Pinyin", "English"])
    anki_client.get_card_templates = MagicMock(return_value=["Chinese -> English", "English -> Chinese"])
    anki_client.get_model_sort_field = MagicMock(return_value="Chinese")
    anki_client.get_first_field = MagicMock(return_value="Chinese")
    app = App()

    async def simulate_user(app: App):
        await asyncio.sleep(0.01)
        # Deck selection
        deck_screen = app.screen_stack[-1]
        for _ in range(20):
            try:
                tree = deck_screen.query_one(Tree[str])
                if tree.root and tree.root.children:
                    break
            except Exception:
                pass
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("Tree not populated")
        chinese_node = tree.root.children[0]
        hsk1_node = chinese_node.children[0]
        tree.select_node(hsk1_node)
        # Explicitly call the event handler to set selected_deck
        deck_screen.on_tree_node_selected(Tree.NodeSelected(hsk1_node))
        # Wait for the DataTable to be populated
        for _ in range(20):
            table = deck_screen.query_one(DataTable)
            if len(table.rows) == 2:
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("DataTable not populated")
        deck_screen.action_select()
        # Note type selection
        note_screen = app.screen_stack[-1]
        for _ in range(20):
            try:
                table = note_screen.query_one(DataTable)
                if len(table.rows) == 2:
                    break
            except Exception:
                await asyncio.sleep(0.05)
        table.move_cursor(row=0)
        note_screen.action_select()

    async with app.run_test():
        user_task = asyncio.create_task(simulate_user(app))
        deck_name, note_type = await select_deck_and_note_type(cast(AnkiClient, anki_client))
        await user_task
        assert deck_name == "Chinese::HSK 1"
        assert note_type == "Chinese Basic"


@pytest.mark.asyncio
async def test_select_deck_and_note_type_with_defaults(anki_client: MagicMock) -> None:
    # Set up mock return values FIRST
    anki_client.get_deck_names = MagicMock(return_value=["Chinese::HSK 1", "French::Beginner"])
    anki_client.get_deck_stats = MagicMock(
        side_effect=lambda deck_name: {
            "Chinese::HSK 1": {"total": 450, "new": 50, "learning": 20, "review": 30},
            "French::Beginner": {"total": 200, "new": 20, "learning": 5, "review": 10},
        }[deck_name]
    )
    anki_client.get_deck_note_types = MagicMock(
        side_effect=lambda deck_name, *_: {
            "Chinese::HSK 1": [("Chinese Basic", 300), ("Chinese Audio", 150)],
            "French::Beginner": [("French Basic", 200)],
        }[deck_name]
    )
    anki_client.get_field_names = MagicMock(return_value=["Chinese", "Pinyin", "English"])
    anki_client.get_card_templates = MagicMock(return_value=["Chinese -> English", "English -> Chinese"])
    anki_client.get_model_sort_field = MagicMock(return_value="Chinese")
    anki_client.get_first_field = MagicMock(return_value="Chinese")
    app = App()

    async def simulate_user(app: App):
        await asyncio.sleep(0.01)
        # Deck selection
        deck_screen = app.screen_stack[-1]
        for _ in range(20):
            try:
                tree = deck_screen.query_one(Tree[str])
                if tree.root and tree.root.children:
                    break
            except Exception:
                pass
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("Tree not populated")
        chinese_node = tree.root.children[0]
        hsk1_node = chinese_node.children[0]
        tree.select_node(hsk1_node)
        # Explicitly call the event handler to set selected_deck
        deck_screen.on_tree_node_selected(Tree.NodeSelected(hsk1_node))
        # Wait for the DataTable to be populated
        for _ in range(20):
            table = deck_screen.query_one(DataTable)
            if len(table.rows) == 2:
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("DataTable not populated")
        deck_screen.action_select()
        # Note type selection
        note_screen = app.screen_stack[-1]
        for _ in range(20):
            try:
                table = note_screen.query_one(DataTable)
                if len(table.rows) == 2:
                    break
            except Exception:
                await asyncio.sleep(0.05)
        table.move_cursor(row=0)
        note_screen.action_select()

    async with app.run_test():
        user_task = asyncio.create_task(simulate_user(app))
        deck_name, note_type = await select_deck_and_note_type(
            cast(AnkiClient, anki_client),
            default_deck="Chinese::HSK 1",
            default_note_type="Chinese Basic",
        )
        await user_task
        assert deck_name == "Chinese::HSK 1"
        assert note_type == "Chinese Basic"


@pytest.mark.asyncio
async def test_select_deck_and_note_type_with_field_requirements(anki_client: MagicMock) -> None:
    # Set up mock return values FIRST
    anki_client.get_deck_names = MagicMock(return_value=["Chinese::HSK 1", "French::Beginner"])
    anki_client.get_deck_stats = MagicMock(
        side_effect=lambda deck_name: {
            "Chinese::HSK 1": {"total": 450, "new": 50, "learning": 20, "review": 30},
            "French::Beginner": {"total": 200, "new": 20, "learning": 5, "review": 10},
        }[deck_name]
    )
    anki_client.get_deck_note_types = MagicMock(
        side_effect=lambda deck_name, *_: {
            "Chinese::HSK 1": [("Chinese Basic", 300), ("Chinese Audio", 150)],
            "French::Beginner": [("French Basic", 200)],
        }[deck_name]
    )
    anki_client.get_field_names = MagicMock(return_value=["Chinese", "Pinyin", "English"])
    anki_client.get_card_templates = MagicMock(return_value=["Chinese -> English", "English -> Chinese"])
    anki_client.get_model_sort_field = MagicMock(return_value="Chinese")
    anki_client.get_first_field = MagicMock(return_value="Chinese")
    field_requirements = {
        "term": ["Chinese", "Hanzi"],
        "pronunciation": ["Pinyin", "Reading"],
        "translation": ["English", "Translation"],
    }
    app = App()

    async def simulate_user(app: App):
        await asyncio.sleep(0.01)
        # Deck selection
        deck_screen = app.screen_stack[-1]
        for _ in range(20):
            try:
                tree = deck_screen.query_one(Tree[str])
                if tree.root and tree.root.children:
                    break
            except Exception:
                pass
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("Tree not populated")
        chinese_node = tree.root.children[0]
        hsk1_node = chinese_node.children[0]
        tree.select_node(hsk1_node)
        # Explicitly call the event handler to set selected_deck
        deck_screen.on_tree_node_selected(Tree.NodeSelected(hsk1_node))
        # Wait for the DataTable to be populated
        for _ in range(20):
            table = deck_screen.query_one(DataTable)
            if len(table.rows) == 2:
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("DataTable not populated")
        deck_screen.action_select()
        # Note type selection
        note_screen = app.screen_stack[-1]
        for _ in range(20):
            try:
                table = note_screen.query_one(DataTable)
                if len(table.rows) == 2:
                    break
            except Exception:
                await asyncio.sleep(0.05)
        table.move_cursor(row=0)
        note_screen.action_select()

    async with app.run_test():
        user_task = asyncio.create_task(simulate_user(app))
        deck_name, note_type = await select_deck_and_note_type(
            cast(AnkiClient, anki_client),
            field_requirements=field_requirements,
        )
        await user_task
        assert deck_name == "Chinese::HSK 1"
        assert note_type == "Chinese Basic"
