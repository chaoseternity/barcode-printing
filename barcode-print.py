#!/usr/bin/env python3
"""
Barcode / QR Code Sticker Label Generator - Niimbot B31 Optimized Edition
========================================================================
Tailored specifically for the Niimbot B31 direct thermal label printer.
- Exact 1:1 hardware dot mapping: 60mm x 40mm at 8 dots/mm (203.2 DPI) = 480 x 320 dots.
- Compact barcodes: 1D barcodes expand to fill 59% width for optimal sticker balance.
- Dotted cutting lines: Clean dashed cut guides between barcodes for easy cutting.
- Pure monochrome binarization: Eliminates driver dithering/stippling noise for razor-sharp edges.
- Stacks 3 barcodes vertically (Top, Middle, Bottom) with optimal thermal margins.
"""

import os
import sys
import re
import math
import shlex
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw

# ==============================================================================
# NIIMBOT B31 THERMAL PRINTER PROFILE (60mm x 40mm)
# ==============================================================================
# The Niimbot B31 printhead has a hardware density of 8 dots per millimeter (203.2 DPI).
# Generating images at the exact dot matrix ensures 1:1 mapping to the heating elements,
# completely avoiding driver downscaling, resampling jitter, and blurry bars.
DOTS_PER_MM = 8           # Niimbot B31 thermal head resolution (8 dots/mm = 203.2 DPI)
DPI = 203                 # Standard metadata DPI for 8 dots/mm thermal printers
LABEL_WIDTH_MM = 60.0     # 6.0 cm wide -> exactly 480 thermal dots
LABEL_HEIGHT_MM = 40.0    # 4.0 cm high -> exactly 320 thermal dots
BARCODES_PER_LABEL = 3    # Top, Middle, Bottom

# Margin & Spacing (in millimeters)
MARGIN_X_MM = 2.0         # Left & right safety margins (16 dots)
MARGIN_Y_MM = 1.5         # Top & bottom safety margins (12 dots)
SLOT_GAP_MM = 1.5         # Vertical gap between slots (12 dots)

# Dotted Cutting Guides
# Draws clean dashed lines between barcodes so you know exactly where to cut each sticker.
DRAW_DOTTED_CUT_LINES = True
DASH_LENGTH_DOTS = 6      # Length of each dash (~0.75 mm)
GAP_LENGTH_DOTS = 6       # Gap between dashes (~0.75 mm)
CUT_LINE_MARGIN_DOTS = 8  # Starts 1mm from outer sticker edge for clear cutting markers

# Barcode Width Enhancement (Easier to Scan)
# 1D barcodes benefit from wider bars (wider X-dimension = higher scan reliability).
# Square 2D QR codes (aspect ratio < 1.5) strictly keep 1:1 ratio so cameras decode them.
EXPAND_1D_BARCODE_WIDTH = True
BARCODE_WIDTH_FILL = 0.59 # Percentage of slot width (~264 dots / 33.0 mm wide; decreased by another 20%)

# Thermal Printhead Optimization (Highest Definition)
# Direct thermal heads can only burn (black) or not burn (white).
# Anti-aliased gray pixels cause the Niimbot driver to add dithering (speckled noise).
# Binarization locks every edge pixel to pure 0 (black) or 255 (white).
THERMAL_BINARIZE = True   # Enable pure black & white thresholding
THERMAL_THRESHOLD = 180   # Luminance threshold (0-255). 180 preserves fine barcode bars

# Autotrim options
# Many barcode generators output huge white borders that make the barcode tiny.
# Autotrim removes excessive whitespace while preserving a safe quiet zone for scanners.
AUTOTRIM_EXCESS_WHITESPACE = True
QUIET_ZONE_DOTS = 6       # Quiet zone (dots) retained around barcode after trim (~0.75mm)

# Output settings
OUTPUT_SUBFOLDER_NAME = "printed_labels"
SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


def mm_to_dots(mm: float) -> int:
    """Convert millimeters to Niimbot thermal dots (8 dots/mm)."""
    return int(round(mm * DOTS_PER_MM))


