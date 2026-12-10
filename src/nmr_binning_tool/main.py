# Copyright (c) 2026 Your Name
# Licensed under the MIT License. See LICENSE file in the project root.

"""
NMR Binning Tool - Main Application Entry Point
===============================================

This module serves as the main orchestrator for the NMR Binning Tool application.
It initializes the Qt application, creates all UI components (NMR plot viewer and
control panel), and handles MATLAB data loading through a background thread.

The application allows users to:
- Load and visualize NMR spectroscopy data from MATLAB files
- Create, edit, and manage spectral bins (regions of interest)
- Switch between dark and light UI themes
- Undo/redo bin modifications
- Export processed bin data

Dependencies:
    - PyQt/PySide (via pyqtgraph.Qt)
    - pyqtgraph: for scientific plotting
    - numpy: for numerical operations
    - Local modules: bin_model, nmr_ui, control_panel, theme, import_matlab
"""

import os
import sys

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtWidgets, QtCore, QtGui

from nmr_binning_tool.bin_model import BinModel
from nmr_binning_tool.nmr_ui import NMRBinningUI
from nmr_binning_tool.control_panel import ControlPanelUI
from nmr_binning_tool.theme import Theme
from nmr_binning_tool.import_matlab import load_matlab_database

# =========================================================================
# Application Metadata
# =========================================================================

APP_NAME = "NMR Binning Tool"
APP_VERSION = "v1.2.1"
APP_TITLE = f"{APP_NAME} {APP_VERSION} - by Brannon Sumner"


# =========================================================================
# Utility Functions
# =========================================================================

