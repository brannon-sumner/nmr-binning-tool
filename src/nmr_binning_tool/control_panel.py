# Copyright (c) 2026 Your Name
# Licensed under the MIT License. See LICENSE file in the project root.

"""
Control panel for the NMR Binning Tool.

This module provides :class:`ControlPanelUI`, the widget docked to the right of
the NMR plot. It contains the dataset controls, bin operations (add, undo, redo,
save), display toggles (bin visibility, bin editing, Chenomx offset, background
spectrum opacity), the light/dark mode checkbox, and the Tutorial, Citation,
and Contact dialogs.

The panel only translates user actions into calls on the ``BinModel`` (data)
and the ``NMRBinningUI`` (plot). It draws nothing itself. Changes made elsewhere
(for example, the B key or a pan on the plot) reach the panel through Qt signals,
so the widgets stay in sync with the plot and model.
"""

import os

from pyqtgraph.Qt import QtWidgets, QtCore

from nmr_binning_tool.citation import CITATION_HTML
from nmr_binning_tool.theme import Theme


class ControlPanelUI(QtWidgets.QWidget):
    """
    Right-hand control panel, embedded in the main window by ``main.py``.

    Parameters
    ----------
    model : BinModel
        Shared data model. The panel listens to its signals and calls its
        add, undo, redo, and save methods.
    ppm : numpy.ndarray
        Initial ppm axis. Replaced through :meth:`update_ppm` after loading.
    nmr_ui : NMRBinningUI or None
        The plot widget being controlled. Callbacks that touch the plot return
        early when this is None.
    theme : Theme or None
        Colour scheme for the buttons. Defaults to a new dark-mode Theme.
    """

    def __init__(self, model, ppm, nmr_ui=None, theme=None):
        super().__init__()
        self.model = model
        self.ppm = ppm
        self.nmr_ui = nmr_ui
        self.theme = theme if theme is not None else Theme()
        self._reload_callback = None  # installed by main.py via set_reload_callback

        self.setup_ui()

        # Model changes update the bin count, the Save button, and undo/redo state.
        self.model.bins_changed.connect(self.on_bins_changed)
        self.model.history_changed.connect(self.on_history_changed)

        if self.nmr_ui is not None:
            # Panning or zooming the plot updates the range spinboxes.
            self.nmr_ui.viewbox.sigRangeChanged.connect(self._update_y_controls)
            # The B key hides bins on the plot; mirror that in the checkbox.
            self.nmr_ui.bins_visibility_changed.connect(self._on_bins_visibility_changed)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def setup_ui(self):
        """Build every widget and lay them out top to bottom."""
        layout = QtWidgets.QVBoxLayout()
        layout.setSpacing(10)

        # --- Dataset: the file label and the Load button ---
        ds_label = QtWidgets.QLabel("Dataset")
        ds_font = ds_label.font()
        ds_font.setBold(True)
        ds_label.setFont(ds_font)
        layout.addWidget(ds_label)

        self.lbl_current_file = QtWidgets.QLabel("No file loaded")
        self.lbl_current_file.setWordWrap(True)
        self.lbl_current_file.setStyleSheet("font-size: 10px; color: #aaaaaa;")
        layout.addWidget(self.lbl_current_file)

        self.btn_load = QtWidgets.QPushButton("Load Dataset…")
        self.btn_load.clicked.connect(self._on_load_dataset_clicked)
        layout.addWidget(self.btn_load)

        layout.addSpacing(5)

        # --- Bin operations: title, custom bin entry, undo/redo, save ---
        title = QtWidgets.QLabel("Bin Operations")
        font = title.font()
        font.setPointSize(12)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)

        layout.addSpacing(10)

        layout.addWidget(QtWidgets.QLabel("Add Custom Bin"))

        start_row = QtWidgets.QHBoxLayout()
        self.input_start = QtWidgets.QDoubleSpinBox()
        self.input_start.setRange(0, 1)
        self.input_start.setValue(0.8)
        self.input_start.setDecimals(3)
        start_row.addWidget(QtWidgets.QLabel("Start (ppm):"))
        start_row.addWidget(self.input_start)
        layout.addLayout(start_row)

        stop_row = QtWidgets.QHBoxLayout()
        self.input_stop = QtWidgets.QDoubleSpinBox()
        self.input_stop.setRange(0, 1)
        self.input_stop.setValue(0.7)
        self.input_stop.setDecimals(3)
        stop_row.addWidget(QtWidgets.QLabel("Stop (ppm):"))
        stop_row.addWidget(self.input_stop)
        layout.addLayout(stop_row)

        self.btn_add_custom = QtWidgets.QPushButton("Add Custom Bin (Shift+Click+Drag)")
        self.btn_add_custom.clicked.connect(self.add_custom_bin)
        layout.addWidget(self.btn_add_custom)

        # The "Clear all bins" button was retired. Use Ctrl+click on a bin, or Undo.

        layout.addSpacing(5)
        self.btn_undo = QtWidgets.QPushButton("Undo (Ctrl+Z)")
        self.btn_undo.clicked.connect(self.undo)
        self.btn_undo.setEnabled(False)  # enabled by on_history_changed
        layout.addWidget(self.btn_undo)

        self.btn_redo = QtWidgets.QPushButton("Redo (Ctrl+Y)")
        self.btn_redo.clicked.connect(self.redo)
        self.btn_redo.setEnabled(False)  # enabled by on_history_changed
        layout.addWidget(self.btn_redo)

        # Writes both the CSV and the MATLAB file in one step.
        layout.addSpacing(5)
        self.btn_save = QtWidgets.QPushButton("Save Bins (Ctrl+S)")
        self.btn_save.clicked.connect(self.save_bins)
        self.btn_save.setEnabled(False)  # enabled only when there are unsaved changes
        layout.addWidget(self.btn_save)

        # --- Display toggles ---
        # The "Show bins" label is rewritten with the bin count by on_bins_changed.
        layout.addSpacing(5)
        self.chk_show_bins = QtWidgets.QCheckBox("Show bins (B) - 0 bins")
        self.chk_show_bins.setChecked(True)
        self.chk_show_bins.stateChanged.connect(self._toggle_show_bins)
        layout.addWidget(self.chk_show_bins)

        # Off by default so that clicks on the plot cannot accidentally move bins.
        self.chk_edit_bins = QtWidgets.QCheckBox("Edit bins (drag / create / delete)")
        self.chk_edit_bins.setChecked(False)
        self.chk_edit_bins.stateChanged.connect(self._toggle_edit_bins)
        layout.addWidget(self.chk_edit_bins)

        # Chenomx alignment: a checkbox plus an editable ppm offset.
        chenomx_row = QtWidgets.QHBoxLayout()
        self.chk_chenomx = QtWidgets.QCheckBox("Chenomx Adjustment")
        self.chk_chenomx.setChecked(False)
        self.chk_chenomx.stateChanged.connect(self._toggle_chenomx)
        self.spn_chenomx = QtWidgets.QDoubleSpinBox()
        self.spn_chenomx.setRange(-1.0, 1.0)
        self.spn_chenomx.setSingleStep(0.001)
        self.spn_chenomx.setDecimals(4)
        self.spn_chenomx.setValue(-0.016)
        self.spn_chenomx.setSuffix(" ppm")
        self.spn_chenomx.setEnabled(False)  # only active while the checkbox is checked
        self.spn_chenomx.valueChanged.connect(self._chenomx_value_changed)
        chenomx_row.addWidget(self.chk_chenomx)
        chenomx_row.addWidget(self.spn_chenomx)
        layout.addLayout(chenomx_row)

        # --- Hidden widgets ---
        # The range spinboxes and the resolution controls are never added to the
        # layout. They stay alive because code still reads or writes them:
        # _update_y_controls mirrors the plot's range into the range spinboxes,
        # main.py reads and sets the y-range, and _toggle_pixel_resolution runs
        # at startup to configure the plot.
        self.input_xmin = self._make_range_spinbox(0, self._x_range_changed)
        self.input_xmax = self._make_range_spinbox(1, self._x_range_changed)
        self.input_ymin = self._make_range_spinbox(0, self._y_range_changed)
        self.input_ymax = self._make_range_spinbox(1, self._y_range_changed)

        pixel_row = QtWidgets.QHBoxLayout()
        self.chk_pixel_resolution = QtWidgets.QCheckBox("Dynamic resolution:")
        self.chk_pixel_resolution.setChecked(True)
        self.chk_pixel_resolution.stateChanged.connect(self._toggle_pixel_resolution)
        pixel_row.addWidget(self.chk_pixel_resolution)
        self.spn_pixel_factor = QtWidgets.QDoubleSpinBox()
        self.spn_pixel_factor.setRange(0.1, 20.0)
        self.spn_pixel_factor.setSingleStep(0.5)
        self.spn_pixel_factor.setValue(1.0)
        self.spn_pixel_factor.setDecimals(1)
        self.spn_pixel_factor.setSuffix(" pt/px")
        self.spn_pixel_factor.valueChanged.connect(self._pixel_factor_changed)
        pixel_row.addWidget(self.spn_pixel_factor)

        # --- Background spectrum opacity ---
        layout.addSpacing(10)
        layout.addWidget(QtWidgets.QLabel("Background Spectra Opacity:",
                                          alignment=QtCore.Qt.AlignmentFlag.AlignCenter))
        opacity_row = QtWidgets.QHBoxLayout()
        self.sld_opacity = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.sld_opacity.setRange(0, 100)
        self.sld_opacity.setValue(59)  # ~150/255 = 59 %, the NMRBinningUI default
        self.sld_opacity.setTickPosition(QtWidgets.QSlider.TickPosition.TicksBelow)
        self.sld_opacity.setTickInterval(10)
        self.lbl_opacity = QtWidgets.QLabel("59%")
        self.sld_opacity.valueChanged.connect(self._opacity_changed)
        opacity_row.addWidget(self.sld_opacity)
        opacity_row.addWidget(self.lbl_opacity)
        layout.addLayout(opacity_row)

        # Stretch pushes the footer (theme toggle and info buttons) to the bottom.
        layout.addStretch()

        layout.addSpacing(5)
        self.chk_light_mode = QtWidgets.QCheckBox("Light Mode")
        self.chk_light_mode.setChecked(False)
        self.chk_light_mode.stateChanged.connect(self._toggle_light_mode)
        layout.addWidget(self.chk_light_mode)

        self.btn_tutorial = QtWidgets.QPushButton("Tutorial")
        self.btn_tutorial.clicked.connect(self._show_tutorial)
        layout.addWidget(self.btn_tutorial)

        self.btn_citation = QtWidgets.QPushButton("Citation")
        self.btn_citation.clicked.connect(self._show_citation)
        layout.addWidget(self.btn_citation)

        self.btn_contact = QtWidgets.QPushButton("Contact Author")
        self.btn_contact.clicked.connect(self._show_contact)
        layout.addWidget(self.btn_contact)

        self._apply_theme_styles()

        self.setLayout(layout)

        # Apply the dynamic-resolution defaults to the plot now that it exists.
        self._toggle_pixel_resolution(self.chk_pixel_resolution.checkState())

    def _make_range_spinbox(self, initial, callback):
        """Create a wide-range spinbox for the hidden display-range controls."""
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(-1e9, 1e9)
        spin.setDecimals(4)
        spin.setValue(initial)
        spin.valueChanged.connect(callback)
        return spin

    def _apply_theme_styles(self):
        """
        Apply the current theme's stylesheets to every themed button.

        Runs once while the panel is built and again whenever the theme changes,
        so the two paths cannot drift apart.
        """
        default_style = self.theme.get_button_stylesheet()
        self.btn_load.setStyleSheet(default_style)
        self.btn_add_custom.setStyleSheet(default_style)
        self.btn_undo.setStyleSheet(default_style)
        self.btn_redo.setStyleSheet(default_style)
        self.btn_save.setStyleSheet(self.theme.get_button_stylesheet("save"))
        self.btn_tutorial.setStyleSheet(self.theme.get_button_stylesheet("tutorial"))
        self.btn_citation.setStyleSheet(default_style)
        self.btn_contact.setStyleSheet(self.theme.get_button_stylesheet("contact"))

    # ------------------------------------------------------------------
    # Public API used by main.py
    # ------------------------------------------------------------------

    def update_ppm(self, new_ppm):
        """
        Adopt a new ppm axis after a dataset finishes loading.

        Keeps the custom-bin spinboxes within the new range and resets them to
        sensible defaults. The range is set before the value so the default is
        not clamped to the previous range.
        """
        self.ppm = new_ppm
        if new_ppm.size > 0:
            self.input_start.setRange(new_ppm.min(), new_ppm.max())
            self.input_stop.setRange(new_ppm.min(), new_ppm.max())
            self.input_start.setValue(new_ppm.max() * 0.8)
            self.input_stop.setValue(new_ppm.max() * 0.7)
        else:
            self.input_start.setRange(0, 1)
            self.input_stop.setRange(0, 1)

    def set_reload_callback(self, callback):
        """Store the function that loads or reloads a MATLAB dataset from a path."""
        self._reload_callback = callback

    def set_current_file(self, filepath):
        """Show the loaded file's name and full path, or 'No file loaded' if None."""
        if filepath:
            self.lbl_current_file.setText(
                f"{os.path.basename(filepath)}\n{os.path.abspath(filepath)}"
            )
            self.lbl_current_file.setToolTip(filepath)
        else:
            self.lbl_current_file.setText("No file loaded")
            self.lbl_current_file.setToolTip("")

    def set_chenomx_available(self):
        """Enable the Chenomx controls. Called once a dataset is available."""
        self.chk_chenomx.setEnabled(True)
        self.chk_chenomx.setToolTip(
            "Apply a visual ppm offset for Chenomx alignment."
        )

    def _update_save_button(self):
        """Enable the Save button only while the model has unsaved changes."""
        self.btn_save.setEnabled(self.model.unsaved_changes)

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------

    def set_theme(self, theme):
        """
        Adopt a Theme object and make the checkbox and styles match it.

        The checkbox signal is blocked while its state is set, so setting it
        does not trigger _toggle_light_mode a second time. The explicit call
        at the end does the actual work.
        """
        self.theme = theme
        self.chk_light_mode.blockSignals(True)
        self.chk_light_mode.setChecked(theme.is_light_mode)
        self.chk_light_mode.blockSignals(False)
        self._toggle_light_mode(theme.is_light_mode)

    def _toggle_light_mode(self, state):
        """
        Switch the whole application between dark and light mode.

        Updates the shared Theme in place, restyles this panel's buttons, and
        asks the plot to re-colour itself. nmr_ui.set_theme also restyles the
        side-rail toggle buttons, so they are not handled here.
        """
        self.theme.set_light_mode(bool(state))
        self._apply_theme_styles()
        if self.nmr_ui is not None:
            self.nmr_ui.set_theme(self.theme)

    # ------------------------------------------------------------------
    # Bin operations
    # ------------------------------------------------------------------

    def add_custom_bin(self):
        """Add a bin using the Start and Stop spinbox values."""
        start = self.input_start.value()
        stop = self.input_stop.value()
        self.model.add_bin(start, stop, record=True)

    def undo(self):
        """Undo the last model change."""
        self.model.undo()

    def redo(self):
        """Redo the last undone model change."""
        self.model.redo()

    def save_bins(self):
        """Save bins to both the CSV and the MATLAB file, then refresh the Save button."""
        self.model.save_bins()
        self._update_save_button()

    def on_bins_changed(self):
        """Refresh the bin count in the checkbox label and the Save button."""
        n = len(self.model.bins)
        label = "1 bin" if n == 1 else f"{n} bins"
        self.chk_show_bins.setText(f"Show bins (B) - {label}")
        self._update_save_button()

    def on_history_changed(self):
        """Enable the Undo and Redo buttons only when there is something to undo or redo."""
        self.btn_undo.setEnabled(len(self.model.undo_stack) > 0)
        self.btn_redo.setEnabled(len(self.model.redo_stack) > 0)

    # ------------------------------------------------------------------
    # Dataset loading
    # ------------------------------------------------------------------

    def _on_load_dataset_clicked(self):
        """Ask for a .mat file and hand it to the reload callback."""
        filepath, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Select MATLAB Data File",
            "",
            "MATLAB Files (*.mat);;All Files (*)",
        )
        if filepath and self._reload_callback is not None:
            # The label updates before the callback runs. main.py may still
            # refuse the load if the user declines the unsaved-changes prompt.
            self.set_current_file(filepath)
            self._reload_callback(filepath)

    # ------------------------------------------------------------------
    # Plot toggles
    # ------------------------------------------------------------------

    def _toggle_show_bins(self, state):
        """Show or hide bins on the plot when the checkbox changes."""
        if self.nmr_ui is None:
            return
        self.nmr_ui.set_bins_visible(bool(state))

    def _on_bins_visibility_changed(self, visible: bool):
        """
        Sync the 'Show bins' checkbox when the plot's visibility changes (B key).

        Signals are blocked while the checkbox is set. Otherwise setChecked would
        fire _toggle_show_bins, which would call set_bins_visible again.
        """
        self.chk_show_bins.blockSignals(True)
        self.chk_show_bins.setChecked(visible)
        self.chk_show_bins.blockSignals(False)

    def _toggle_edit_bins(self, state):
        """Enable or disable bin dragging, creation, and deletion on the plot."""
        if self.nmr_ui is None:
            return
        self.nmr_ui.set_edit_bins_enabled(bool(state))

    def _toggle_chenomx(self, state):
        """
        Turn the Chenomx visual offset on or off.

        When off, the offset passed to the plot is 0.0. The spinbox keeps its
        value so re-enabling restores the previous offset.
        """
        enabled = bool(state)
        self.spn_chenomx.setEnabled(enabled)
        if self.nmr_ui is None:
            return
        value = self.spn_chenomx.value() if enabled else 0.0
        self.nmr_ui.set_chenomx_adjustment(enabled, value)

    def _chenomx_value_changed(self, value):
        """Apply a new Chenomx offset live, but only while the adjustment is enabled."""
        if not self.chk_chenomx.isChecked():
            return
        if self.nmr_ui is None:
            return
        self.nmr_ui.set_chenomx_adjustment(True, value)

    def _opacity_changed(self, value):
        """Pass the opacity slider (0-100 %) to the plot as a 0-255 alpha."""
        self.lbl_opacity.setText(f"{value}%")
        if self.nmr_ui is None:
            return
        self.nmr_ui.set_background_opacity(int(value * 255 / 100))

    def _toggle_pixel_resolution(self, state):
        """
        Turn dynamic resolution on or off and redraw the visible spectrum slice.

        The factor spinbox is only meaningful while dynamic resolution is on,
        so it is greyed out otherwise.
        """
        enabled = bool(state)
        self.spn_pixel_factor.setEnabled(enabled)
        if self.nmr_ui is None:
            return
        self.nmr_ui.enable_pixel_resolution = enabled
        self._force_resolution_refresh()

    def _pixel_factor_changed(self, value):
        """Store the points-per-pixel factor and redraw if dynamic resolution is on."""
        if self.nmr_ui is None:
            return
        self.nmr_ui.pixel_resolution_factor = float(value)
        if self.nmr_ui.enable_pixel_resolution:
            self._force_resolution_refresh()

    def _force_resolution_refresh(self):
        """
        Redraw the visible spectrum slice at the current resolution settings.

        Clearing the cached range and width makes _update_visible_data skip its
        early-return check, so the change is applied even if the view has not moved.
        """
        self.nmr_ui._last_range = None
        self.nmr_ui._last_width_px = None
        x_min, x_max = self.nmr_ui.viewbox.viewRange()[0]
        self.nmr_ui._update_visible_data(x_min, x_max)

    # ------------------------------------------------------------------
    # Display range (hidden spinboxes mirroring the plot)
    # ------------------------------------------------------------------

    def _x_range_changed(self, value=None):
        """Pan the plot to the x-range typed into the hidden spinboxes."""
        if self.nmr_ui is None:
            return
        xmin = self.input_xmin.value()
        xmax = self.input_xmax.value()
        if xmin >= xmax:  # ignore inverted ranges while the user is typing
            return
        self.nmr_ui.plot.setXRange(xmin, xmax)

    def _y_range_changed(self, value=None):
        """Set the plot's y-range from the hidden spinboxes (see _x_range_changed)."""
        if self.nmr_ui is None:
            return
        ymin = self.input_ymin.value()
        ymax = self.input_ymax.value()
        if ymin >= ymax:
            return
        self.nmr_ui.plot.setYRange(ymin, ymax)

    def _update_y_controls(self, viewbox, ranges):
        """
        Mirror the plot's current x and y ranges into the hidden spinboxes.

        Signals are blocked while the four spinboxes are set. Each setValue would
        otherwise call _x_range_changed or _y_range_changed, which would move the
        plot, which would emit sigRangeChanged again, and so on.
        """
        x0, x1 = ranges[0]
        y0, y1 = ranges[1]
        spinboxes = (self.input_xmin, self.input_xmax, self.input_ymin, self.input_ymax)
        for spin in spinboxes:
            spin.blockSignals(True)
        self.input_xmin.setValue(x0)
        self.input_xmax.setValue(x1)
        self.input_ymin.setValue(y0)
        self.input_ymax.setValue(y1)
        for spin in spinboxes:
            spin.blockSignals(False)

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------

    def _show_tutorial(self):
        """Show a quick-start guide for the main workflows."""
        QtWidgets.QMessageBox.information(
            self,
            "Tutorial",
            "<b>Quick Start</b><br><br>"
            "1) Click <b>Load Dataset…</b> to open/reload a .mat file.<br>"
            "2) Enable <b>Edit bins</b> to drag/create/delete bins.<br>"
            "3) Use <b>Shift+drag</b> to add bins and drag bin edges to resize.<br>"
            "4) Use <b>Ctrl+click</b> on a bin to delete it (Edit bins on).<br>"
            "5) Press <b>B</b> to hide/show bins.<br>"
            "6) Use <b>Ctrl+drag</b> on plot to select spectra; right-click a spectrum in list to isolate.<br>"
            "7) Use mouse wheel over axes to zoom X/Y. Press <b>Q</b>/<b>E</b> to zoom out/in.<br>"
            "8) Toggle <b>Chenomx Adjustment</b> for visual alignment with Chenomx.<br>"
            "9) Search spectra with <b>Search spectra...</b> and bins with <b>Search bins...</b> (by bin name/ppm).<br>"
            "10) Click a bin in the bin list to jump to it.<br>"
            "11) Press <b>Ctrl+S</b> (or Save Bins) to save updates.<br><br>"
            f"12) {CITATION_HTML}",
        )

    def _show_citation(self):
        """Show the software citation."""
        QtWidgets.QMessageBox.information(self, "Citation", CITATION_HTML)

    def _show_contact(self):
        """Show the author's contact addresses."""
        QtWidgets.QMessageBox.information(
            self,
            "Contact Author",
            "<b>Brannon Sumner</b><br><br>"
            "Email: <a href='mailto:brannon.sumner@uleth.ca'>brannon.sumner@uleth.ca</a><br>"
            "Email: <a href='mailto:BrannonLSumner@gmail.com'>BrannonLSumner@gmail.com</a>",
        )
