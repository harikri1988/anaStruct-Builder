"""Export the visible Tk canvas as vector SVG or raster PNG."""

import math
import tkinter.font as tkfont

from matplotlib import rc_context
from matplotlib.figure import Figure
from matplotlib.patches import Arc, Ellipse, Polygon, Rectangle


def export_canvas(canvas, path, image_format):
    width, height = canvas.winfo_width(), canvas.winfo_height()
    if width <= 1 or height <= 1:
        raise ValueError("The results canvas must be visible before saving an image.")
    dpi = 100
    figure = Figure(figsize=(width / dpi, height / dpi), dpi=dpi,
                    facecolor=canvas.cget("background"))
    axes = figure.add_axes((0, 0, 1, 1))
    axes.set_xlim(0, width)
    axes.set_ylim(height, 0)
    axes.set_axis_off()

    def color(item, option):
        value = canvas.itemcget(item, option)
        if not value:
            return "none"
        red, green, blue = canvas.winfo_rgb(value)
        return red / 65535, green / 65535, blue / 65535

    def arrow(item, points, first, zorder):
        x, y = points[0] if first else points[-1]
        neighbours = points[1:] if first else reversed(points[:-1])
        for nx, ny in neighbours:
            length = math.hypot(x - nx, y - ny)
            if length:
                break
        else:
            return
        ux, uy = (x - nx) / length, (y - ny) / length
        shape = canvas.tk.splitlist(canvas.itemcget(item, "arrowshape"))
        tip_length, neck_length, half_width = map(float, shape)
        line_width = float(canvas.itemcget(item, "width"))
        half_width += line_width / 2
        polygon = [(x, y),
                   (x - neck_length * ux - half_width * uy,
                    y - neck_length * uy + half_width * ux),
                   (x - tip_length * ux, y - tip_length * uy),
                   (x - neck_length * ux + half_width * uy,
                    y - neck_length * uy - half_width * ux)]
        axes.add_patch(Polygon(polygon, closed=True, facecolor=color(item, "fill"),
                               edgecolor="none", zorder=zorder))

    for zorder, item in enumerate(canvas.find_all(), start=1):
        if canvas.itemcget(item, "state") == "hidden":
            continue
        kind = canvas.type(item)
        coords = canvas.coords(item)
        if kind == "text":
            font = tkfont.Font(root=canvas, font=canvas.itemcget(item, "font"))
            actual = font.actual()
            size = actual["size"]
            if size < 0:
                size = -size * 72 / dpi
            anchor = canvas.itemcget(item, "anchor")
            horizontal = "left" if "w" in anchor else "right" if "e" in anchor else "center"
            vertical = "top" if "n" in anchor else "bottom" if "s" in anchor else "center"
            axes.text(coords[0], coords[1], canvas.itemcget(item, "text"),
                      color=color(item, "fill"), fontfamily=actual["family"],
                      fontsize=size, fontweight=actual["weight"],
                      fontstyle="normal" if actual["slant"] == "roman" else actual["slant"],
                      horizontalalignment=horizontal,
                      verticalalignment=vertical, rotation=float(canvas.itemcget(item, "angle")),
                      clip_on=True, zorder=zorder, parse_math=False)
            continue
        line_width = float(canvas.itemcget(item, "width")) * 72 / dpi
        if kind == "line":
            points = list(zip(coords[::2], coords[1::2]))
            axes.plot(coords[::2], coords[1::2], color=color(item, "fill"),
                      linewidth=line_width, solid_capstyle="round", zorder=zorder, clip_on=True)
            direction = canvas.itemcget(item, "arrow")
            if direction in ("first", "both"):
                arrow(item, points, True, zorder)
            if direction in ("last", "both"):
                arrow(item, points, False, zorder)
        elif kind == "polygon":
            axes.add_patch(Polygon(list(zip(coords[::2], coords[1::2])), closed=True,
                                   facecolor=color(item, "fill"), edgecolor=color(item, "outline"),
                                   linewidth=line_width, zorder=zorder))
        elif kind in ("oval", "rectangle", "arc"):
            x1, y1, x2, y2 = coords
            common = {"edgecolor": color(item, "outline"), "linewidth": line_width,
                      "zorder": zorder}
            if kind == "arc":
                start = float(canvas.itemcget(item, "start"))
                end = start + float(canvas.itemcget(item, "extent"))
                patch = Arc(((x1 + x2) / 2, (y1 + y2) / 2), x2 - x1, y2 - y1,
                            theta1=min(-start, -end), theta2=max(-start, -end), **common)
            elif kind == "oval":
                patch = Ellipse(((x1 + x2) / 2, (y1 + y2) / 2), x2 - x1, y2 - y1,
                                facecolor=color(item, "fill"), **common)
            else:
                patch = Rectangle((x1, y1), x2 - x1, y2 - y1,
                                  facecolor=color(item, "fill"), **common)
            axes.add_patch(patch)
        else:
            raise ValueError(f"Cannot export canvas item type: {kind}")
    with rc_context({"svg.fonttype": "none"}):
        figure.savefig(path, format=image_format, dpi=dpi, facecolor=figure.get_facecolor())
