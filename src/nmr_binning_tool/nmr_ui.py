# Copyright (c) 2026 Your Name
# Licensed under the MIT License. See LICENSE file in the project root.

"""
NMR plot UI: the spectrum plot, bin overlay and editing, and the side lists.

Main classes:
    NMRBinningUI        -- the embeddable widget; owns the plot and side lists
    BinOverlayItem      -- draws every bin as one graphics item
    BinViewBox          -- ViewBox that handles bin creation, editing, and selection
    SpectrumListWidget  -- spectrum checkboxes with search, selection, and isolate
    BinListWidget       -- sorted bin list with search and jump-to-bin

Coordinates: the model stores bins in true ppm. When the Chenomx adjustment is on,
the plot shows everything shifted by ``chenomx_offset``. Every conversion between
the two spaces is marked with "model space" or "display space" in the comments.
"""
import colorsys

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtWidgets, QtCore, QtGui

from nmr_binning_tool.theme import Theme


def _rgba_background_css(color):
    """Return a Qt stylesheet fragment setting ``color`` as an RGBA background."""
    return (f"background-color: rgba({color.red()}, {color.green()}, "
            f"{color.blue()}, {color.alpha()});")


class _ResizeHandle(QtWidgets.QSplitterHandle):
    """Splitter handle with explicit hover highlight and resize cursor."""

    def __init__(self, orientation, parent, theme=None):
        super().__init__(orientation, parent)
        self.theme = theme if theme is not None else Theme()
        self._hover = False
        self.setMouseTracking(True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.SizeHorCursor))

    def enterEvent(self, event):
        self._hover = True
        # The plot code uses global override cursors; clear any stale one and
        # force resize cursor while the splitter handle is hovered.
        while QtWidgets.QApplication.overrideCursor() is not None:
            QtWidgets.QApplication.restoreOverrideCursor()
        QtWidgets.QApplication.setOverrideCursor(
            QtGui.QCursor(QtCore.Qt.CursorShape.SizeHorCursor)
        )
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        # Release the forced resize cursor when leaving the handle.
        while QtWidgets.QApplication.overrideCursor() is not None:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        # Paint a vertical tick line; brighten it when hovered.
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, False)

        if self._hover:
            painter.fillRect(self.rect(), self.theme.splitter_hover_bg)
            pen = QtGui.QPen(self.theme.splitter_hover_pen, 4)
        else:
            pen = QtGui.QPen(self.theme.splitter_normal_pen, 2)

        x = self.rect().center().x()
        painter.setPen(pen)
        painter.drawLine(x, 0, x, self.rect().height())

        painter.end()


class _PlotListsSplitter(QtWidgets.QSplitter):
    """Splitter that uses the custom resize handle above."""

    def __init__(self, orientation, theme=None, parent=None):
        super().__init__(orientation, parent)
        self.theme = theme if theme is not None else Theme()

    def createHandle(self):
        return _ResizeHandle(self.orientation(), self, self.theme)


# ---------------------------------------------------------------------------
# Batch bin renderer
# ---------------------------------------------------------------------------

class BinOverlayItem(pg.GraphicsObject):
    """Batch-renders all NMR bin regions in a single :meth:`paint` pass.

    One ``LinearRegionItem`` per bin would create three Qt graphics items each
    (a rect plus two ``InfiniteLine`` objects), and every ``InfiniteLine``
    repaints independently on each pan/zoom frame, so render cost grows with
    the number of bins. This class draws the whole bin layer as one item, so
    cost stays constant regardless of bin count.

    Bins are drawn as semi-transparent filled rectangles with thin vertical
    edge lines. Hover, selection, and drag states each use a distinct colour.
    """

    def __init__(self, theme=None):
        super().__init__()
        self.theme = theme if theme is not None else Theme()
        # Normalised (left_ppm, right_ppm) pairs, always left < right.
        self._bins: list = []
        # Model indices for the hovered, selected, and dragged bins (or None).
        self._highlighted = None
        self._selected = None
        self._dragged = None
        self._build_style()

    def _build_style(self):
        """Create the brushes and pens from ``self.theme``.

        Built once so ``paint()`` does no allocation. Called again by
        :meth:`set_theme` when the colours change.
        """
        self._fill_brush      = QtGui.QBrush(self.theme.bin_fill)
        self._highlight_brush = QtGui.QBrush(self.theme.bin_highlight)
        self._selected_brush  = QtGui.QBrush(self.theme.bin_selected)
        self._drag_brush      = QtGui.QBrush(self.theme.bin_drag)
        # Cosmetic pens keep the edge lines 1 px wide at any zoom level.
        self._edge_pen        = QtGui.QPen(self.theme.bin_edge, 0)
        self._edge_pen.setCosmetic(True)
        self._sel_edge_pen    = QtGui.QPen(self.theme.bin_selected_edge, 0)
        self._sel_edge_pen.setCosmetic(True)
        self._no_pen          = QtCore.Qt.PenStyle.NoPen
        self._no_brush        = QtCore.Qt.BrushStyle.NoBrush

    def set_theme(self, theme):
        """Switch to ``theme``, rebuild the styles, and repaint."""
        self.theme = theme
        self._build_style()
        self._force_repaint()

    # ------------------------------------------------------------------ data

    def _force_repaint(self):
        """Request an immediate scene/view refresh for this overlay item.

        With the OpenGL-backed plot, a plain ``update()`` can wait until the next
        incidental expose event (for example, moving the window). Refreshing the
        scene and every view keeps selection and show/hide feedback in sync with
        the click that triggered it.
        """
        self.update()
        scene = self.scene()
        if scene is not None:
            scene.update()
            for view in scene.views():
                view.viewport().update()

    def set_bins(self, bins):
        """Replace the full bin list and schedule a repaint.

        Parameters
        ----------
        bins : iterable of (float, float)
            Bin boundaries in any order; normalised to (left, right) with
            ``left < right`` internally.
        """
        self.prepareGeometryChange()
        self._bins = [(min(a, b), max(a, b)) for a, b in bins]
        self._force_repaint()

    def set_highlighted(self, idx):
        """Set the hover-highlight bin (pass ``None`` to clear)."""
        if self._highlighted != idx:
            self._highlighted = idx
            self._force_repaint()

    def set_selected(self, idx):
        """Set the selected bin (pass ``None`` to clear selection)."""
        if self._selected != idx:
            self._selected = idx
            self._force_repaint()

    def set_dragged(self, idx):
        """Mark bin *idx* as actively being dragged (pass ``None`` to clear)."""
        if self._dragged != idx:
            self._dragged = idx
            self._force_repaint()

    # ----------------------------------------------------------- pyqtgraph API

    def boundingRect(self):
        """Enormous rect so the item is never viewport-clipped."""
        return QtCore.QRectF(-1e15, -1e15, 2e15, 2e15)

    def paint(self, painter, option, widget=None):
        """Draw every bin in a single painter pass.

        Bins are drawn as full-height strips spanning the parent ViewBox's
        visible y-range, so they cover the whole plot at any zoom level. The
        brushes and pens come from :meth:`_build_style` so nothing is allocated
        here.
        """
        if not self._bins:
            return

        vb = self.getViewBox()
        if vb is None:
            return

        # Current visible y extent — bins are drawn as full-height strips.
        _, (y0, y1) = vb.viewRange()
        y_min    = min(y0, y1)
        y_height = abs(y1 - y0)
        if y_height <= 0:
            return

        # --- pass 1: filled interiors (no pen overhead) ---
        # Priority: dragged > selected > hovered > normal
        painter.setPen(self._no_pen)
        for i, (left, right) in enumerate(self._bins):
            if i == self._dragged:
                painter.setBrush(self._drag_brush)
            elif i == self._selected:
                painter.setBrush(self._selected_brush)
            elif i == self._highlighted:
                painter.setBrush(self._highlight_brush)
            else:
                painter.setBrush(self._fill_brush)
            painter.drawRect(QtCore.QRectF(left, y_min, right - left, y_height))

        # --- pass 2: edge lines (no fill overhead) ---
        # Selected and dragged bins get a brighter edge pen.
        painter.setBrush(self._no_brush)
        for i, (left, right) in enumerate(self._bins):
            pen = (self._sel_edge_pen
                   if (i == self._selected or i == self._dragged)
                   else self._edge_pen)
            painter.setPen(pen)
            painter.drawLine(QtCore.QLineF(left,  y_min, left,  y_min + y_height))
            painter.drawLine(QtCore.QLineF(right, y_min, right, y_min + y_height))


# ---------------------------------------------------------------------------
# Custom ViewBox
# ---------------------------------------------------------------------------