def resource_path(relative_path: str) -> str:
    """
    Return the correct path for a bundled PyInstaller resource.

    When the application is run as a standalone executable compiled by PyInstaller,
    resources are located in a temporary directory specified by sys._MEIPASS.
    When running from source, resources are in the project root folder.

    Parameters:
        relative_path: Path relative to the resource base directory

    Returns:
        Full path to the resource file
    """
    base_path = getattr(sys, "_MEIPASS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    return os.path.join(base_path, relative_path)


def create_example_bins(model: BinModel, ppm: np.ndarray) -> None:
    """
    Populate the model with example bins for demonstration.

    Used when no MATLAB data is loaded to show users what bins look like
    and provide a starting point for exploring the application.

    Parameters:
        model: BinModel instance to add bins to
        ppm: PPM axis (not used for example bins, but kept for consistency)
    """
    example_bins = [(8.5, 8.0), (6.7, 6.2), (3.5, 3.0)]
    for start, end in example_bins:
        model.add_bin(start, end, record=False)


# =========================================================================
# Main Application Initialization
# =========================================================================

def main():
    """
    Initialize and run the NMR Binning Tool application.

    This function:
    1. Configures PyQtGraph rendering options
    2. Creates the Qt application and main window
    3. Initializes the data model and theme system
    4. Creates UI components (NMR plot and control panel)
    5. Sets up data loading infrastructure
    6. Starts the event loop

    The function also handles:
    - Application icon loading
    - Command-line MATLAB file argument parsing
    - Synthetic data generation on first run
    - Window geometry and layout setup
    """

    # Configure PyQtGraph for better rendering performance and quality
    pg.setConfigOptions(useOpenGL=True, antialias=True)

    # Create Qt application early so windows can appear before slow imports
    app = QtWidgets.QApplication(sys.argv)

    # ===== Load Application Icon =====
    # Try to load the application icon from resources. If not found, use empty icon.
    icon_path = resource_path(os.path.join("assets", "nmr_icon.png"))
    if os.path.exists(icon_path):
        app_icon = QtGui.QIcon(icon_path)
        app.setWindowIcon(app_icon)
    else:
        app_icon = QtGui.QIcon()

    # ===== Parse Command-Line Arguments =====
    # Allow passing a MATLAB file path as the first argument to auto-load it
    matfile = None
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        matfile = sys.argv[1]

    # ===== Initialize Placeholder Data =====
    # Create minimal placeholder data for UI while MATLAB file is loading.
    # This ensures the UI is responsive and visible immediately.
    ppm = np.linspace(10, 0, 100)
    spectra = np.zeros((1, len(ppm)))

    # ===== Create Data Model and Theme =====
    model = BinModel(ppm)
    theme = Theme(is_light_mode=False)  # Start in dark mode

    # ===== Create UI Components =====
    nmr_ui = NMRBinningUI(model, ppm, spectra, theme=theme)
    control_panel = ControlPanelUI(model, ppm, nmr_ui, theme=theme)

    # ===== Setup Control Panel Toggle Callback =====
    # Allow NMR plot to toggle control panel visibility via a button
    def toggle_control_panel():
        """Toggle control panel visibility and update NMR UI state."""
        is_visible = control_panel.isVisible()
        control_panel.setVisible(not is_visible)
        nmr_ui.set_control_panel_visible_state(not is_visible)

    nmr_ui.set_control_panel_callback(toggle_control_panel)

    # Initialize control panel display range inputs with actual plot values
    view_range = nmr_ui.plot.getViewBox().viewRange()
    control_panel.input_ymin.setValue(view_range[1][0])
    control_panel.input_ymax.setValue(view_range[1][1])

    # ===== Setup Main Window =====
    main_window = QtWidgets.QMainWindow()
    main_window.setWindowTitle(APP_TITLE)
    if not app_icon.isNull():
        main_window.setWindowIcon(app_icon)
    main_window.setGeometry(100, 100, 1200, 600)

    # ===== Setup Window Layout =====
    # Create horizontal layout: NMR plot (left, 75%) | Control panel (right, 25%)
    central_widget = QtWidgets.QWidget()
    layout = QtWidgets.QHBoxLayout(central_widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(nmr_ui, stretch=3)
    layout.addWidget(control_panel, stretch=1)
    main_window.setCentralWidget(central_widget)

    # ===== Setup Close Event Handler =====
    # Warn user before closing if there are unsaved bin changes
    def on_window_close(event):
        """Handle window close event, checking for unsaved changes."""
        if model.unsaved_changes:
            reply = QtWidgets.QMessageBox.question(
                main_window,
                "Unsaved Changes",
                "You have unsaved bin changes. Close anyway?",
                QtWidgets.QMessageBox.StandardButton.Yes |
                QtWidgets.QMessageBox.StandardButton.No,
            )
            if reply == QtWidgets.QMessageBox.StandardButton.Yes:
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

    main_window.closeEvent = on_window_close
    main_window.show()

    # Keep strong references to background loader threads to prevent GC
    # while they are running. This prevents crashes from early thread cleanup.
    _active_loaders: list = []

    # =========================================================================
    # Data Loading Infrastructure
    # =========================================================================

    class Loader(QtCore.QThread):
        """
        Background thread for loading MATLAB spectroscopy data files.

        Uses Qt signals to communicate progress and completion with the UI
        thread, ensuring responsive UI during long-running file operations.
        """

        # Signals emitted to communicate with main thread
        progress_msg = QtCore.Signal(str)
        finished = QtCore.Signal(
            object, object, object, object, object, object, object, object
        )

        def __init__(self, path: str):
            """Initialize loader with file path."""
            super().__init__()
            self.path = path

        def run(self):
            """
            Execute data loading in background thread.

            Loads MATLAB data via import_matlab module and emits signals
            for progress updates and completion with loaded data.
            """
            self.progress_msg.emit("Opening file")
            (ppm_data, spectra_data, spectrum_names, bins, bins_old,
             has_bins_old, use_aligned, save_payload) = load_matlab_database(
                self.path,
                progress_callback=self.progress_msg.emit
            )
            self.progress_msg.emit("Finalizing")
            self.finished.emit(
                ppm_data, spectra_data, spectrum_names, bins,
                bins_old, has_bins_old, use_aligned, save_payload,
            )

    def start_load(filepath: str) -> None:
        """
        Initiate loading of a MATLAB dataset file.

        Checks for unsaved changes and displays a progress dialog while
        loading occurs in background. Applies loaded data to the model
        and UI upon completion.

        Parameters:
            filepath: Full path to MATLAB .mat file to load
        """

        # Warn if loading would discard unsaved changes
        if model.unsaved_changes:
            reply = QtWidgets.QMessageBox.question(
                main_window,
                "Unsaved Changes",
                "Loading a new dataset will discard unsaved bin changes. Continue?",
                QtWidgets.QMessageBox.StandardButton.Yes |
                QtWidgets.QMessageBox.StandardButton.No,
            )
            if reply == QtWidgets.QMessageBox.StandardButton.No:
                return

        # Show non-blocking progress dialog during load
        progress = QtWidgets.QProgressDialog(
            "Loading MATLAB data...", None, 0, 0, parent=main_window
        )
        progress.setWindowTitle("Please wait")
        progress.setWindowModality(QtCore.Qt.WindowModality.NonModal)
        progress.setCancelButton(None)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.show()

        # Create and start loader thread
        loader = Loader(filepath)
        loader.progress_msg.connect(progress.setLabelText)
        _active_loaders.append(loader)  # Prevent garbage collection during load

        def on_load_complete(ppm_data, spectra_data, spectrum_names, bins,
                            bins_old, has_bins_old, use_aligned, save_payload):
            """
            Handle completion of background data loading.

            Applies loaded data to the model and UI, allowing user to choose
            between 'bins' and 'bins_old' if both are present in the file.
            """
            # Clean up loader reference
            try:
                _active_loaders.remove(loader)
            except ValueError:
                pass

            progress.close()
            progress.deleteLater()

            def finish_load():
                """Update UI with loaded data."""
                # Update plot with new data
                nmr_ui.set_data(ppm_data, spectra_data, spectrum_names)
                control_panel.update_ppm(ppm_data)
                control_panel.set_chenomx_available()

                # Sync UI display range inputs with new data range
                new_view_range = nmr_ui.plot.getViewBox().viewRange()
                control_panel.input_ymin.setValue(new_view_range[1][0])
                control_panel.input_ymax.setValue(new_view_range[1][1])

                # Determine which bin set to load
                chosen_bins = bins
                if has_bins_old and bins_old:
                    # File has both 'bins' and 'bins_old'; ask user which to use
                    reply = QtWidgets.QMessageBox.question(
                        main_window,
                        "Import Bins",
                        "This file contains both 'bins' and 'bins_old'.\n\n"
                        "Would you like to import 'bins' (Yes)\n"
                        "or 'bins_old' (No)?",
                        QtWidgets.QMessageBox.StandardButton.Yes |
                        QtWidgets.QMessageBox.StandardButton.No,
                    )
                    if reply == QtWidgets.QMessageBox.StandardButton.No:
                        chosen_bins = bins_old

                # Apply bins to model
                if chosen_bins:
                    model.bins = [(max_ppm, min_ppm) for max_ppm, min_ppm in chosen_bins]
                    model.bins_changed.emit()
                    model.unsaved_changes = False
                else:
                    # No bins in file; create examples to get user started
                    create_example_bins(model, ppm_data)

                model.set_loaded_mat_payload(filepath, save_payload)
                nmr_ui.set_synthetic_mode(False)
                control_panel._update_save_button()
                QtWidgets.QApplication.processEvents()

            # Execute UI updates on main thread
            QtCore.QTimer.singleShot(0, finish_load)

        loader.finished.connect(on_load_complete)
        loader.start()

    # Connect load button to loading function
    control_panel.set_reload_callback(start_load)

    # ===== Load Initial Dataset or Create Sample Data =====
    if matfile:
        # Auto-load file from command line argument
        control_panel.set_current_file(matfile)
        start_load(matfile)
    else:
        # Generate and load synthetic data for demonstration
        def make_sample_data() -> None:
            """
            Generate synthetic spectroscopy data for demonstration.

            Creates multiple spectra with Gaussian peaks at various positions
            and intensities, plus realistic noise.
            """
            # Create PPM axis with higher resolution for better visuals
            ppm_data = np.linspace(10, 0, 16000)
            spectra_data = []

            # Define peak patterns for different spectra
            peak_patterns = [
                [(3.0, 30), (6.5, 40), (1.2, 50)],
                [(2.5, 25), (7.0, 35), (4.5, 45)],
                [(1.8, 20), (3.2, 28), (5.5, 38), (8.2, 42)],
                [(2.2, 32), (5.8, 42), (0.8, 48)],
                [(4.0, 15), (7.5, 60), (2.0, 35)],
            ]

            # Generate each spectrum
            for i, peaks in enumerate(peak_patterns):
                spec = np.zeros_like(ppm_data)
                # Add Gaussian peaks
                for center, width in peaks:
                    spec += np.exp(-(ppm_data - center) ** 2 * width)
                # Vary intensity across spectra
                intensity_factor = 0.8 + 0.4 * np.sin(i * np.pi / 2)
                spec *= intensity_factor
                # Add realistic noise
                noise = np.random.normal(0, 0.02, len(ppm_data))
                spectra_data.append(spec + noise)

            spectra_data = np.array(spectra_data)

            # Update UI with sample data
            nmr_ui.set_data(ppm_data, spectra_data)
            nmr_ui.set_synthetic_mode(True)  # Show synthetic data indicator
            control_panel.set_chenomx_available()
            control_panel.update_ppm(ppm_data)
            model.set_loaded_mat_payload(None, None)

            # Add example bins
            create_example_bins(model, ppm_data)

            # Initialize display range controls
            view_range = nmr_ui.plot.getViewBox().viewRange()
            control_panel.input_ymin.setValue(view_range[1][0])
            control_panel.input_ymax.setValue(view_range[1][1])

        # Execute sample data generation on next event loop iteration
        # This allows the window to appear before the CPU-intensive work
        QtCore.QTimer.singleShot(0, make_sample_data)

    # ===== Start Event Loop =====
    # Run the application and block until user closes the window
    app.exec()


if __name__ == "__main__":
    main()