def natural_sort_key(s: str):
    """Sort strings with embedded numbers naturally (e.g. 1, 2, 10 instead of 1, 10, 2)."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", s)]


def clean_input_path(raw_path: str) -> str:
    """Clean user input path by removing surrounding quotes and PowerShell drag-and-drop artifacts."""
    cleaned = raw_path.strip()
    if cleaned.startswith("&"):
        cleaned = cleaned[1:].strip()
    if (cleaned.startswith('"') and cleaned.endswith('"')) or (cleaned.startswith("'") and cleaned.endswith("'")):
        cleaned = cleaned[1:-1].strip()
    return cleaned


def parse_input_paths(raw_input: str) -> list[str]:
    """Parse one or more file/folder paths from user input, handling quotes and PowerShell '&'."""
    cleaned = raw_input.strip()
    if cleaned.startswith("&"):
        cleaned = cleaned[1:].strip()
    try:
        tokens = shlex.split(cleaned, posix=False)
    except ValueError:
        tokens = [cleaned]
    return [clean_input_path(t) for t in tokens if clean_input_path(t)]


def resolve_input_selection(raw_paths: list[str]) -> tuple[list[Path], Path] | None:
    """
    Resolve a list of raw path strings into (image_files, output_folder).
    Supports either a single directory or one/more individual image files.
    Returns None if validation fails.
    """
    resolved = [Path(p).resolve() for p in raw_paths]

    for p in resolved:
        if not p.exists():
            print(f"[!] Error: The path '{p}' does not exist. Please check and try again.")
            return None

    # Case 1: Single directory
    if len(resolved) == 1 and resolved[0].is_dir():
        input_dir = resolved[0]
        output_dir = input_dir / OUTPUT_SUBFOLDER_NAME
        all_files = [
            f for f in input_dir.iterdir()
            if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS and f.parent != output_dir
        ]
        all_files.sort(key=lambda f: natural_sort_key(f.name))
        if not all_files:
            print(f"\n[!] No supported image files found in '{input_dir}'.")
            print(f"    Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
            return None
        return all_files, output_dir

    # Case 2: Individual file(s)
    if any(p.is_dir() for p in resolved):
        print("[!] Error: Please provide either a single folder OR individual image files, not a mix.")
        return None

    unsupported = [p for p in resolved if p.suffix.lower() not in SUPPORTED_EXTENSIONS]
    if unsupported:
        print(f"[!] Error: Unsupported file format(s): {', '.join(p.name for p in unsupported)}")
        print(f"    Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
        return None

    output_dir = resolved[0].parent / OUTPUT_SUBFOLDER_NAME
    return resolved, output_dir


def prompt_for_input() -> tuple[list[Path], Path]:
    """
    Prompt the user to enter a folder path or individual barcode/QR code image file(s).
    Supports manual text entry, drag-and-drop, command-line arguments, or native GUI browse.
    """
    print("\n" + "=" * 68)
    print("   NIIMBOT B31 HIGH-DEFINITION LABEL MAKER (60mm x 40mm | 3 PER LABEL)")
    print("=" * 68)

    # Allow passing folder or file path(s) directly as command-line arguments
    if len(sys.argv) > 1:
        cli_paths = [clean_input_path(arg) for arg in sys.argv[1:] if clean_input_path(arg)]
        result = resolve_input_selection(cli_paths)
        if result is not None:
            files, out_dir = result
            print(f"Using {len(files)} file(s) from command-line argument(s).")
            return files, out_dir
        print("[!] Warning: Could not use command-line argument(s). Falling back to prompt.")

    while True:
        prompt_msg = (
            "\nEnter a folder path or individual barcode image path(s)\n"
            "(press Enter to browse files, or type 'f' + Enter to browse a folder): "
        )
        try:
            user_input = input(prompt_msg).strip()
        except (KeyboardInterrupt, EOFError):
            print("\nOperation cancelled.")
            sys.exit(0)

        # GUI browse: Enter for files, 'f' for folder
        if not user_input or user_input.lower() == "f":
            browse_folder = user_input.lower() == "f"
            try:
                import tkinter as tk
                from tkinter import filedialog
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)
                if browse_folder:
                    selected = filedialog.askdirectory(title="Select Folder Containing Barcodes / QR Codes")
                    raw_paths = [selected] if selected else []
                else:
                    ext_pattern = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
                    selected = filedialog.askopenfilenames(
                        title="Select Barcode / QR Code Image(s)",
                        filetypes=[("Image files", ext_pattern), ("All files", "*.*")],
                    )
                    raw_paths = list(selected) if selected else []
                root.destroy()

                if not raw_paths:
                    print("Nothing selected in browse window. Please try again.")
                    continue
            except Exception as e:
                print(f"GUI browse unavailable ({e}). Please type or paste the path(s) directly.")
                continue
        else:
            raw_paths = parse_input_paths(user_input)

        result = resolve_input_selection(raw_paths)
        if result is not None:
            return result


def prompt_for_width_percent() -> float:
    """
    Prompt the user to choose the 1D barcode width percentage (50 to 150, default 100).
    100% corresponds to the baseline BARCODE_WIDTH_FILL (59% of slot width).
    """
    while True:
        prompt_msg = (
            "\nEnter 1D barcode width percentage (50-150, default 100 for current width): "
        )
        try:
            user_input = input(prompt_msg).strip().rstrip("%").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nOperation cancelled.")
            sys.exit(0)

        if not user_input:
            return 100.0

        try:
            value = float(user_input)
        except ValueError:
            print("[!] Invalid input. Please enter a number between 50 and 150.")
            continue

        if 50 <= value <= 150:
            return value

        print("[!] Value out of range. Please enter a number between 50 and 150.")


def prepare_barcode_image(image_path: Path, autotrim: bool = AUTOTRIM_EXCESS_WHITESPACE) -> Image.Image:
    """
    Load an image, handle transparency cleanly (composite on white background),
    convert to RGB, and optionally trim excess white borders while preserving quiet zones.
    """
    with Image.open(image_path) as raw_img:
        raw_img.seek(0)

        # Handle transparent PNGs cleanly so they do not produce black backgrounds
        if raw_img.mode in ("RGBA", "LA") or (raw_img.mode == "P" and "transparency" in raw_img.info):
            rgba_img = raw_img.convert("RGBA")
            bg = Image.new("RGBA", rgba_img.size, (255, 255, 255, 255))
            composite = Image.alpha_composite(bg, rgba_img)
            img = composite.convert("RGB")
        else:
            img = raw_img.convert("RGB")

    # Autotrim excessive blank border so barcode fits nicely
    if autotrim:
        bg_reference = Image.new("RGB", img.size, (255, 255, 255))
        diff = ImageChops.difference(img, bg_reference)
        bbox = diff.getbbox()
        if bbox:
            left, top, right, bottom = bbox
            # Retain quiet zone padding around barcode
            left = max(0, left - QUIET_ZONE_DOTS)
            top = max(0, top - QUIET_ZONE_DOTS)
            right = min(img.width, right + QUIET_ZONE_DOTS)
            bottom = min(img.height, bottom + QUIET_ZONE_DOTS)
            if right > left and bottom > top:
                img = img.crop((left, top, right, bottom))

    return img


def binarize_image(img: Image.Image, threshold: int = THERMAL_THRESHOLD) -> Image.Image:
    """
    Convert image to pure binary black (0,0,0) and white (255,255,255).
    Eliminates anti-aliased gray pixels, ensuring direct 1:1 thermal head dot burning
    without driver-induced dithering or fuzzy edges.
    """
    gray = img.convert("L")
    table = [0 if i < threshold else 255 for i in range(256)]
    binary_l = gray.point(table, mode="L")
    return binary_l.convert("RGB")


def create_stacked_labels(all_files: list[Path], output_folder: Path, width_percent: float = 100.0):
    """
    Batch barcode images in groups of 3 (Top, Middle, Bottom),
    dynamically resize each image (widening 1D barcodes and preserving 2D QR square ratio),
    draw crisp dotted cut lines between slots,
    apply thermal binarization for maximum print sharpness,
    and save resulting 60mm x 40mm stickers as native 203 DPI (480 x 320 px) PNG files.
    """
    if not all_files:
        print("\n[!] No supported image files to process.")
        return

    print(f"\nFound {len(all_files)} barcode/QR code image(s) to process.")
    output_folder.mkdir(parents=True, exist_ok=True)
    print(f"Output folder: {output_folder}\n")

    # 2. Calculate native thermal dot dimensions (Niimbot B31: 8 dots/mm)
    label_width_dots = mm_to_dots(LABEL_WIDTH_MM)    # 480 dots
    label_height_dots = mm_to_dots(LABEL_HEIGHT_MM)  # 320 dots
    margin_x_dots = mm_to_dots(MARGIN_X_MM)          # 16 dots
    margin_y_dots = mm_to_dots(MARGIN_Y_MM)          # 12 dots
    slot_gap_dots = mm_to_dots(SLOT_GAP_MM)          # 12 dots

    # 3. Calculate slot geometry for 3 stacked barcodes
    usable_width = label_width_dots - (2 * margin_x_dots)  # 448 dots
    total_gaps = (BARCODES_PER_LABEL - 1) * slot_gap_dots  # 24 dots
    usable_height = label_height_dots - (2 * margin_y_dots) - total_gaps  # 272 dots
    slot_height = usable_height // BARCODES_PER_LABEL      # 90 dots

    # Define Top, Middle, Bottom bounding boxes
    slots = []
    for i in range(BARCODES_PER_LABEL):
        slot_top = margin_y_dots + i * (slot_height + slot_gap_dots)
        extra_h = 1 if i == 1 and (usable_height % BARCODES_PER_LABEL == 1) else 0
        slots.append({
            "name": ["Top", "Middle", "Bottom"][i],
            "x": margin_x_dots,
            "y": slot_top,
            "w": usable_width,
            "h": slot_height + extra_h,
        })

    effective_width_fill = BARCODE_WIDTH_FILL * (width_percent / 100.0)
    target_1d_w = int(round(usable_width * effective_width_fill))
    print(f"Printer Target: Niimbot B31 (Direct Thermal | 8 dots/mm | {DPI} DPI)")
    print(f"Label specs:    {LABEL_WIDTH_MM}mm x {LABEL_HEIGHT_MM}mm ({label_width_dots} x {label_height_dots} dots)")
    print(f"Slot capacity:  {usable_width} x {slot_height} dots (Top, Middle, Bottom)")
    print(f"Width boost:    1D Barcodes at {width_percent:g}% ({int(round(effective_width_fill * 100))}% slot width / {target_1d_w} dots wide)")
    print(f"Dotted lines:   Enabled (Clean dashed cut guides between slots)")
    print(f"Optimization:   Thermal Binarization = {THERMAL_BINARIZE} (Threshold={THERMAL_THRESHOLD})\n" + "-" * 68)

    # 4. Group images into chunks of 3
    num_labels = math.ceil(len(all_files) / BARCODES_PER_LABEL)
    label_index = 1

    for chunk_start in range(0, len(all_files), BARCODES_PER_LABEL):
        chunk = all_files[chunk_start:chunk_start + BARCODES_PER_LABEL]

        # Create pure white canvas (480 x 320 dots)
        label_canvas = Image.new("RGB", (label_width_dots, label_height_dots), (255, 255, 255))
        draw = ImageDraw.Draw(label_canvas)

        # Draw clean dotted cutting lines between the slots
        if DRAW_DOTTED_CUT_LINES:
            # Draw cutting guide between Top & Middle, and between Middle & Bottom
            for i in range(BARCODES_PER_LABEL - 1):
                cut_y = slots[i]["y"] + slots[i]["h"] + (slot_gap_dots // 2)
                for x in range(CUT_LINE_MARGIN_DOTS, label_width_dots - CUT_LINE_MARGIN_DOTS, DASH_LENGTH_DOTS + GAP_LENGTH_DOTS):
                    x_end = min(x + DASH_LENGTH_DOTS, label_width_dots - CUT_LINE_MARGIN_DOTS)
                    draw.line([(x, cut_y), (x_end, cut_y)], fill=(0, 0, 0), width=1)

        slot_summary = []
        for slot_idx, image_path in enumerate(chunk):
            slot = slots[slot_idx]
            try:
                img = prepare_barcode_image(image_path)
                orig_w, orig_h = img.size
                aspect_ratio = orig_w / orig_h

                # Determine optimal scaling:
                # If 1D barcode (aspect_ratio >= 1.5): widen to fill 59% of slot width for clean margins.
                # If 2D QR code (aspect_ratio < 1.5): keep 1:1 square aspect ratio so camera scanners decode it!
                if EXPAND_1D_BARCODE_WIDTH and aspect_ratio >= 1.5:
                    new_w = int(round(slot["w"] * effective_width_fill))
                    new_h = slot["h"]
                else:
                    scale = min(slot["w"] / orig_w, slot["h"] / orig_h)
                    new_w = max(1, int(round(orig_w * scale)))
                    new_h = max(1, int(round(orig_h * scale)))

                # High quality resampling
                resized_img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

                # Thermal binarization: converts anti-aliasing to pure solid black/white dots
                if THERMAL_BINARIZE:
                    resized_img = binarize_image(resized_img, THERMAL_THRESHOLD)

                # Center barcode horizontally and vertically inside its slot
                paste_x = slot["x"] + (slot["w"] - new_w) // 2
                paste_y = slot["y"] + (slot["h"] - new_h) // 2

                label_canvas.paste(resized_img, (paste_x, paste_y))
                slot_summary.append(f"{slot['name']}: {image_path.name} ({orig_w}x{orig_h} -> {new_w}x{new_h})")

            except Exception as e:
                print(f"[!] Warning: Failed to process '{image_path.name}': {e}")
                slot_summary.append(f"{slot['name']}: [FAILED: {image_path.name}]")

        # Save label image as 203 DPI PNG with 1:1 hardware dot resolution
        out_filename = f"label_{label_index:03d}.png"
        out_path = output_folder / out_filename
        label_canvas.save(out_path, format="PNG", dpi=(DPI, DPI))

        print(f"[{label_index}/{num_labels}] Saved: {out_filename}")
        for desc in slot_summary:
            print(f"       * {desc}")

        label_index += 1

    print("-" * 68)
    print(f"\n[DONE] Successfully generated {num_labels} Niimbot B31 label(s) for {len(all_files)} barcode(s).")
    print(f"       Output directory: {output_folder}\n")


def main():
    try:
        image_files, output_dir = prompt_for_input()
        width_percent = prompt_for_width_percent()
        create_stacked_labels(image_files, output_dir, width_percent=width_percent)
    except KeyboardInterrupt:
        print("\nAborted by user.")
        sys.exit(0)
    except Exception as err:
        print(f"\n[!] Unexpected error: {err}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