class BinViewBox(pg.ViewBox):
    """Custom ViewBox that handles bin creation and bin-edge editing.

    Three distinct mouse interactions are supported:

    1. **Shift + drag** — draw a new bin over the dragged range.
    2. **Ctrl + drag/click** — rectangular spectrum selection, or single-click
       to delete the bin under the cursor.
    3. **Plain drag on an existing bin** — move an edge ('left'/'right') or
       translate the whole bin body.  Detected in :meth:`mousePressEvent`
       and committed with overlap-resolution in :meth:`mouseReleaseEvent`.
    """

    def __init__(self, nmr_ui):
        super().__init__()
        self.nmr_ui = nmr_ui

        # --- state for Shift+drag (new bin creation) ---
        self.dragging    = False
        self.drag_start  = None
        self.temp_region = None

        # --- state for Ctrl+drag (spectrum selection rectangle) ---
        self.ctrl_selecting = False
        self.ctrl_start     = None
        self.selection_rect = None

        # --- state for plain-drag (edit existing bin) ---
        self.bin_dragging          = False   # True while a bin drag is active
        self.bin_drag_idx          = None    # model index of the dragged bin
        self.bin_drag_edge         = None    # 'left', 'right', or 'body'
        self.bin_drag_left_offset  = 0.0    # body drag: cursor_x - bin.left
        self.bin_drag_right_offset = 0.0    # body drag: bin.right - cursor_x
        self.pre_drag_state        = None   # model snapshot for undo

    # --------------------------------------------------------- edge detection

    def _edge_threshold(self):
        """Return the bin-edge hit radius in data coordinates (≈5 display px)."""
        vb_width_px  = max(self.width(), 1)
        x0, x1       = self.viewRange()[0]
        data_per_px  = abs(x1 - x0) / vb_width_px
        return data_per_px * 5

    def _bin_hit_at(self, x, allowed_indices=None):
        """Find which bin part is under cursor *x*.

        Parameters
        ----------
        x : float
            Cursor x-position in *display* (possibly Chenomx-shifted) coordinates.
        allowed_indices : iterable[int] | None
            Optional subset of model indices to consider.  When provided, only
            those bins can steal the click/drag interaction.

        Returns ``(index, 'left' | 'right' | 'body')`` or ``(None, None)``
        when the cursor is not close enough to any candidate bin to steal the
        event.  Edge detection takes priority over body detection.
        """
        # Convert display coordinate to model coordinate by stripping the
        # Chenomx visual offset so we compare against unshifted model bins.
        x_m = x - self.nmr_ui.chenomx_offset
        threshold = self._edge_threshold()
        if allowed_indices is None:
            candidates = range(len(self.nmr_ui.model.bins))
        else:
            candidates = allowed_indices

        for idx in candidates:
            if idx is None or idx < 0 or idx >= len(self.nmr_ui.model.bins):
                continue
            start, stop = self.nmr_ui.model.bins[idx]
            left, right = min(start, stop), max(start, stop)
            if abs(x_m - left) < threshold:
                return idx, 'left'
            if abs(x_m - right) < threshold:
                return idx, 'right'
            if left < x_m < right:
                return idx, 'body'
        return None, None

    # --------------------------------------------------------- event handlers

    def mousePressEvent(self, ev):
        """Route press events to the appropriate interaction handler."""

        # Shift + click → begin drawing a new bin (only when editing is enabled).
        if (ev.modifiers() == QtCore.Qt.KeyboardModifier.ShiftModifier
                and self.nmr_ui.edit_bins_enabled):
            pos             = self.mapSceneToView(ev.scenePos())
            self.dragging   = True
            self.drag_start = pos.x()
            self.temp_region = pg.LinearRegionItem(
                values=(self.drag_start, self.drag_start),
                movable=False,
                brush=self.nmr_ui.theme.temp_region_brush,
            )
            self.nmr_ui.plot.addItem(self.temp_region)
            ev.accept()
            return

        # Ctrl + click → begin rectangular spectrum selection.
        # (Point-click deletion is gated on edit mode inside mouseReleaseEvent.)
        if ev.modifiers() == QtCore.Qt.KeyboardModifier.ControlModifier:
            pos                 = self.mapSceneToView(ev.scenePos())
            self.ctrl_selecting = True
            self.ctrl_start     = pos
            self.selection_rect = QtWidgets.QGraphicsRectItem()
            self.selection_rect.setPen(pg.mkPen(self.nmr_ui.theme.selection_rect_pen, width=2))
            self.selection_rect.setBrush(pg.mkBrush(self.nmr_ui.theme.selection_rect_brush))
            self.selection_rect.setZValue(1000)
            self.nmr_ui.plot.addItem(self.selection_rect)
            ev.accept()
            return

        # No modifier → bin selection (always) and drag-editing (when enabled).
        if (ev.modifiers() == QtCore.Qt.KeyboardModifier.NoModifier
                and self.nmr_ui.show_bins):
            pos = self.mapSceneToView(ev.scenePos())
            x   = pos.x()
            # Model-space coordinate strips the Chenomx visual offset.
            x_m = x - self.nmr_ui.chenomx_offset

            selected_idx = self.nmr_ui.selected_bin_idx
            if selected_idx is not None:
                # Check if the currently-selected bin was hit.
                idx, part = self._bin_hit_at(x, allowed_indices=[selected_idx])
                if idx is not None:
                    # The currently-selected bin was clicked (border or body).
                    # Start a drag only when editing is enabled; otherwise keep
                    # the selection but do nothing else.
                    if self.nmr_ui.edit_bins_enabled:
                        self.pre_drag_state = self.nmr_ui.model.get_state()
                        start, stop = self.nmr_ui.model.bins[idx]
                        left, right = min(start, stop), max(start, stop)
                        self.bin_dragging          = True
                        self.bin_drag_idx          = idx
                        self.bin_drag_edge         = part
                        self.bin_drag_left_offset  = x_m - left
                        self.bin_drag_right_offset = right - x_m
                        self.nmr_ui.bin_overlay.set_dragged(idx)
                    ev.accept()
                    return

                # Check if a *different* bin was clicked → switch selection.
                any_idx, _ = self._bin_hit_at(x)
                if any_idx is not None:
                    self.nmr_ui.select_bin(any_idx)
                    ev.accept()
                    return

                # Clicked empty space → deselect.
                self.nmr_ui.deselect_bin()
                ev.accept()
                return

            idx, part = self._bin_hit_at(x)
            if idx is not None:
                # No current selection: first click selects the target bin.
                self.nmr_ui.select_bin(idx)
                ev.accept()
                return

        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        """Handle movement for all three interaction modes."""

        # Shift+drag: update the ghost preview region.
        if self.dragging:
            pos = self.mapSceneToView(ev.scenePos())
            self.temp_region.setRegion((self.drag_start, pos.x()))
            ev.accept()
            return

        # Ctrl+drag: resize the selection rectangle.
        if self.ctrl_selecting and self.selection_rect is not None:
            pos    = self.mapSceneToView(ev.scenePos())
            x0, y0 = self.ctrl_start.x(), self.ctrl_start.y()
            x1, y1 = pos.x(), pos.y()
            self.selection_rect.setPos(min(x0, x1), min(y0, y1))
            self.selection_rect.setRect(0, 0, abs(x1 - x0), abs(y1 - y0))
            ev.accept()
            return

        # Bin drag: move an edge or the whole body in real time.
        if self.bin_dragging:
            pos = self.mapSceneToView(ev.scenePos())
            # Strip the Chenomx visual offset so drag operates in model space.
            x_m = pos.x() - self.nmr_ui.chenomx_offset
            self.nmr_ui._update_bin_drag(
                self.bin_drag_idx,
                self.bin_drag_edge,
                x_m,
                self.bin_drag_left_offset,
                self.bin_drag_right_offset,
            )
            ev.accept()
            return

        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        """Finalise the active interaction on button release."""

        # Shift+drag: commit the new bin (subtract Chenomx offset so the stored
        # value is in true ppm, not visual-display ppm).
        if self.dragging:
            start, stop = self.temp_region.getRegion()
            self.nmr_ui.plot.removeItem(self.temp_region)
            self.dragging = False
            left  = min(start, stop)
            right = max(start, stop)
            if abs(left - right) > 1e-5:
                offset = self.nmr_ui.chenomx_offset
                self.nmr_ui.model.add_bin(right - offset, left - offset)
            ev.accept()
            return

        # Ctrl+drag/click: finalise selection or delete bin.
        if self.ctrl_selecting:
            self.ctrl_selecting = False
            if self.selection_rect is not None:
                self.nmr_ui.plot.removeItem(self.selection_rect)
                self.selection_rect = None
            end_pos   = self.mapSceneToView(ev.scenePos())
            start_pos = self.ctrl_start
            self.ctrl_start = None
            dx = abs(end_pos.x() - start_pos.x())
            dy = abs(end_pos.y() - start_pos.y())
            if dx < 0.1 and dy < 0.1:
                # Point click: delete the bin under the cursor (edit mode only).
                if self.nmr_ui.edit_bins_enabled:
                    x_m = end_pos.x() - self.nmr_ui.chenomx_offset
                    deleted = self.nmr_ui.model.delete_bin_at(x_m)
                    if deleted:
                        self.nmr_ui.bin_overlay.set_highlighted(None)
                    else:
                        self.nmr_ui.clear_spectrum_selection()
                else:
                    self.nmr_ui.clear_spectrum_selection()
            else:
                x0, x1 = sorted((start_pos.x(), end_pos.x()))
                y0, y1 = sorted((start_pos.y(), end_pos.y()))
                self.nmr_ui.select_spectra_in_rect(x0, x1, y0, y1)
            ev.accept()
            return

        # Bin drag: resolve overlaps and commit to model.
        if self.bin_dragging:
            self.bin_dragging = False
            self.nmr_ui.bin_overlay.set_dragged(None)
            self.nmr_ui._finish_bin_drag(
                self.bin_drag_idx,
                self.pre_drag_state,
            )
            self.bin_drag_idx   = None
            self.bin_drag_edge  = None
            self.pre_drag_state = None
            ev.accept()
            return

        super().mouseReleaseEvent(ev)


