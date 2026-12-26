"""Plain statements about what the file contains.

Rule for this module: say what was found and what it does not prove. Never say
whether a picture is genuine, manipulated or generated.
"""
from __future__ import annotations

EDITORS = ("photoshop", "lightroom", "gimp", "snapseed", "affinity", "canva", "picsart", "pixelmator",
           "facetune", "capcut", "premiere", "after effects", "final cut", "davinci", "lavf", "handbrake")
CAMERA_TAGS = {"Make", "Model", "LensModel", "ExposureTime", "FNumber", "ISO"}


def observe(result: dict) -> list[dict]:
    tags = result["metadata"]
    out: list[dict] = []

    def add(title: str, text: str) -> None:
        out.append({"title": title, "text": text})

    def values(*names: str) -> list[str]:
        seen: list[str] = []
        for t in tags:
            if t["tag"] in names and t["value"].strip() and t["value"] not in seen:
                seen.append(t["value"])
        return seen

    device = " ".join(values("Make")[:1] + values("Model")[:1])
    if device:
        add(f"Device recorded: {device}", "Metadata can be edited or copied from another file.")
    elif not any(t["tag"] in CAMERA_TAGS for t in tags):
        add("No camera data", "Most platforms and messengers remove it on upload, and screenshots never have it. "
            "Its absence says nothing about whether the picture is genuine. Ask the source for the original file.")

    taken = [v for v in values("DateTimeOriginal", "CreationDate") if not v.startswith("0000")]
    if taken:
        add(f"Capture time recorded: {taken[0]}", "This is the device clock, which can be wrong. "
            "Without an offset the time zone is unknown.")
    elif result["kind"] == "video":
        made = [v for v in values("CreateDate", "MediaCreateDate", "DateTimeOriginal") if not v.startswith("0000")]
        if made:
            add(f"Creation time recorded: {made[0]}", "Usually UTC, but some devices write local time. "
                "Re-encoding can replace it with the time of export.")

    if result["gps"]:
        g = result["gps"]
        add(f"Coordinates recorded: {g['lat']}, {g['lon']}", "Compare them with what the picture shows. "
            "They may also reveal where the source lives or works, so think before you share the file or this record.")

    software = values("Software", "CreatorTool", "HistorySoftwareAgent", "Encoder", "HandlerVendorID")
    edited = [s for s in software if any(e in s.lower() for e in EDITORS)]
    if edited:
        add(f"Software recorded: {', '.join(edited[:3])}", "The file was saved or re-encoded with this software. "
            "That includes harmless steps such as cropping, exporting or a platform's own processing.")

    if any(t["group"].startswith(("JUMBF", "C2PA", "CBOR")) for t in tags):
        add("Content Credentials (C2PA) found", "The file carries a provenance record. This tool shows the fields "
            "but does not check the signature. Use a C2PA validator for that.")

    source = " ".join(values("DigitalSourceType", "DigitalSourceFileType")).lower()
    # C2PA actions keep the same value in nested fields, so search those groups as well
    source += " ".join(t["value"] for t in tags if t["group"].startswith(("JUMBF", "CBOR"))).lower()
    if "trainedalgorithmicmedia" in source:
        add("Declared as AI-generated", "A field in the file says that all or part of it was made with a generative "
            "model. The field is a declaration by the software and can be added or removed.")

    thumb, media = result.get("thumbnail"), result.get("media") or {}
    if thumb and media.get("width"):
        a, b = thumb["width"] / thumb["height"], media["width"] / media["height"]
        if abs(a - b) / b > .03:
            add("Embedded thumbnail has a different shape", "Compare the two pictures. The image may have been cropped "
                "after capture, but many cameras simply store 4:3 thumbnails with black bars.")
    return out
