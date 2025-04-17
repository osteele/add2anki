# Textual UI Implementation for add2anki

## Overview

This document outlines the implementation plan for enhancing add2anki's CLI with a Textual-based UI for selecting Anki decks and note types. The implementation will provide a more user-friendly interface than the current command-line approach, with visual navigation and additional contextual information.

## Goals

1. Create a Textual UI for deck selection showing:
   - Hierarchical tree view of decks
   - Deck statistics in a detail pane (total cards, new, learning, review)
   - Note types used in the selected deck with card counts

2. Create a Textual UI for note type selection showing:
   - List of available note types
   - Field details in a detail pane
   - Card template information

3. Integrate these UIs into the CLI workflow with proper error handling
   - Allow users to cancel selection
   - Preserve previous selections in configuration
   - Handle edge cases (single deck/note type, no decks/note types)

## Implementation Plan

### 1. Extend AnkiClient with Additional Methods

The AnkiClient needs to be extended with methods to retrieve detailed information about decks and note types for display in the UI.

```python
def get_deck_stats(self, deck_name: str) -> dict[str, Any] | None:
    """Get statistics for a deck.
    
    Returns deck statistics (total, new, learning, review) or None if not available.
    The UI will gracefully handle missing statistics by not displaying them.
    """
    # Implementation using AnkiConnect API
    # Return None if getDeckStats endpoint isn't supported
    # Don't use fallback methods - UI should handle missing data gracefully

def get_deck_note_types(self, deck_name: str, 
                        field_requirements: dict[str, list[str]] | None = None, 
                        context: str | None = None) -> list[tuple[str, int]]:
    """Get note types used in a deck and their card counts, filtered by compatibility.
    
    Args:
        deck_name: Name of the deck to query
        field_requirements: Dict mapping field concepts to possible field names
                           e.g. {'audio': ['Audio', 'Sound', 'Media'], 
                                 'term': ['Chinese', 'Hanzi', 'Term']}
        context: Optional context (e.g., "Chinese") for additional filtering
    
    Returns:
        List of (note_type, count) tuples for compatible note types
    """
    # 1. Query cards in deck, grouping by note type
    # 2. If field_requirements is provided, filter to note types with matching fields:
    #    - For each concept, note type needs at least one field matching one of the names
    # 3. Apply additional context-specific filtering if needed

def get_field_names(self, note_type: str) -> list[str]:
    """Get field names for a specific note type."""
    # Implementation using modelFieldNames endpoint

def get_card_templates(self, note_type: str) -> list[str]:
    """Get card template names for a specific note type."""
    # Implementation using modelTemplates endpoint
    # Note: This only returns template names, not their content

def get_model_sort_field(self, note_type: str) -> str | None:
    """Get the field that is used for sorting in the browser."""
    # Implementation using modelGetJson endpoint
```

### 2. Create Textual UI Components

Create a new module `textual_ui.py` with the following classes:

#### DeckSelectionScreen

- Hierarchy tree of decks using Tree widget
- Detail pane showing deck statistics when deck is selected
- Table showing note types used in the selected deck
- Navigation with keyboard (Enter to select, ESC to cancel)

#### NoteTypeSelectionScreen

- List of note types with field counts
- Detail pane showing:
  - Field names and attributes (required, sort field, etc.)
  - Card template names (without showing the HTML template code or CSS styling)
- Navigation with keyboard (Enter to select, ESC to cancel)

#### SelectorApp

- Main Textual application that orchestrates the screens
- Entry point for UI-based selection

### 3. Create Helper Functions in CLI Module

Add functions to handle deck and note type selection with proper error handling:

```python
def select_deck(anki_client: AnkiClient, config_deck: str | None = None) -> str:
    """Select an Anki deck using the Textual UI.
    
    Args:
        anki_client: AnkiClient instance
        config_deck: Optional default deck from config
        
    Returns:
        Selected deck name
        
    Raises:
        click.Abort: If selection is cancelled by the user
        click.ClickException: If there is an error during selection
    """
    # Get available decks
    decks = anki_client.get_deck_names()
    
    # Handle special cases
    if not decks:
        raise click.ClickException("No decks found in Anki")
    
    if len(decks) == 1:
        deck = decks[0]
        console.print(f"[bold green]Using deck:[/bold green] {deck}")
        return deck
    
    # Use Textual UI for deck selection
    selected_deck, _ = select_deck_and_note_type(anki_client)
    if not selected_deck:
        console.print("[yellow]Deck selection cancelled by user[/yellow]")
        raise click.Abort()
    
    console.print(f"[bold green]Using deck:[/bold green] {selected_deck}")
    return selected_deck

def select_note_type_for_context(
    anki_client: AnkiClient,
    deck_name: str,
    context: str | None = None,
    required_note_types: list[str] | list[tuple[str, Any]] | None = None,
    config_note_type: str | None = None,
) -> str:
    """Select a note type for a given context using the Textual UI.
    
    Args:
        anki_client: AnkiClient instance
        deck_name: Name of the deck to add notes to
        context: Optional context (e.g., "Chinese", "CSV")
        required_note_types: Optional list of required note types
        config_note_type: Optional default note type from config
        
    Returns:
        Selected note type name
        
    Raises:
        click.Abort: If selection is cancelled by the user
        click.ClickException: If there is an error during selection
    """
    # Implementation with proper priority handling:
    # 1. If required_note_types is provided, choose from them
    # 2. If config_note_type is provided and valid, use it
    # 3. Otherwise, let user select from all available note types
```

