import unittest
from tkinter import TclError

from ui.lobby_ui import _widget_exists


class WidgetExistsTests(unittest.TestCase):
    def test_returns_false_when_tk_application_is_destroyed(self):
        class DestroyedWidget:
            def winfo_exists(self):
                raise TclError('can\'t invoke "winfo" command: application has been destroyed')

        self.assertFalse(_widget_exists(DestroyedWidget()))

    def test_returns_false_for_missing_widget(self):
        self.assertFalse(_widget_exists(None))

    def test_returns_true_for_live_widget(self):
        class LiveWidget:
            def winfo_exists(self):
                return 1

        self.assertTrue(_widget_exists(LiveWidget()))


if __name__ == "__main__":
    unittest.main()
