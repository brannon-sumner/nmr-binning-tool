"""
Theme management for the NMR Binning Tool.

Holds every colour used by the UI in two sets, dark (the v1.0 look) and light.
A single :class:`Theme` object is shared by the widgets. Switching mode mutates
it in place, so each widget reads the current colours without being recreated.

Usage::

    theme = Theme(is_light_mode=False)
    theme.set_light_mode(True)
    stylesheet = theme.get_button_stylesheet("save")
"""

from pyqtgraph.Qt import QtGui


class Theme:
    """
    Colour set for the dark or light UI.

    Attributes are grouped by the part of the UI they style:

    - Buttons: default and coloured button backgrounds, rail toggle buttons
    - Bins: fill, edge, hover, selection, and drag colours on the plot
    - Plot: background colour
    - Selection: the Ctrl+drag rectangle and the new-bin preview region
    - Lists: row backgrounds for spectra and the bin-list highlight
    - Splitter: hover and resting colours of the resize handle
    """

    def __init__(self, is_light_mode: bool = False):
        """
        Parameters
        ----------
        is_light_mode : bool
            True to start in light mode, False for dark mode.
        """
        self.is_light_mode = is_light_mode
        self._update_colors()

    def _update_colors(self):
        """Load the colour set that matches ``is_light_mode``."""
        if self.is_light_mode:
            self._setup_light_mode()
        else:
            self._setup_dark_mode()

    def _setup_dark_mode(self):
        """Load the dark colour set. These values reproduce the v1.0 look."""
        # --- Buttons ---
        self.button_bg = QtGui.QColor(44, 44, 44)
        self.button_bg_hover = QtGui.QColor(58, 58, 58)
        self.button_bg_pressed = QtGui.QColor(37, 37, 37)
        self.button_text = QtGui.QColor(242, 242, 242)
        self.button_save_bg = QtGui.QColor(99, 143, 99)
        self.button_tutorial_bg = QtGui.QColor(90, 127, 102)
        self.button_contact_bg = QtGui.QColor(74, 106, 138)

        # --- NMR bins ---
        self.bin_fill = QtGui.QColor(255, 255, 220, 20)
        self.bin_edge = QtGui.QColor(230, 230, 230, 80)
        self.bin_highlight = QtGui.QColor(255, 230, 0, 50)
        self.bin_selected = QtGui.QColor(0, 200, 255, 70)
        self.bin_selected_edge = QtGui.QColor(0, 220, 255, 200)
        self.bin_drag = QtGui.QColor(100, 200, 255, 50)

        # --- Plot ---
        # Black is pyqtgraph's default background, so dark mode matches v1.0.
        self.plot_bg = QtGui.QColor(0, 0, 0)

        # --- Selection ---
        self.selection_rect_pen = (0, 180, 250)
        self.selection_rect_brush = (0, 180, 250, 50)
        self.temp_region_brush = (100, 200, 255, 80)

        # --- Lists ---
        self.list_bg = QtGui.QColor(60, 60, 60, 50)
        self.list_isolated = QtGui.QColor(255, 140, 0, 160)
        self.list_selected = QtGui.QColor(100, 150, 255, 120)
        self.list_bin_highlight = QtGui.QColor(100, 200, 255, 100)

        # --- Splitter handle ---
        self.splitter_hover_bg = QtGui.QColor(255, 255, 255, 38)
        self.splitter_hover_pen = QtGui.QColor(255, 255, 255, 255)
        self.splitter_normal_pen = QtGui.QColor(255, 255, 255, 140)

    def _setup_light_mode(self):
        """Load the light colour set. Bin and selection colours are darker for contrast on white."""
        # --- Buttons ---
        self.button_bg = QtGui.QColor(220, 220, 220)
        self.button_bg_hover = QtGui.QColor(200, 200, 200)
        self.button_bg_pressed = QtGui.QColor(180, 180, 180)
        self.button_text = QtGui.QColor(30, 30, 30)
        self.button_save_bg = QtGui.QColor(150, 200, 150)
        self.button_tutorial_bg = QtGui.QColor(140, 180, 150)
        self.button_contact_bg = QtGui.QColor(140, 160, 200)

        # --- NMR bins ---
        self.bin_fill = QtGui.QColor(100, 150, 200, 40)
        self.bin_edge = QtGui.QColor(50, 100, 150, 180)
        self.bin_highlight = QtGui.QColor(50, 100, 200, 60)
        self.bin_selected = QtGui.QColor(0, 100, 200, 100)
        self.bin_selected_edge = QtGui.QColor(0, 80, 180, 255)
        self.bin_drag = QtGui.QColor(50, 100, 200, 80)

        # --- Plot ---
        self.plot_bg = QtGui.QColor(255, 255, 255)

        # --- Selection ---
        self.selection_rect_pen = (0, 100, 180)
        self.selection_rect_brush = (0, 100, 180, 50)
        self.temp_region_brush = (50, 100, 200, 80)

        # --- Lists ---
        self.list_bg = QtGui.QColor(200, 200, 200, 80)
        self.list_isolated = QtGui.QColor(255, 150, 50, 200)
        self.list_selected = QtGui.QColor(100, 150, 220, 150)
        self.list_bin_highlight = QtGui.QColor(50, 120, 220, 90)

        # --- Splitter handle ---
        self.splitter_hover_bg = QtGui.QColor(50, 50, 50, 50)
        self.splitter_hover_pen = QtGui.QColor(50, 50, 50, 255)
        self.splitter_normal_pen = QtGui.QColor(100, 100, 100, 180)

    def set_light_mode(self, is_light: bool) -> None:
        """
        Switch between dark and light colours.

        Parameters
        ----------
        is_light : bool
            True for light mode, False for dark mode.
        """
        self.is_light_mode = is_light
        self._update_colors()

    def get_button_stylesheet(self, style_type: str = "default") -> str:
        """
        Return a ``setStyleSheet`` string for a button.

        Parameters
        ----------
        style_type : str
            ``"default"``, ``"save"``, ``"tutorial"``, or ``"contact"``.
            Any other value returns an empty string.

        Returns
        -------
        str
            The stylesheet. An empty string leaves the native Qt button look.

        Notes
        -----
        In dark mode the default button gets no stylesheet, and the coloured
        buttons set only their background. That matches v1.0 exactly. In light
        mode the default button gets borders, padding, and hover states.
        """
        if style_type == "default":
            if not self.is_light_mode:
                return ""
            return (
                f"QPushButton {{"
                f"  background-color: {self.button_bg.name()};"
                f"  color: {self.button_text.name()};"
                f"  border: 1px solid #555555;"
                f"  border-radius: 4px;"
                f"  padding: 4px;"
                f"}}"
                f"QPushButton:hover {{ background-color: {self.button_bg_hover.name()}; }}"
                f"QPushButton:pressed {{ background-color: {self.button_bg_pressed.name()}; }}"
            )
        colors = {
            "save": self.button_save_bg,
            "tutorial": self.button_tutorial_bg,
            "contact": self.button_contact_bg,
        }
        if style_type in colors:
            return f"background-color: {colors[style_type].name()};"
        return ""

    def get_rail_button_stylesheet(self) -> str:
        """
        Return the stylesheet for the thin toggle buttons on the plot's side rail.

        The buttons are 14 px wide and 20 px tall, with a 10 px bold label.
        """
        return (
            f"QPushButton {{"
            f"  min-width: 14px;"
            f"  max-width: 14px;"
            f"  min-height: 20px;"
            f"  max-height: 20px;"
            f"  border: 1px solid #555555;"
            f"  border-radius: 4px;"
            f"  background-color: {self.button_bg.name()};"
            f"  color: {self.button_text.name()};"
            f"  font-size: 10px;"
            f"  font-weight: 700;"
            f"  padding: 0px;"
            f"}}"
            f"QPushButton:hover {{ background-color: {self.button_bg_hover.name()}; }}"
            f"QPushButton:pressed {{ background-color: {self.button_bg_pressed.name()}; }}"
        )