class SpectrumListWidget(QtWidgets.QWidget):
    """Side-panel list of spectra with per-spectrum visibility checkboxes.

    Supports a name search box, click-to-select (which dims the other spectra
    on the plot), and a right-click "Isolate" action that shows a single
    spectrum. The row order follows the selection: selected rows (or the
    isolated row) float to the top.
    """

    def __init__(self, nmr_ui):
        super().__init__()
        self.nmr_ui = nmr_ui
        self.selected_spectra = set()
        self._isolated_index = None   # spectrum index when isolated, else None

        # Create layout
        layout = QtWidgets.QVBoxLayout()
        layout.setContentsMargins(5, 5, 5, 5)

        # Title
        title = QtWidgets.QLabel("Spectra (Ctrl+Click+Drag)")
        title.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(title)

        # Search box
        self.search_box = QtWidgets.QLineEdit()
        self.search_box.setPlaceholderText("Search spectra...")
        self.search_box.textChanged.connect(self.filter_spectra)
        layout.addWidget(self.search_box)

        # Scrollable area for spectra list
        scroll_area = QtWidgets.QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        # Container for the spectrum rows; the scroll area scrolls it.
        spectra_container = QtWidgets.QWidget()
        self.spectra_layout = QtWidgets.QVBoxLayout(spectra_container)
        self.spectra_layout.setContentsMargins(0, 0, 0, 0)

        scroll_area.setWidget(spectra_container)
        layout.addWidget(scroll_area)

        # Create items for each spectrum
        self.spectra_items = []  # Each entry: (item_widget, label_widget, checkbox_widget, spectrum_index)
        for i in range(len(nmr_ui.spectra)):
            item_widget, label, checkbox = self._make_spectrum_item(i)
            self.spectra_items.append((item_widget, label, checkbox, i))
            self.spectra_layout.addWidget(item_widget)

        self.spectra_layout.addStretch()
        self.setLayout(layout)

        # Fill available horizontal space in the side panel.
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                   QtWidgets.QSizePolicy.Policy.Preferred)

    def _make_spectrum_item(self, spectrum_index):
        """Create a single item row for a spectrum."""
        item_widget = QtWidgets.QWidget()
        item_layout = QtWidgets.QHBoxLayout(item_widget)
        item_layout.setContentsMargins(0, 0, 0, 0)

        color_label = QtWidgets.QLabel()
        color_label.setFixedSize(16, 16)
        color = self.nmr_ui.spectrum_colors[spectrum_index % len(self.nmr_ui.spectrum_colors)]
        color_label.setStyleSheet(f"background-color: rgb{color[:3]}; border: 1px solid black;")

        checkbox = QtWidgets.QCheckBox()
        checkbox.setChecked(True)
        checkbox.stateChanged.connect(lambda _: self.nmr_ui.set_spectrum_visibility(spectrum_index, checkbox.isChecked()))

        label_text = self.nmr_ui.spectrum_names[spectrum_index]
        name_label = QtWidgets.QLabel(label_text)
        name_label.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        name_label.mousePressEvent = lambda event, idx=spectrum_index: (
            self._on_spectrum_clicked(idx)
            if event.button() == QtCore.Qt.MouseButton.LeftButton else None
        )

        item_layout.addWidget(color_label)
        item_layout.addWidget(checkbox)
        item_layout.addWidget(name_label)
        item_layout.addStretch()

        # Right-click context menu for isolate / un-isolate.
        item_widget.setContextMenuPolicy(
            QtCore.Qt.ContextMenuPolicy.CustomContextMenu
        )
        item_widget.customContextMenuRequested.connect(
            lambda pos, idx=spectrum_index, w=item_widget:
                self._show_context_menu(idx, w, pos)
        )

        return item_widget, name_label, checkbox

    def _on_spectrum_clicked(self, spectrum_index):
        """Handle clicking a spectrum label (single selection)."""
        if spectrum_index in self.selected_spectra:
            self.clear_selection()
        else:
            self.select_spectra({spectrum_index})

    def _show_context_menu(self, spectrum_index, item_widget, pos):
        """Show right-click context menu for a spectrum item."""
        menu = QtWidgets.QMenu()
        if self._isolated_index == spectrum_index:
            action = menu.addAction("Un-isolate")
            action.triggered.connect(self._un_isolate)
        else:
            action = menu.addAction("Isolate")
            action.triggered.connect(
                lambda checked=False, idx=spectrum_index: self._isolate(idx)
            )
        menu.exec(item_widget.mapToGlobal(pos))

    def _isolate(self, spectrum_index):
        """Show only *spectrum_index*; hide all other spectra."""
        self._isolated_index = spectrum_index
        for item_widget, label, checkbox, idx in self.spectra_items:
            vis = (idx == spectrum_index)
            checkbox.blockSignals(True)
            checkbox.setChecked(vis)
            checkbox.blockSignals(False)
            if 0 <= idx < len(self.nmr_ui.spectrum_visible):
                self.nmr_ui.spectrum_visible[idx] = vis
        self.nmr_ui.redraw_spectra()
        self._apply_selection()   # pin isolated item to top

    def _un_isolate(self):
        """Restore all spectra to visible."""
        self._isolated_index = None
        for item_widget, label, checkbox, idx in self.spectra_items:
            checkbox.blockSignals(True)
            checkbox.setChecked(True)
            checkbox.blockSignals(False)
            if 0 <= idx < len(self.nmr_ui.spectrum_visible):
                self.nmr_ui.spectrum_visible[idx] = True
        self.nmr_ui.redraw_spectra()
        self._apply_selection()   # restore normal order and highlighting

    def filter_spectra(self, text):
        """Filter spectra based on search text."""
        text = text.lower()
        for item_widget, label, _, _ in self.spectra_items:
            name = label.text()
            visible = text in name.lower() if text else True
            item_widget.setVisible(visible)

    def select_spectra(self, indices):
        """Select (highlight) the given spectra indices."""
        self.selected_spectra = set(indices)
        self._apply_selection()

    def clear_selection(self):
        """Clear any selected spectra."""
        self.selected_spectra.clear()
        self._apply_selection()

    def _apply_selection(self):
        """Reorder the rows, restyle them, and push the selection to the plot.

        The isolated spectrum (if any) is pinned to the top. Otherwise selected
        rows float above unselected ones. Widgets are re-parented rather than
        recreated, which keeps this cheap.
        """
        if self._isolated_index is not None:
            isolated      = [item for item in self.spectra_items if item[3] == self._isolated_index]
            rest          = [item for item in self.spectra_items if item[3] != self._isolated_index]
            display_order = isolated + rest
        else:
            selected      = [item for item in self.spectra_items if item[3] in self.selected_spectra]
            unselected    = [item for item in self.spectra_items if item[3] not in self.selected_spectra]
            display_order = selected + unselected

        # Detach every row first, then re-add them in the new order.
        while self.spectra_layout.count():
            item = self.spectra_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)

        for item_widget, _, _, _ in display_order:
            self.spectra_layout.addWidget(item_widget)

        self.spectra_layout.addStretch()

        theme = self.nmr_ui.theme
        for item_widget, _, _, idx in self.spectra_items:
            if self._isolated_index is not None:
                if idx == self._isolated_index:
                    item_widget.setStyleSheet(_rgba_background_css(theme.list_isolated))
                else:
                    item_widget.setStyleSheet(_rgba_background_css(theme.list_bg))
            elif idx in self.selected_spectra:
                item_widget.setStyleSheet(_rgba_background_css(theme.list_selected))
            else:
                item_widget.setStyleSheet("")

        # The plot reads its selection from nmr_ui, so sync it before restyling curves.
        self.nmr_ui.selected_spectra = self.selected_spectra.copy()
        self.nmr_ui._apply_spectrum_selection()


class BinListWidget(QtWidgets.QWidget):
    """Sorted list of bins with a name search box and click-to-jump rows.

    Bins are listed from high ppm to low, and rows are numbered by that sorted
    position. Each row keeps a mapping back to the bin's model index, so
    selection and highlighting still work after the list is re-sorted.
    """

    def __init__(self, nmr_ui):
        super().__init__()
        self.nmr_ui = nmr_ui
        
        # Create layout
        layout = QtWidgets.QVBoxLayout()
        layout.setContentsMargins(5, 5, 5, 5)
        
        # Title
        title = QtWidgets.QLabel("Bins")
        title.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(title)
        
        # Search box
        self.search_box = QtWidgets.QLineEdit()
        self.search_box.setPlaceholderText("Search bins...")
        self.search_box.textChanged.connect(self.filter_bins)
        layout.addWidget(self.search_box)
        
        # Scrollable area for bins list
        scroll_area = QtWidgets.QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area = scroll_area  # remember for highlight scrolling
        
        # Container for the bin rows; the scroll area scrolls it.
        bins_container = QtWidgets.QWidget()
        self.bins_layout = QtWidgets.QVBoxLayout(bins_container)
        self.bins_layout.setContentsMargins(0, 0, 0, 0)

        scroll_area.setWidget(bins_container)
        layout.addWidget(scroll_area)

        # Each entry is (item_widget, label_widget, orig_bin_index)
        self.bin_items = []
        self._sorted_to_orig = []  # position -> original index

        self._orig_to_sorted = {}  # original index -> position
        
        self.setLayout(layout)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                   QtWidgets.QSizePolicy.Policy.Preferred)

    def highlight_bin(self, bin_index):
        """Highlight the row at sorted position ``bin_index`` and scroll it into view.

        Passing ``None`` clears any previous highlight.
        """
        for i, (item_widget, _, _) in enumerate(self.bin_items):
            if i == bin_index:
                item_widget.setStyleSheet(_rgba_background_css(self.nmr_ui.theme.list_bin_highlight))
                self.scroll_area.ensureWidgetVisible(item_widget)
            else:
                item_widget.setStyleSheet("")

    def _make_bin_item(self):
        """Create an empty row widget; :meth:`_update_bin_item` fills it in."""
        item_widget = QtWidgets.QWidget()
        item_layout = QtWidgets.QHBoxLayout(item_widget)
        item_layout.setContentsMargins(0, 0, 0, 0)

        label = QtWidgets.QLabel()
        label.setStyleSheet("font-size: 12px;")
        item_layout.addWidget(label)
        item_layout.addStretch()

        item_widget.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        return item_widget, label

    def _update_bin_item(self, item_widget, label, sorted_pos, start, stop):
        """Refresh a row's text and click target for its current sorted position.

        The label is shown in display space (the stored ppm plus the Chenomx
        offset). The click handler captures ``sorted_pos`` so it always jumps to
        the row's current place in the list.
        """
        bin_name = f"Bin {sorted_pos + 1}"
        offset = self.nmr_ui.chenomx_offset
        d_start = start + offset
        d_stop  = stop  + offset
        ppm_range = f"{max(d_start, d_stop):.3f}-{min(d_start, d_stop):.3f} ppm"
        label.setText(f"{bin_name}\n{ppm_range}")

        item_widget.mousePressEvent = lambda event, pos=sorted_pos: self.jump_to_bin(pos)

    def update_bins_list(self):
        """Update the bins list when model changes."""
        # Sort bins by ppm position (left edge)
        sorted_bins = sorted(enumerate(self.nmr_ui.model.bins),
                           key=lambda x: max(x[1][0], x[1][1]), reverse=True)

        new_sorted_to_orig = [orig_idx for orig_idx, _ in sorted_bins]
        new_orig_to_sorted = {orig_idx: pos for pos, orig_idx in enumerate(new_sorted_to_orig)}

        # Build a quick lookup for any widgets we already have, so we can reuse them.
        existing_by_orig = {orig_idx: (widget, label) for widget, label, orig_idx in self.bin_items}

        # Fast path: if bins were only appended, just add the new widget.
        old_orig_order = [orig_idx for _, _, orig_idx in self.bin_items]
        if (len(new_sorted_to_orig) == len(old_orig_order) + 1
                and new_sorted_to_orig[: len(old_orig_order)] == old_orig_order):
            sorted_pos = len(old_orig_order)
            orig_idx = new_sorted_to_orig[-1]
            start, stop = self.nmr_ui.model.bins[orig_idx]
            item_widget, label = self._make_bin_item()
            self._update_bin_item(item_widget, label, sorted_pos, start, stop)

            self.bin_items.append((item_widget, label, orig_idx))
            self.bins_layout.insertWidget(self.bins_layout.count() - 1, item_widget)

            self._sorted_to_orig = new_sorted_to_orig
            self._orig_to_sorted = new_orig_to_sorted
            return

        # Otherwise rebuild list (reusing widgets where possible)
        new_items = []
        for sorted_pos, (orig_idx, (start, stop)) in enumerate(sorted_bins):
            if orig_idx in existing_by_orig:
                item_widget, label = existing_by_orig[orig_idx]
            else:
                item_widget, label = self._make_bin_item()

            self._update_bin_item(item_widget, label, sorted_pos, start, stop)
            new_items.append((item_widget, label, orig_idx))

        self.bin_items = new_items

        # Rebuild layout ordering (fast, does not recreate widgets)
        # Remove all items from layout while keeping widgets alive.
        while self.bins_layout.count():
            item = self.bins_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)

        for item_widget, _, _ in self.bin_items:
            self.bins_layout.addWidget(item_widget)

        self.bins_layout.addStretch()

        self._sorted_to_orig = new_sorted_to_orig
        self._orig_to_sorted = new_orig_to_sorted

    def filter_bins(self, text):
        """Filter bins based on search text."""
        text = text.lower()
        for item_widget, label, _ in self.bin_items:
            name = label.text()
            visible = text in name.lower() if text else True
            item_widget.setVisible(visible)

    def jump_to_bin(self, sorted_pos):
        """Pan to a specific bin and select it.

        Parameters
        ----------
        sorted_pos : int
            Position in the *sorted* list.  Converted to the original model
            index before adjusting the view.
        """
        if sorted_pos < 0 or sorted_pos >= len(self._sorted_to_orig):
            return
        orig_idx = self._sorted_to_orig[sorted_pos]
        if 0 <= orig_idx < len(self.nmr_ui.model.bins):
            start, stop = self.nmr_ui.model.bins[orig_idx]
            center       = (start + stop) / 2.0
            width        = abs(start - stop)

            # Show the bin with 3× its own width as context, clamped to the
            # full spectrum range so we never pan outside the data.
            full_ppm     = (self.nmr_ui.ppm_orig
                            if hasattr(self.nmr_ui, 'ppm_orig')
                            else self.nmr_ui.ppm)
            display_width = width * 3
            left_bound    = max(center - display_width / 2, full_ppm.min())
            right_bound   = min(center + display_width / 2, full_ppm.max())

            # Shift view bounds to display (Chenomx-adjusted) coordinates.
            offset = self.nmr_ui.chenomx_offset
            self.nmr_ui.plot.setXRange(
                left_bound + offset, right_bound + offset, padding=0.1
            )

            # Select the bin so the user can immediately drag it after jumping.
            self.nmr_ui.select_bin(orig_idx)


