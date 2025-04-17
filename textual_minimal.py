from textual.app import App, ComposeResult
from textual.widgets import Footer, Header, Label


class MinimalApp(App[None]):
    def compose(self) -> ComposeResult:
        print("MinimalApp.compose called")
        yield Header()
        yield Label("Hello, Textual!")
        yield Footer()


if __name__ == "__main__":
    MinimalApp().run()