### 4. Detailed Implementation Tasks

1. **AnkiClient Extensions**:
   - Implement `get_deck_stats` method using AnkiConnect's `getDeckStats` endpoint
   - Implement `get_deck_note_types` by querying cards in a deck and grouping by note type
   - Implement template and styling retrieval methods

2. **Textual UI Components**:
   - Create `DeckSelectionScreen` with tree-based navigation for decks
   - Implement deck statistics display in the detail pane
   - Create `NoteTypeSelectionScreen` with list-based selection
   - Implement note type details display with field and template information
   - Create `SelectorApp` to manage screens and handle selection workflow

3. **CLI Integration**:
   - Add helper functions for deck and note type selection
   - Update main CLI functions to use these helpers
   - Implement proper error handling with Click exceptions
   - Update configuration saving/loading to remember selections

4. **Error Handling**:
   - Handle case when no decks/note types are available
   - Handle selection cancellation
   - Handle invalid selections
   - Handle API errors gracefully

### 5. UI Design Details

#### Deck Selection Screen

```
┌─────────────────────────────────────────┬─────────────────────────────────────────┐
│ Select Deck                             │ Deck Details                            │
│                                         │                                         │
│ ▶ Decks                                 │ Deck: Chinese::HSK 3                    │
│   ├─ Chinese                            │                                         │
│   │  ├─ HSK 1                           │ Total Cards: 450                        │
│   │  ├─ HSK 2                           │ New Cards: 50                           │
│   │  ├─ HSK 3                           │ Learning: 20                            │
│   │  └─ HSK 4                           │ To Review: 30                           │
│   └─ French                             │                                         │
│      ├─ Beginner                        │ Note Types in Deck:                     │
│      └─ Intermediate                    │                                         │
│                                         │ Note Type       | Card Count            │
│                                         │ Chinese Basic   | 300                   │
│                                         │ Chinese Audio   | 150                   │
│                                         │                                         │
└─────────────────────────────────────────┴─────────────────────────────────────────┘
                     [Cancel]                             [Select]
```

#### Note Type Selection Screen

```
┌─────────────────────────────────────────┬─────────────────────────────────────────┐
│ Select Note Type for Deck: Chinese::HSK3│ Note Type Details                       │
│                                         │                                         │
│ Note Type       | Fields                │ Note Type: Chinese Basic                │
│ Chinese Basic   | 3 fields              │                                         │
│ Chinese Audio   | 4 fields              │ Sort Field: Chinese                     │
│ Vocab Study     | 5 fields              │                                         │
│                                         │ Fields:                                 │
│                                         │ Field Name      | Type                  │
│                                         │ Chinese         | Required (First)      │
│                                         │ Pinyin          | Standard              │
│                                         │ English         | Standard              │
│                                         │                                         │
│                                         │ Card Templates:                         │
│                                         │ Chinese -> English                      │
│                                         │ English -> Chinese                      │
│                                         │                                         │
└─────────────────────────────────────────┴─────────────────────────────────────────┘
                     [Cancel]                             [Select]
```

Note: The UI displays only template names, not their HTML content or CSS styling. This reduces complexity while still providing users with enough information to make an informed choice.

## Handling Selection Logic

The selection logic follows this priority order:

1. **Command-line argument provided**:
   - If the provided value exists in the available options, use it
   - If not, show a clear error message and abort

2. **No options available**:
   - Show a clear error message explaining what's missing and abort

3. **Only one option available**:
   - Automatically select it
   - Remember this in the configuration
   - Show a message indicating what was selected

4. **Multiple options, default from config**:
   - If a previously used option is available in the current set, highlight it as default
   - User can still select any option or cancel

5. **User cancels selection**:
   - Raise Click.Abort() to exit the program cleanly
   - This avoids callers needing to handle this special case

## Error Messages

Error messages should be clear and actionable:

1. No decks available:
   ```
   Error: No decks found in Anki. Please create at least one deck.
   ```

2. No note types available:
   ```
   Error: No suitable note types found in Anki. Please create a note type with fields for Hanzi/Chinese, Pinyin/Pronunciation, and English/Translation.
   ```

3. Invalid deck/note type specified:
   ```
   Error: Deck "Chinese::HSK5" not found in Anki. Available decks are: Chinese::HSK1, Chinese::HSK2, Chinese::HSK3, Chinese::HSK4.
   ```

## Configuration

The configuration system will save and restore:
- Last used deck name
- Last used note type
- Any custom field mappings

This improves the user experience by defaulting to previously used selections when appropriate.