class NMRBinningUI(QtWidgets.QWidget):
    """Embeddable NMR plot with bin overlay, spectrum curves, and side lists.

    The widget owns the plot (``self.plot``) and its ViewBox (``self.viewbox``),
    the side panel with spectrum and bin lists, and the bin state that is
    mirrored from ``self.model``. Mouse and keyboard handling for the plot is
    wired up at the end of ``__init__``.

    Spectra are drawn at decimated resolution. Each pan or zoom redraws only the
    visible slice (see :meth:`_update_visible_data`), so the curves stay light
    even for very large spectra.
    """

    # Emitted whenever bin visibility is toggled (from keyboard shortcut *or*
    # from the control-panel checkbox) so connected UI elements stay in sync.
    bins_visibility_changed = QtCore.pyqtSignal(bool)

    def __init__(self, model, ppm, spectra, zoom_out_reduction=False, zoom_out_threshold=0.8, pixel_resolution=False, spectrum_names=None, theme=None):
        super().__init__()
        self.theme = theme if theme is not None else Theme()
        self.model = model
        self.spectrum_names = self._normalize_spectrum_names(spectrum_names, len(spectra))
        # Zoom-out pre-reduction was on in v1.2. It is off now because dynamic
        # resolution already thins the visible slice to about one point per
        # pixel, so the pre-reduction did no visible work. Set True to restore it.
        self.enable_zoom_out_reduction = bool(zoom_out_reduction)
        # Fraction of total x-range visible before zoom-out reduction fires.
        self.zoom_out_threshold = float(np.clip(zoom_out_threshold, 0.0, 1.0))
        # When True, curves are decimated to N data points per display pixel.
        self.enable_pixel_resolution = bool(pixel_resolution)
        # Multiplier applied to the per-pixel target (default 1 pt/px).
        self.pixel_resolution_factor = 1.0

        # Spectrum visibility control
        self.spectrum_curves  = []
        self.spectrum_visible = [True] * len(spectra)

        # Per-spectrum colours generated from HSV space for maximum contrast.
        self.spectrum_colors = self.generate_spectrum_colors(len(spectra))

        # Bin state. The bin layer itself is drawn by the single BinOverlayItem.
        self.show_bins        = True
        self.selected_bin_idx = None   # model index of the selected bin, or None

        # Spectrum selection state (populated by Ctrl+drag in the viewbox).
        self.selected_spectra = set()

        # Bin editing: disabled by default; the control-panel checkbox enables it.
        self.edit_bins_enabled = False
        # Chenomx visual offset (ppm): 0.0 = off, -0.016 = Chenomx mode.
        self.chenomx_offset = 0.0
        # Background spectrum opacity (0-255): used for non-selected curves.
        self.background_spectrum_opacity = 150

        # Stored ascending in ppm; the plot is inverted again with invertX.
        self.ppm_orig, self.spectra_orig = self._to_ascending(ppm, spectra)
        self.ppm = self.ppm_orig
        self.spectra = self.spectra_orig

        # Cache used by _update_visible_data to skip redundant recomputes.
        self._last_range    = None
        self._last_width_px = None
        # Bin list as of the last model change, used to pick the cheapest update path.
        self._last_bins     = None

        # Keyboard navigation state (WASD / arrow keys + QE zoom).
        self._nav_keys  = set()
        self._nav_timer = QtCore.QTimer(self)
        self._nav_timer.setInterval(16)   # ~60 FPS pan rate
        self._nav_timer.timeout.connect(self._apply_keyboard_pan)

        # Create plot with the custom viewbox.
        self.viewbox = BinViewBox(self)
        self.plot    = pg.PlotWidget(viewBox=self.viewbox)

        self.plot.invertX(True)
        self.plot.setBackground(self.theme.plot_bg)
        self.plot.setLabel("bottom", "ppm")
        self.plot.setLabel("left", "Intensity")
        self.plot.setClipToView(True)
        # Allow vertical zoom/pan via y-axis drag; disable auto-range so
        # manual scaling persists after the user adjusts it.
        self.plot.setMouseEnabled(y=True)
        self.plot.enableAutoRange(axis=pg.ViewBox.YAxis, enable=False)
        self._fit_y_range()

        # Add the single batch bin overlay before drawing spectra so it sits
        # behind the spectrum curves in the z-order.
        self.bin_overlay = BinOverlayItem(self.theme)
        self.plot.addItem(self.bin_overlay)
        # When only the y-range changes pyqtgraph may not automatically mark
        # the overlay dirty; connect sigRangeChanged to ensure a redraw.
        self.viewbox.sigRangeChanged.connect(
            lambda vb, ranges: self.bin_overlay.update()
        )

        # Draw spectra
        self.draw_spectra()

        # Create spectrum list widget
        self.spectrum_list = SpectrumListWidget(self)
        self.spectrum_list_visible = True

        # Create bin list widget
        self.bin_list = BinListWidget(self)

        # Create ultra-thin side-rail toggle buttons (triangle-only).
        rail_style = self.theme.get_rail_button_stylesheet()

        self.toggle_button = QtWidgets.QPushButton()
        self.toggle_button.setStyleSheet(rail_style)
        self.toggle_button.clicked.connect(self.toggle_spectrum_list)

        # create a control-panel toggle button (callback assigned by main)
        self.toggle_ctrl_button = QtWidgets.QPushButton()
        self.toggle_ctrl_button.setStyleSheet(rail_style)
        self.toggle_ctrl_button.clicked.connect(lambda: getattr(self, '_ctrl_callback', lambda: None)())

        self.toggle_rail = QtWidgets.QWidget()
        self.toggle_rail.setFixedWidth(16)
        rail_layout = QtWidgets.QVBoxLayout(self.toggle_rail)
        rail_layout.setContentsMargins(1, 4, 1, 4)
        rail_layout.setSpacing(4)
        rail_layout.addWidget(self.toggle_button, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)
        rail_layout.addWidget(self.toggle_ctrl_button, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)
        rail_layout.addStretch()

        # Setup layout - spectra and bins side by side
        lists_layout = QtWidgets.QVBoxLayout()
        lists_layout.addWidget(self.spectrum_list)
        lists_layout.addWidget(self.bin_list)
        
        self.lists_container = QtWidgets.QWidget()
        self.lists_container.setLayout(lists_layout)
        self.lists_container.setMinimumWidth(120)
        self.lists_container.setMaximumWidth(500)

        # Let users resize the spectra/bin side panel horizontally.
        self.plot_lists_splitter = _PlotListsSplitter(QtCore.Qt.Orientation.Horizontal, self.theme)
        self.plot_lists_splitter.setChildrenCollapsible(False)
        self.plot_lists_splitter.setHandleWidth(8)
        self.plot_lists_splitter.addWidget(self.plot)
        self.plot_lists_splitter.addWidget(self.lists_container)
        self.plot_lists_splitter.setStretchFactor(0, 1)
        self.plot_lists_splitter.setStretchFactor(1, 0)
        self.plot_lists_splitter.setSizes([1000, 180])

        self.main_layout = QtWidgets.QHBoxLayout()
        self.main_layout.addWidget(self.plot_lists_splitter, stretch=1)
        self.main_layout.addWidget(self.toggle_rail)
        
        self.setLayout(self.main_layout)

        self._update_lists_toggle_button()
        self._update_control_toggle_button(True)

        # Connect to model signals
        self.model.bins_changed.connect(self.on_model_bins_changed)
        # make sure any bins that were added before the UI was constructed
        # are rendered as well as listed.
        self.on_model_bins_changed()

        # dynamic plotting: when the user pans/zooms, redraw only the visible
        # portion of each spectrum at an appropriate resolution.  hooking the
        # viewbox signal here keeps the data light and responsive.  We also
        # create a short single-shot timer to coalesce rapid range events.
        self._range_timer = QtCore.QTimer(singleShot=True)
        self._range_timer.timeout.connect(self._flush_pending_range)
        self._pending_range = None
        self.viewbox.sigRangeChanged.connect(self._view_range_changed)

        # Initialise curves with the full-range data at startup resolution.
        self._update_visible_data(self.ppm_orig.min(), self.ppm_orig.max())

        # Wire up mouse/keyboard events.
        self.plot.scene().sigMouseClicked.connect(self.mouse_clicked)
        self.plot.scene().sigMouseMoved.connect(self.update_cursor)
        self.plot.keyPressEvent = self.keyPressEvent
        self.plot.keyReleaseEvent = self.keyReleaseEvent
        self.plot.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        # Fixed-size overlay label shown when running on synthetic (no real dataset) data.
        self._synthetic_overlay = QtWidgets.QLabel(
            "Synthetic Data: No Dataset Loaded", self.plot
        )
        self._synthetic_overlay.setStyleSheet(
            "color: red; font-weight: bold; font-size: 11px; background: transparent;"
        )
        self._synthetic_overlay.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._synthetic_overlay.adjustSize()
        self._synthetic_overlay.setVisible(True)   # starts visible (synthetic data at launch)
        self._synthetic_overlay.raise_()
        # Reposition once the viewbox fires its first range-changed signal.
        self.viewbox.sigRangeChanged.connect(
            lambda *_: self._reposition_synthetic_overlay()
        )

    def set_control_panel_callback(self, callback):
        """Register a function to toggle the control panel visibility."""
        self._ctrl_callback = callback

    @staticmethod
    def _to_ascending(ppm, spectra):
        """Return ``(ppm, spectra)`` with the ppm axis in ascending order.

        NMR data is often stored high-to-low. ``np.searchsorted`` needs an
        ascending axis, so the axis and the matching columns are flipped
        together. Arrays already in ascending order are returned unchanged.
        """
        if len(ppm) > 1 and ppm[0] > ppm[-1]:
            ppm = ppm[::-1].copy()
            if spectra.ndim == 2:
                spectra = spectra[:, ::-1].copy()
            else:
                spectra = spectra[::-1].copy()
        return ppm, spectra

    def _fit_y_range(self):
        """Set the plot's y-range to the min/max of the spectra (0-1 if empty)."""
        if self.spectra.size > 0:
            ymin = np.min(self.spectra)
            ymax = np.max(self.spectra)
        else:
            ymin, ymax = 0, 1
        self.plot.setYRange(ymin, ymax)

    def generate_spectrum_colors(self, num_spectra):
        """Generate visually distinct colours for spectra via HSV space.

        Hues are evenly spaced around the colour wheel so adjacent spectra
        always contrast with each other regardless of how many there are.
        """
        colors = []
        for i in range(num_spectra):
            hue = (i * 360.0 / max(num_spectra, 1)) / 360.0
            r, g, b = colorsys.hsv_to_rgb(hue, 0.8, 0.9)   # vivid, bright
            colors.append((int(r * 255), int(g * 255), int(b * 255), 150))  # semi-transparent
        return colors

    @staticmethod
    def _minmax_decimate(ppm_seg, spec_seg, target_pts):
        """Decimate a spectrum segment using min-max bucketing.

        This is the core algorithm for efficient, alias-free spectrum
        rendering.  The segment is divided into ``target_pts // 2`` equal
        buckets.  Inside each bucket we locate:

        - the sample with the **maximum** envelope value across all spectra
          (preserves peak heights)
        - the sample with the **minimum** envelope value across all spectra
          (preserves valley depths / noise floor)

        Both samples are emitted in index order so the resulting trace is
        monotonic in x and never introduces false crossings.  The output
        therefore contains at most ``target_pts`` points and is guaranteed
        to show every authentic peak at every zoom level without shimmer.

        Parameters
        ----------
        ppm_seg  : np.ndarray, shape (N,)
            Chemical shift values for the segment.
        spec_seg : np.ndarray, shape (N,) or (n_spectra, N)
            Intensity values.
        target_pts : int
            Desired maximum number of output points (actual count ≤ target).

        Returns
        -------
        ppm_out  : np.ndarray
        spec_out : np.ndarray   matching shape to spec_seg
        """
        n_pts       = len(ppm_seg)
        n_buckets   = max(target_pts // 2, 1)
        bucket_size = n_pts / n_buckets

        out_idx = []
        for b in range(n_buckets):
            start = int(b * bucket_size)
            end   = min(int((b + 1) * bucket_size), n_pts)
            if start >= n_pts:
                break
            end = max(end, start + 1)   # bucket must be at least 1 sample

            if spec_seg.ndim == 1:
                # Single spectrum: compare directly.
                chunk = spec_seg[start:end]
                i_max = start + int(np.argmax(chunk))
                i_min = start + int(np.argmin(chunk))
            else:
                # Multiple spectra: use the element-wise envelope so that a
                # peak in *any* spectrum is represented in the output.
                chunk = spec_seg[:, start:end]      # (n_spectra, chunk_len)
                i_max = start + int(np.argmax(chunk.max(axis=0)))
                i_min = start + int(np.argmin(chunk.min(axis=0)))

            # Emit both points in ascending index order (monotonic x output).
            if i_max <= i_min:
                out_idx.append(i_max)
                if i_min != i_max:
                    out_idx.append(i_min)
            else:
                out_idx.append(i_min)
                if i_max != i_min:
                    out_idx.append(i_max)

        out = np.array(out_idx, dtype=np.intp)
        ppm_out = ppm_seg[out]
        spec_out = spec_seg[out] if spec_seg.ndim == 1 else spec_seg[:, out]
        return ppm_out, spec_out

    @staticmethod
    def _normalize_spectrum_names(names, n_spectra):
        """Return a clean name list sized to match the spectra array."""
        if names is None:
            return [f"Spectrum {i + 1}" for i in range(n_spectra)]

        out = []
        for i in range(n_spectra):
            if i < len(names):
                name = str(names[i]).strip()
                out.append(name if name else f"Spectrum {i + 1}")
            else:
                out.append(f"Spectrum {i + 1}")
        return out

    def update_zoom_out_threshold(self, threshold):
        """Update zoom-out threshold (0..1) and redraw current view."""
        self.zoom_out_threshold = float(np.clip(threshold, 0.0, 1.0))
        self._last_range = None
        self._last_width_px = None
        if hasattr(self, 'viewbox'):
            x_min, x_max = self.viewbox.viewRange()[0]
            self._update_visible_data(x_min, x_max)

    def _view_range_changed(self, view_box, ranges):
        """Range-change handler that delays the heavy update.

        Many range-change signals are emitted while the user is dragging – we
        simply remember the most recent x-range and start (or restart) a short
        timer; when the timer fires we update once.  That way the expensive
        resampling isn't run more often than ~25 Hz.
        """
        x_min, x_max = ranges[0]
        self._pending_range = (x_min, x_max)
        if not self._range_timer.isActive():
            self._range_timer.start(20)  # 20 ms debounce

    def _flush_pending_range(self):
        """Called by the timer to actually perform the update."""
        if self._pending_range is not None:
            x_min, x_max = self._pending_range
            self._pending_range = None
            self._update_visible_data(x_min, x_max)

    def _update_visible_data(self, x_min, x_max):
        """Redraw only the visible slice of each spectrum at the correct resolution.

        Strategy
        --------
        1. **Slice**: extract the segment of the original (full-resolution)
           data that falls within the visible x-range plus a 10% margin on
           each side.  The margin prevents blank edges during fast panning.
           The slice uses ``np.searchsorted`` (O(log N)) so it's fast even
           on 262k-point spectra.

        2. **Zoom-out reduction** (optional, ``enable_zoom_out_reduction``):
           When the visible fraction of the total ppm span exceeds
           ``zoom_out_threshold``, the slice is first decimated to a
           baseline of ``max(width_px * 2, 1920)`` points.  This step
           mainly helps when the user zooms all the way out.

        3. **Pixel-resolution decimation** (``enable_pixel_resolution``):
           The slice (possibly pre-reduced in step 2) is further decimated
           to ``width_px * pixel_resolution_factor`` points.  The default
           factor of 1.0 gives exactly one data point per display pixel,
           which is optimal for both performance and fidelity.  Both steps
           use :meth:`_minmax_decimate` (min-max bucketing) so peaks are
           always visually preserved at every zoom level.

        4. **Cache check**: if the x-range and widget width haven't changed
           since the last call, the method returns immediately to avoid
           redundant resampling.
        """
        if self.ppm_orig is None or self.spectra_orig is None:
            return

        # Ensure left ≤ right regardless of how the ViewBox reports the range.
        if x_min > x_max:
            x_min, x_max = x_max, x_min

        width_px = max(self.plot.width(), 1)

        # --- cache check ---
        if (self._last_range is not None
                and abs(x_min - self._last_range[0]) < 1e-6
                and abs(x_max - self._last_range[1]) < 1e-6
                and self._last_width_px == width_px):
            return

        # --- step 1: slice with 10% margin for smooth panning ---
        data_range = x_max - x_min
        margin     = data_range * 0.10
        # The viewbox range is in display (Chenomx-shifted) coordinates; convert
        # to model coordinates before searching ppm_orig (which is unshifted).
        model_x_min = x_min - self.chenomx_offset
        model_x_max = x_max - self.chenomx_offset
        i0 = np.searchsorted(self.ppm_orig, model_x_min - margin, side="left")
        i1 = np.searchsorted(self.ppm_orig, model_x_max + margin, side="right")
        if i0 >= i1:
            return

        ppm_seg  = self.ppm_orig[i0:i1]
        spec_seg = (self.spectra_orig[i0:i1]
                    if self.spectra_orig.ndim == 1
                    else self.spectra_orig[:, i0:i1])

        # --- step 2: optional zoom-out pre-reduction ---
        if self.enable_zoom_out_reduction:
            data_range_full  = float(self.ppm_orig[-1] - self.ppm_orig[0])
            visible_fraction = (data_range / data_range_full) if data_range_full > 0 else 0.0
            if visible_fraction >= self.zoom_out_threshold:
                # At least 2 pts/px so thin peaks aren't aliased away.
                target_pts = max(width_px * 2, 1920)
                if len(ppm_seg) > target_pts:
                    ppm_seg, spec_seg = self._minmax_decimate(
                        ppm_seg, spec_seg, target_pts
                    )

        # --- step 3: pixel-resolution decimation (always active when enabled) ---
        if self.enable_pixel_resolution:
            # Target: pixel_resolution_factor data points per display pixel.
            # min-max bucketing guarantees no peak is lost at any zoom level.
            target = max(int(width_px * self.pixel_resolution_factor), 1)
            if len(ppm_seg) > target:
                ppm_seg, spec_seg = self._minmax_decimate(ppm_seg, spec_seg, target)

        # --- push sliced/decimated data to each visible curve ---
        ppm_display = ppm_seg + self.chenomx_offset if self.chenomx_offset != 0.0 else ppm_seg
        for idx, curve in enumerate(self.spectrum_curves):
            if curve is not None and self.spectrum_visible[idx]:
                if spec_seg.ndim == 1:
                    curve.setData(ppm_display, spec_seg)
                else:
                    curve.setData(ppm_display, spec_seg[idx])

        # Update cache so the next call can skip computation if nothing changed.
        self._last_range    = (x_min, x_max)
        self._last_width_px = width_px

    def resizeEvent(self, event):
        """Catch widget resize and recompute data resolution."""
        super().resizeEvent(event)
        x_min, x_max = self.viewbox.viewRange()[0]
        self._update_visible_data(x_min, x_max)
        QtCore.QTimer.singleShot(0, self._reposition_synthetic_overlay)

    def _reposition_synthetic_overlay(self):
        """Pin the synthetic-data label to the top-right of the plot widget."""
        lbl = getattr(self, '_synthetic_overlay', None)
        if lbl is None or not lbl.isVisible():
            return
        lbl.adjustSize()
        margin = 8
        x = max(0, self.plot.width() - lbl.width() - margin)
        lbl.move(x, margin)
        lbl.raise_()

    def set_synthetic_mode(self, is_synthetic: bool):
        """Show or hide the 'Synthetic Data: No Dataset Loaded' overlay."""
        lbl = getattr(self, '_synthetic_overlay', None)
        if lbl is None:
            return
        lbl.setVisible(is_synthetic)
        if is_synthetic:
            self._reposition_synthetic_overlay()

    def _update_lists_toggle_button(self):
        """Set a user-friendly label/tooltip for the list collapse button."""
        if self.spectrum_list_visible:
            self.toggle_button.setText("<")
            self.toggle_button.setToolTip("Hide spectra and bin lists")
        else:
            self.toggle_button.setText(">")
            self.toggle_button.setToolTip("Show spectra and bin lists")

    def _update_control_toggle_button(self, panel_visible: bool):
        """Set a user-friendly label/tooltip for the control panel button."""
        if panel_visible:
            self.toggle_ctrl_button.setText(">")
            self.toggle_ctrl_button.setToolTip("Hide control panel")
        else:
            self.toggle_ctrl_button.setText("<")
            self.toggle_ctrl_button.setToolTip("Show control panel")

    def set_control_panel_visible_state(self, panel_visible: bool):
        """Public helper used by main.py to sync the control toggle button state."""
        self._update_control_toggle_button(panel_visible)

    def toggle_spectrum_list(self):
        """Toggle visibility of the spectra/bin section"""
        if self.spectrum_list_visible:
            self.lists_container.hide()
            self.spectrum_list_visible = False
        else:
            self.lists_container.show()
            self.spectrum_list_visible = True
        self._update_lists_toggle_button()

    # ------------------------------------------------------------------
    # dynamic data replacement helpers

    def set_data(self, ppm, spectra, spectrum_names=None):
        """Replace the data after construction, then reset the view and redraw.

        Called by :mod:`main` when MATLAB data arrives asynchronously. The view
        is reset to show the full ppm range, because the user may have zoomed
        into the placeholder data.
        """
        self.ppm_orig, self.spectra_orig = self._to_ascending(ppm, spectra)
        self.ppm = self.ppm_orig
        self.spectra = self.spectra_orig
        self.spectrum_names = self._normalize_spectrum_names(spectrum_names, len(self.spectra))

        # Clear the cached range so the next update doesn't bail on stale limits.
        self._last_range = None
        try:
            self.plot.setXRange(
                self.ppm_orig.min() + self.chenomx_offset,
                self.ppm_orig.max() + self.chenomx_offset,
                padding=0.1,
            )
        except Exception:
            pass

        # Let Qt process the X-range change before the heavy resampling.
        QtWidgets.QApplication.processEvents()

        self.spectrum_colors = self.generate_spectrum_colors(len(self.spectra_orig))
        self.spectrum_visible = [True] * len(self.spectra)
        self._fit_y_range()

        self.redraw_spectra()
        QtWidgets.QApplication.processEvents()

        # Swap in a new spectrum list for the new data. The layout keeps its
        # place, so the bin list and container are not torn down.
        old_list = self.spectrum_list
        self.spectrum_list = SpectrumListWidget(self)
        self.lists_container.layout().replaceWidget(old_list, self.spectrum_list)
        old_list.setParent(None)
        old_list.deleteLater()

    def draw_spectra(self):
        """Create a :class:`~pyqtgraph.PlotCurveItem` for every spectrum.

        Curves are created with the current (possibly decimated) data and
        added to the plot.  The actual data pushed to each curve will be
        swapped out on every pan/zoom by :meth:`_update_visible_data`, so
        the curves always render only the visible window at the correct
        pixel resolution.  Invisible spectra get a ``None`` placeholder so
        that index alignment with ``spectrum_visible`` is maintained.
        """
        self.spectrum_curves = []
        for i, spec in enumerate(self.spectra):
            if self.spectrum_visible[i]:
                color = self.spectrum_colors[i % len(self.spectrum_colors)]
                curve = pg.PlotCurveItem(
                    self.ppm,
                    spec,
                    pen=pg.mkPen(color, width=2),
                    name=self.spectrum_names[i],
                )
                self.plot.addItem(curve)
                self.spectrum_curves.append(curve)
            else:
                self.spectrum_curves.append(None)   # keep index aligned

    def set_spectrum_visibility(self, spectrum_index, visible):
        """Toggle the visibility of one spectrum and redraw."""
        if 0 <= spectrum_index < len(self.spectrum_visible):
            self.spectrum_visible[spectrum_index] = visible
            self.redraw_spectra()

    def redraw_spectra(self):
        """Tear down and recreate all spectrum curves.

        Called after visibility changes or after new data is loaded.
        Existing curves are removed, new ones created via :meth:`draw_spectra`,
        and the view is immediately refreshed at the current resolution so no
        intermediate blank frame is shown to the user.
        """
        # Remove every existing curve from the scene.
        for curve in self.spectrum_curves:
            if curve is not None and curve in self.plot.items():
                self.plot.removeItem(curve)
        self.spectrum_curves = []

        # Recreate curves for the current visibility state.
        self.draw_spectra()

        # Push the current view window at the correct resolution immediately.
        x_min, x_max = self.viewbox.viewRange()[0]
        self._update_visible_data(x_min, x_max)

        # Restore any active spectrum selection styling.
        self._apply_spectrum_selection()

    def _apply_spectrum_selection(self):
        """Restyle each curve's pen to match ``self.selected_spectra``.

        With no selection, every curve uses its native colour at width 2 and the
        opacity slider has no effect. With a selection, selected curves are
        drawn at full opacity and width 3. Unselected curves are dimmed to alpha
        ``background_spectrum_opacity // 10`` (never below 5) at width 1.
        """
        if not self.selected_spectra:
            # No selection — all spectra at native colour (opacity slider has no effect).
            for i, curve in enumerate(self.spectrum_curves):
                if curve is None:
                    continue
                base_color = self.spectrum_colors[i % len(self.spectrum_colors)]
                curve.setPen(pg.mkPen(base_color, width=2))
        else:
            for i, curve in enumerate(self.spectrum_curves):
                if curve is None:
                    continue
                base_color = self.spectrum_colors[i % len(self.spectrum_colors)]
                if i in self.selected_spectra:
                    # Highlighted: thicker, full opacity.
                    curve.setPen(pg.mkPen((*base_color[:3], 255), width=3))
                else:
                    # Dimmed: background_spectrum_opacity controls visibility.
                    dimmed_alpha = max(5, self.background_spectrum_opacity // 10)
                    dimmed = (*base_color[:3], dimmed_alpha)
                    curve.setPen(pg.mkPen(dimmed, width=1))

    def set_bins_visible(self, visible: bool):
        """Show or hide the batch-rendered bin regions.

        Also emits :attr:`bins_visibility_changed` so that the control-panel
        checkbox stays in sync when this is triggered from the B key shortcut.
        An early-exit guard prevents signal loops when the state hasn't changed.
        """
        if self.show_bins == visible:
            return   # no-op: prevents feedback loops with the checkbox
        self.show_bins = visible
        self.bin_overlay.setVisible(visible)
        if not visible:
            self.bin_overlay.set_highlighted(None)
            self.bin_overlay.set_dragged(None)
        self._refresh_bin_overlay()
        # Notify connected UI widgets (e.g. the 'Show bins (B)' checkbox).
        self.bins_visibility_changed.emit(visible)

    def _refresh_bin_overlay(self):
        """Force the plot scene to repaint the batch bin overlay immediately."""
        self.bin_overlay.update()
        self.viewbox.update()
        scene = self.plot.scene()
        if scene is not None:
            scene.update()
        self.plot.viewport().update()

    # ------------------------------------------------------------------
    # Bin selection helpers

    def select_bin(self, orig_idx):
        """Select a bin by model index, updating the overlay and sidebar.

        Parameters
        ----------
        orig_idx : int
            Model (original) index of the bin to select.
        """
        self.selected_bin_idx = orig_idx
        self.bin_overlay.set_selected(orig_idx)
        self._refresh_bin_overlay()
        # Highlight the corresponding entry in the sorted sidebar list.
        if hasattr(self, 'bin_list') and hasattr(self.bin_list, '_orig_to_sorted'):
            sorted_pos = self.bin_list._orig_to_sorted.get(orig_idx)
            self.bin_list.highlight_bin(sorted_pos)

    def deselect_bin(self):
        """Clear any bin selection, updating the overlay and sidebar."""
        self.selected_bin_idx = None
        self.bin_overlay.set_selected(None)
        self._refresh_bin_overlay()
        if hasattr(self, 'bin_list'):
            self.bin_list.highlight_bin(None)

    # ------------------------------------------------------------------
    # Bin drag helpers (called from BinViewBox)

    def _update_bin_drag(self, idx, edge, x, left_offset, right_offset):
        """Update a bin position live during a drag — no undo recorded.

        Called on every ``mouseMoveEvent`` while a bin edge or body is being
        dragged.  Directly mutates ``model.bins[idx]`` *without* emitting
        ``bins_changed`` to keep the interaction smooth, then refreshes the
        overlay.

        Parameters
        ----------
        idx           : int    Model index of the bin being dragged.
        edge          : str    'left', 'right', or 'body'.
        x             : float  Current cursor x in data (ppm) coordinates.
        left_offset   : float  For body drags: cursor_x − bin.left at drag start.
        right_offset  : float  For body drags: bin.right − cursor_x at drag start.
        """
        if idx < 0 or idx >= len(self.model.bins):
            return

        start, stop  = self.model.bins[idx]
        old_left     = min(start, stop)
        old_right    = max(start, stop)
        ppm_min      = float(self.ppm_orig.min())
        ppm_max      = float(self.ppm_orig.max())

        if edge == 'left':
            # Move only the left edge; keep it at least 1e-4 ppm from the right.
            new_left  = max(min(x, old_right - 1e-4), ppm_min)
            new_right = old_right
        elif edge == 'right':
            # Move only the right edge; keep it at least 1e-4 ppm from the left.
            new_left  = old_left
            new_right = min(max(x, old_left + 1e-4), ppm_max)
        else:  # 'body': translate the entire bin maintaining its width
            width     = old_right - old_left
            new_left  = max(x - left_offset,        ppm_min)
            new_right = min(new_left + width,        ppm_max)
            new_left  = new_right - width   # re-clamp from the right boundary

        # Direct mutation: no signal so the operation stays smooth.
        self.model.bins[idx] = (new_right, new_left)
        self.bin_overlay.set_bins(self._display_bins())

    def _finish_bin_drag(self, idx, pre_drag_state):
        """Resolve overlaps, clamp to spectrum bounds, and commit to model.

        Called once on mouse-release after a bin drag completes.  Runs
        multi-pass overlap resolution identical to the old
        ``region_change_finished`` logic, then records the pre-drag snapshot
        for undo and pushes the corrected position via ``model.update_bin``
        (which emits ``bins_changed`` to update the bin list and overlay).

        Parameters
        ----------
        idx            : int   Model index of the dragged bin.
        pre_drag_state : list  Snapshot of model.bins taken before the drag.
        """
        if idx < 0 or idx >= len(self.model.bins):
            return

        start, stop = self.model.bins[idx]
        left        = min(start, stop)
        right       = max(start, stop)

        # --- multi-pass overlap resolution ---
        # On each pass, push the dragged bin's edges outside any overlapping
        # neighbour.  Repeat until no overlaps remain or we run out of passes.
        for _ in range(len(self.model.bins) + 1):
            moved = False
            for bin_idx, (bs, be) in enumerate(self.model.bins):
                if bin_idx == idx:
                    continue
                s, e = min(bs, be), max(bs, be)
                if left < e and right > s:            # overlap exists
                    mid = (s + e) / 2.0
                    if (left + right) / 2.0 < mid:   # dragged bin is left of neighbour
                        right = s
                    else:                             # dragged bin is right of neighbour
                        left  = e
                    moved = True
            if not moved:
                break   # no overlaps: done

        # --- clamp to spectrum bounds ---
        left  = max(left,  float(self.ppm_orig.min()))
        right = min(right, float(self.ppm_orig.max()))

        # If resolution collapsed the bin to zero width, restore pre-drag pos.
        if left >= right - 1e-5:
            if pre_drag_state and idx < len(pre_drag_state):
                orig  = pre_drag_state[idx]
                left  = min(orig[0], orig[1])
                right = max(orig[0], orig[1])

        # Record pre-drag snapshot for undo (model.update_bin record=False).
        if pre_drag_state is not None:
            self.model._record_state(pre_drag_state)

        # Push corrected position to model — emits bins_changed.
        self.model.update_bin(idx, right, left, record=False)

    # ------------------------------------------------------------------
    # internal helpers

    def _display_bins(self):
        """Return model bins shifted by *chenomx_offset* for overlay rendering."""
        o = self.chenomx_offset
        if o == 0.0:
            return list(self.model.bins)
        return [(s + o, e + o) for s, e in self.model.bins]

    def set_edit_bins_enabled(self, enabled: bool):
        """Enable or disable bin editing (drag, create, delete) on the plot."""
        self.edit_bins_enabled = bool(enabled)

    def set_chenomx_adjustment(self, enabled: bool, value: float = -0.016):
        """Toggle the Chenomx visual ppm offset on spectra and bins.

        Parameters
        ----------
        enabled : bool
            Whether the adjustment is active.
        value : float
            The offset in ppm to apply when enabled (default -0.016).
        """
        self.chenomx_offset = value if enabled else 0.0
        # Force full redraw of spectra at new offset.
        self._last_range = None
        self._last_width_px = None
        x_min, x_max = self.viewbox.viewRange()[0]
        self._update_visible_data(x_min, x_max)
        # Refresh bin overlay and sidebar labels.
        self.bin_overlay.set_bins(self._display_bins())
        self._refresh_bin_overlay()
        if hasattr(self, 'bin_list'):
            self.bin_list.update_bins_list()

    def set_background_opacity(self, opacity: int):
        """Set the base opacity of background spectrum curves (0–255)."""
        self.background_spectrum_opacity = max(0, min(255, opacity))
        self._apply_spectrum_selection()

    def mouse_clicked(self, evt):
        """Handle mouse click - Ctrl+click to delete bin (edit mode only)"""
        # Reset spectrum selection/highlighting on any click
        self.spectrum_list.clear_selection()

        if evt.modifiers() != QtCore.Qt.KeyboardModifier.ControlModifier:
            return
        if not self.edit_bins_enabled:
            return

        pos = evt.scenePos()
        mouse = self.viewbox.mapSceneToView(pos)
        x_m = mouse.x() - self.chenomx_offset
        self.model.delete_bin_at(x_m)

    def keyPressEvent(self, event):
        """Handle keyboard shortcuts"""
        key = event.key()

        # Hold-to-pan navigation keys.
        nav_keys = {
            QtCore.Qt.Key.Key_W, QtCore.Qt.Key.Key_A,
            QtCore.Qt.Key.Key_S, QtCore.Qt.Key.Key_D,
            QtCore.Qt.Key.Key_Up, QtCore.Qt.Key.Key_Down,
            QtCore.Qt.Key.Key_Left, QtCore.Qt.Key.Key_Right,
        }
        if key in nav_keys and event.modifiers() == QtCore.Qt.KeyboardModifier.NoModifier:
            self._nav_keys.add(key)
            if not self._nav_timer.isActive():
                self._nav_timer.start()
            event.accept()
            return

        if key == QtCore.Qt.Key.Key_E and event.modifiers() == QtCore.Qt.KeyboardModifier.NoModifier:
            # Zoom in
            self._zoom(factor=0.8)
            event.accept()
            return

        elif key == QtCore.Qt.Key.Key_Q and event.modifiers() == QtCore.Qt.KeyboardModifier.NoModifier:
            # Zoom out
            self._zoom(factor=1.2)
            event.accept()
            return

        elif key == QtCore.Qt.Key.Key_B and event.modifiers() == QtCore.Qt.KeyboardModifier.NoModifier:
            # Toggle bin visibility (equivalent to the control panel checkbox).
            self.set_bins_visible(not self.show_bins)

        elif event.modifiers() == QtCore.Qt.KeyboardModifier.ControlModifier:
            if key == QtCore.Qt.Key.Key_Z:
                self.model.undo()

            elif key == QtCore.Qt.Key.Key_Y:
                self.model.redo()

            elif key == QtCore.Qt.Key.Key_S:
                self.model.save_bins()

    def keyReleaseEvent(self, event):
        """Stop keyboard panning when movement keys are released."""
        key = event.key()
        if key in self._nav_keys:
            self._nav_keys.discard(key)
            if not self._nav_keys and self._nav_timer.isActive():
                self._nav_timer.stop()
            event.accept()
            return
        event.ignore()

    def _apply_keyboard_pan(self):
        """Apply one keyboard-pan step based on currently held keys."""
        if not self._nav_keys:
            self._nav_timer.stop()
            return

        (x0, x1), (y0, y1) = self.viewbox.viewRange()
        x_span = float(x1 - x0)
        y_span = float(y1 - y0)
        if abs(x_span) < 1e-12 or abs(y_span) < 1e-12:
            return

        # Pan step is a fraction of current span.
        dx = abs(x_span) * 0.02
        dy = abs(y_span) * 0.02

        # Left/right should feel spatially correct even with invertX enabled.
        x_inverted = bool(getattr(self.viewbox, 'state', {}).get('xInverted', False))

        move_left = (QtCore.Qt.Key.Key_A in self._nav_keys) or (QtCore.Qt.Key.Key_Left in self._nav_keys)
        move_right = (QtCore.Qt.Key.Key_D in self._nav_keys) or (QtCore.Qt.Key.Key_Right in self._nav_keys)
        move_up = (QtCore.Qt.Key.Key_W in self._nav_keys) or (QtCore.Qt.Key.Key_Up in self._nav_keys)
        move_down = (QtCore.Qt.Key.Key_S in self._nav_keys) or (QtCore.Qt.Key.Key_Down in self._nav_keys)

        x_shift = 0.0
        if move_left and not move_right:
            x_shift = dx if x_inverted else -dx
        elif move_right and not move_left:
            x_shift = -dx if x_inverted else dx

        y_shift = 0.0
        if move_up and not move_down:
            y_shift = dy
        elif move_down and not move_up:
            y_shift = -dy

        if x_shift != 0.0:
            self.plot.setXRange(x0 + x_shift, x1 + x_shift, padding=0)
        if y_shift != 0.0:
            self.plot.setYRange(y0 + y_shift, y1 + y_shift, padding=0)

    def _zoom(self, factor=0.8):
        """Zoom in or out.
        
        Args:
            factor: Scale factor for zoom. Values < 1.0 zoom in, > 1.0 zoom out.
        """
        (x0, x1), (y0, y1) = self.viewbox.viewRange()
        x_center = (x0 + x1) / 2.0
        y_center = (y0 + y1) / 2.0
        x_span = (x1 - x0) / 2.0
        y_span = (y1 - y0) / 2.0
        
        # Scale the ranges around center
        new_x_span = x_span * factor
        new_y_span = y_span * factor
        
        self.plot.setXRange(x_center - new_x_span, x_center + new_x_span, padding=0)
        self.plot.setYRange(y_center - new_y_span, y_center + new_y_span, padding=0)

    def update_cursor(self, pos):
        """Update cursor shape and overlay highlight as the mouse moves.

        Cursor rules
        ------------
        - ``SizeHorCursor`` : within ~5 px of a bin edge, or over the x-axis.
        - ``SizeVerCursor`` : over the y-axis.
        - ``ArrowCursor``   : everywhere else inside the plot.

        Setting an explicit override cursor even for the arrow case is
        necessary because pyqtgraph would otherwise bleed its own item-level
        ``SizeHorCursor`` through the override stack when hovering over the
        plot background.
        """
        # --- determine which region of the plot the mouse occupies ----------
        vb_rect = self.viewbox.sceneBoundingRect()
        x_axis  = self.plot.getAxis('bottom')
        y_axis  = self.plot.getAxis('left')
        x_rect  = x_axis.sceneBoundingRect() if x_axis else None
        y_rect  = y_axis.sceneBoundingRect() if y_axis else None

        in_viewbox = vb_rect.contains(pos)
        in_x_axis  = x_rect.contains(pos) if x_rect else False
        in_y_axis  = y_rect.contains(pos) if y_rect else False

        # --- bin-edge and bin-body detection (only when bins are visible) ---
        over_bin_edge = False
        hovered_orig  = None
        if in_viewbox and self.show_bins:
            view_pos    = self.viewbox.mapSceneToView(pos)
            x           = view_pos.x()
            # Strip Chenomx offset to get model-space coordinate.
            x_m         = x - self.chenomx_offset
            threshold   = self.viewbox._edge_threshold()

            if (self.selected_bin_idx is not None
                    and 0 <= self.selected_bin_idx < len(self.model.bins)):
                candidate_indices = [self.selected_bin_idx]
            else:
                candidate_indices = range(len(self.model.bins))

            for idx in candidate_indices:
                start, stop = self.model.bins[idx]
                left, right = min(start, stop), max(start, stop)
                if left <= x_m <= right:
                    hovered_orig = idx  # cursor is inside this eligible bin
                # Resize cursor only for the currently-selected bin's borders.
                if (idx == self.selected_bin_idx
                        and (abs(x_m - left) < threshold
                             or abs(x_m - right) < threshold)):
                    over_bin_edge = True

        # --- choose and set the override cursor ----------------------------
        # Restoring first keeps the override stack at depth ≤ 1 at all times.
        QtWidgets.QApplication.restoreOverrideCursor()
        if over_bin_edge or in_x_axis:
            QtWidgets.QApplication.setOverrideCursor(
                QtGui.QCursor(QtCore.Qt.CursorShape.SizeHorCursor)
            )
        elif in_y_axis:
            QtWidgets.QApplication.setOverrideCursor(
                QtGui.QCursor(QtCore.Qt.CursorShape.SizeVerCursor)
            )
        elif in_viewbox:
            QtWidgets.QApplication.setOverrideCursor(
                QtGui.QCursor(QtCore.Qt.CursorShape.ArrowCursor)
            )
        # Outside the plot: no override → system default cursor.

        # --- update overlay highlight (hover) ----------------------------
        if not self.show_bins:
            self.bin_overlay.set_highlighted(None)
            return

        # Update the plot overlay hover highlight (None clears any previous one).
        # Sidebar highlight is controlled exclusively by select_bin/deselect_bin.
        self.bin_overlay.set_highlighted(hovered_orig)

    def select_spectra_in_rect(self, x0, x1, y0, y1):
        """Select spectra that pass through a rectangular region.

        Uses the currently displayed/windowed data for accuracy, so collision
        detection matches what the user actually sees on screen.
        """
        # Use currently displayed data (what the curves are actually rendering)
        spectra_data = self.spectra
        ppm_data = self.ppm
        
        if spectra_data is None or ppm_data is None:
            return

        # Ensure coords are ordered
        x_min, x_max = min(x0, x1), max(x0, x1)
        y_min, y_max = min(y0, y1), max(y0, y1)

        # Find indices of the x-range
        in_range = (ppm_data >= x_min) & (ppm_data <= x_max)
        if not np.any(in_range):
            self.clear_spectrum_selection()
            return

        selected = set()
        if spectra_data.ndim == 1:
            y = spectra_data
            if np.any((y[in_range] >= y_min) & (y[in_range] <= y_max)):
                selected.add(0)
        else:
            for i in range(spectra_data.shape[0]):
                y = spectra_data[i]
                if np.any((y[in_range] >= y_min) & (y[in_range] <= y_max)):
                    selected.add(i)

        # Delegate to spectrum_list to be the source of truth
        if hasattr(self, 'spectrum_list'):
            self.spectrum_list.select_spectra(selected)
        else:
            # Fallback if spectrum_list not yet initialized
            self.selected_spectra = selected
            self._apply_spectrum_selection()

    def clear_spectrum_selection(self):
        """Clear any currently selected spectra."""
        # Delegate to spectrum_list to be the source of truth
        if hasattr(self, 'spectrum_list'):
            self.spectrum_list.clear_selection()
        else:
            # Fallback if spectrum_list not yet initialized
            if not self.selected_spectra:
                return
            self.selected_spectra.clear()
            self._apply_spectrum_selection()

    def on_model_bins_changed(self):
        """Reconcile visuals with model data when model changes."""
        # Guard against re-entrancy: Qt can re-dispatch pending events during
        # widget layout operations (setParent, addWidget), which would cause
        # this handler to be called recursively and freeze the app.
        if getattr(self, '_bins_changing', False):
            return
        self._bins_changing = True
        try:
            self._on_model_bins_changed_impl()
        finally:
            self._bins_changing = False

    def _on_model_bins_changed_impl(self):
        """Synchronise visuals with model data — only called when not re-entering."""
        new_bins = list(self.model.bins)

        # Hover is derived from cursor position, not from model history.
        # Clear it on every structural bin change so a removed bin's old index
        # cannot visually jump onto the next bin over.
        self.bin_overlay.set_highlighted(None)

        # First-time initialisation (no previous state to compare).
        if self._last_bins is None:
            self._rebuild_all_bin_visuals()
            self._last_bins = new_bins
            return

        old_bins = self._last_bins

        # Fast path A: one bin appended at the end.
        if (len(new_bins) == len(old_bins) + 1
                and new_bins[:len(old_bins)] == old_bins):
            self.bin_overlay.set_bins(self._display_bins())
            self._last_bins = new_bins
            self.bin_list.update_bins_list()
            return

        # Fast path B: one bin removed.
        if len(new_bins) == len(old_bins) - 1:
            # Find the index of the removed bin by scanning for the first mismatch.
            removed_idx = None
            for i, (old_bin, new_bin) in enumerate(zip(old_bins, new_bins)):
                if old_bin != new_bin:
                    removed_idx = i
                    break
            if removed_idx is None:
                removed_idx = len(old_bins) - 1   # last bin was removed

            # Refresh overlay with the updated (shorter) bin list.
            self.bin_overlay.set_bins(self._display_bins())
            self._last_bins = new_bins

            # Keep selection consistent: deselect if the removed bin was selected,
            # or shift the index down if a preceding bin was removed.
            if self.selected_bin_idx is not None:
                if self.selected_bin_idx == removed_idx:
                    self.deselect_bin()
                elif self.selected_bin_idx > removed_idx:
                    self.selected_bin_idx -= 1
                    self.bin_overlay.set_selected(self.selected_bin_idx)

            self.bin_list.update_bins_list()
            return

        # Fast path C: exactly one bin updated (drag commit, undo, redo).
        if len(new_bins) == len(old_bins):
            diffs = [i for i, (a, b) in enumerate(zip(old_bins, new_bins)) if a != b]
            if len(diffs) == 1:
                # Just refresh the overlay — no add/remove needed.
                self.bin_overlay.set_bins(self._display_bins())
                self._last_bins = new_bins
                self.bin_list.update_bins_list()
                return

        # Fallback: full rebuild (e.g. undo/redo of multi-bin changes); clear selection.
        self.deselect_bin()
        self._rebuild_all_bin_visuals()
        self._last_bins = new_bins

    def _rebuild_all_bin_visuals(self):
        """Refresh the batch overlay from scratch.

        Used for full resets such as undo/redo, bulk load, and clear-all.
        Pushes the complete bin list to the single :class:`BinOverlayItem`
        in one call — no per-bin graphics items are involved.
        """
        # Apply Chenomx offset for display, then push to the overlay.
        self.bin_overlay.set_bins(self._display_bins())
        self.bin_list.update_bins_list()

    def set_theme(self, theme):
        """Apply ``theme`` to the plot, bin overlay, rail buttons, and splitter.

        The Theme object is mutated in place when the mode changes, so the
        overlay and splitter handles keep seeing current colours. The splitter
        assignment only affects handles created later.
        """
        self.theme = theme
        self.bin_overlay.set_theme(theme)
        self.plot.setBackground(theme.plot_bg)
        rail_style = theme.get_rail_button_stylesheet()
        self.toggle_button.setStyleSheet(rail_style)
        self.toggle_ctrl_button.setStyleSheet(rail_style)
        self.plot_lists_splitter.theme = theme
        self.redraw_spectra()
