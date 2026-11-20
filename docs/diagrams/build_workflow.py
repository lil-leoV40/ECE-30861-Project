"""Compose the workflow SVG; edit each function independently.

Uses only Python's standard library. The baseline contains the unmodified
vector export of the supplied PDF. No PDF reader is needed for later builds.

Run from any directory: python path/to/docs/diagrams/build_workflow.py
Edit audio_embedding(), audio_detection(), or video_workflow() independently.
The original image labels, geometry, and even existing typos are intentionally
preserved. No application behavior is changed by this documentation artifact.
Video models origin/feature/watermark at 5214168, inspected without merging it.
"""
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)


def node(parent, tag, **attributes):
    return ET.SubElement(parent, f"{{{NS}}}{tag}", {
        key.replace("_", "-"): str(value) for key, value in attributes.items()
    })


def text(parent, x, y, lines, size=11, fill="#18202a", bold=False):
    element = node(parent, "text", x=x, y=y, text_anchor="middle",
                   font_family="Arial, sans-serif", font_size=size, fill=fill,
                   font_weight="bold" if bold else "normal")
    for index, line in enumerate(lines):
        node(element, "tspan", x=x, dy=0 if index == 0 else size * 1.3).text = line


def box(parent, x, y, width, height, lines, fill="white", size=11, rounded=False):
    node(parent, "rect", x=x, y=y, width=width, height=height,
         rx=16 if rounded else 3, fill=fill, stroke="#424b55", stroke_width=1.2)
    text(parent, x + width / 2, y + height / 2 - (len(lines)-1)*size*.65 + size*.32,
         lines, size=size)


def arrow(parent, points, label=None, lx=0, ly=0, head=True):
    line = node(parent, "polyline", points=" ".join(f"{x},{y}" for x, y in points),
                fill="none", stroke="#424b55", stroke_width=1.2)
    if head:
        line.set("marker-end", "url(#workflow-arrow)")
    if label:
        text(parent, lx, ly, [label], size=10, bold=True)


def decision(parent, x, y, width, height, lines):
    node(parent, "polygon",
         points=f"{x+width/2},{y} {x+width},{y+height/2} {x+width/2},{y+height} {x},{y+height/2}",
         fill="#e4f0ff", stroke="#424b55", stroke_width=1.2)
    text(parent, x+width/2, y+height/2-(len(lines)-1)*6.5+3.5, lines, size=10)


def audio_embedding(root):
    group = node(root, "g", id="audio-embedding")
    node(group, "rect", x=517, y=304, width=414, height=1135,
         rx=2, fill="#efffef", stroke="#424b55", stroke_width=2)
    arrow(group, [(724, 275), (724, 326)])
    box(group, 554, 326, 340, 44,
        ["Audio input (WAV or MP3):", "POST /watermark-jobs"], rounded=True)
    arrow(group, [(724, 370), (675, 370), (675, 385)])
    decision(group, 555, 385, 240, 60,
             ["Are the audio file and", "request valid?"])
    arrow(group, [(795, 415), (815, 415)], "No", 804, 407)
    box(group, 815, 396, 106, 38, ["400:", "Invalid input"], size=10, rounded=True)
    arrow(group, [(675, 445), (675, 470)], "Yes", 690, 461)
    decision(group, 555, 470, 240, 60,
             ["Is file size outside", "the accepted range?"])
    arrow(group, [(795, 500), (815, 500)], "Yes", 804, 492)
    box(group, 815, 481, 106, 38, ["413:", "File too large"], size=10, rounded=True)
    arrow(group, [(675, 530), (675, 555)], "No", 689, 546)
    decision(group, 555, 555, 240, 60,
             ["Is this file", "PCM WAV or MP3?"])
    arrow(group, [(795, 585), (815, 585)], "No", 804, 577)
    box(group, 815, 566, 106, 38, ["415: Unsupported", "format"], size=9, rounded=True)
    arrow(group, [(675, 615), (675, 632), (724, 632), (724, 645)], "Yes", 690, 628)
    box(group, 554, 645, 340, 44,
        ["Queue watermarking job", "202 + job ID"])
    arrow(group, [(724, 689), (724, 710)])
    box(group, 554, 710, 340, 44,
        ["Job: processing", "Decode audio to 44.1 kHz PCM WAV"])
    arrow(group, [(724, 754), (724, 775)])
    decision(group, 594, 775, 260, 60,
             ["Is the application's watermark", "already present?"])
    arrow(group, [(594, 805), (540, 805), (540, 850), (620, 850), (620, 865)],
          "Yes", 565, 841)
    arrow(group, [(854, 805), (907, 805), (907, 850), (824, 850), (824, 865)],
          "No", 880, 841)
    box(group, 535, 865, 170, 64,
        ["Copy original audio", "without re-encoding"], size=11)
    box(group, 735, 865, 178, 80,
        ["Process audio and save result", "(Embed using audiowmark;", "save WAV or encode MP3)"], size=10)
    arrow(group, [(620, 929), (620, 965), (724, 965)], head=False)
    arrow(group, [(824, 945), (824, 965), (724, 965)], head=False)
    arrow(group, [(724, 965), (724, 980)])
    box(group, 554, 980, 340, 48,
        ["Detect the watermark", "in the saved output"])
    arrow(group, [(724, 1028), (724, 1045)])
    decision(group, 594, 1045, 260, 65,
             ["Does the detected message match", "the application's watermark?"])
    arrow(group, [(594, 1077), (540, 1077), (540, 1120), (620, 1120), (620, 1135)],
          "Yes", 567, 1112)
    arrow(group, [(854, 1077), (907, 1077), (907, 1120), (824, 1120), (824, 1135)],
          "No", 879, 1112)
    box(group, 535, 1135, 170, 48, ["Mark job completed", "and enable download"],
        fill="#dff3df", size=10)
    box(group, 735, 1135, 178, 48, ["Mark job failed", "and block download"],
        fill="#ffe8e5", size=10)
    arrow(group, [(620, 1183), (620, 1195), (724, 1195)], head=False)
    arrow(group, [(824, 1183), (824, 1195), (724, 1195)], head=False)
    arrow(group, [(724, 1195), (724, 1205)])
    box(group, 554, 1205, 340, 45,
        ["Check job status", "GET /watermark-jobs/{id}"])
    arrow(group, [(724, 1250), (724, 1270)])
    decision(group, 609, 1270, 230, 60, ["Job status?"])
    arrow(group, [(609, 1300), (530, 1300), (530, 1227), (554, 1227)])
    text(group, 566, 1268, ["Queued /", "Processing"], size=9)
    arrow(group, [(839, 1300), (852, 1300)], "Failed", 866, 1268)
    box(group, 852, 1278, 69, 45, ["Display", "job error"], size=10, rounded=True)
    arrow(group, [(724, 1330), (724, 1363)], "Completed", 759, 1350)
    box(group, 554, 1363, 340, 56,
        ["Download processed audio:", "GET /watermark-jobs/{id}/result", "200: Success / 404: Not found"],
        size=10, rounded=True)


def audio_detection(root):
    group = node(root, "g", id="audio-detection")
    arrow(group, [(1715, 389), (1715, 413), (1750, 413), (1750, 428)],
          "Audio", 1736, 405)
    decision(group, 1610, 428, 280, 65,
             ["Is the WAV or MP3", "audio input valid?"])
    arrow(group, [(1750, 493), (1750, 535)], "Yes", 1767, 516)
    arrow(group, [(1610, 460), (1591, 460), (1591, 720), (1610, 720)],
          "No", 1598, 452)
    box(group, 1610, 695, 280, 50,
        ["Return input error", "400 / 413 / 415"], size=11, rounded=True)
    box(group, 1610, 535, 280, 48,
        ["Decode audio to", "44.1 kHz PCM WAV"])
    arrow(group, [(1750, 583), (1750, 604)])
    box(group, 1610, 604, 280, 65,
        ["Recover watermark using audiowmark", "and compare with the", "application's expected message"], size=11)
    arrow(group, [(1890, 636), (1907, 636), (1907, 785), (1750, 785), (1750, 975)])
    text(group, 1868, 799, ["HTTP 200"], size=10)


def video_workflow(root):
    group = node(root, "g", id="video-embedding")
    node(group, "rect", x=954, y=304, width=400, height=1356,
         rx=2, fill="#fffde7", stroke="#424b55", stroke_width=2)
    arrow(group, [(1093, 275), (1093, 315), (1154, 315), (1154, 326)])
    box(group, 980, 326, 350, 44,
        ["Video input (MP4):", "POST /watermark-jobs"], rounded=True)
    arrow(group, [(1154, 370), (1130, 370), (1130, 385)])
    decision(group, 1000, 385, 260, 55,
             ["Are the video file and", "survey fields valid?"])
    arrow(group, [(1260, 412), (1275, 412)], "No", 1268, 404)
    box(group, 1275, 393, 70, 40, ["400:", "Invalid input"], size=9, rounded=True)
    arrow(group, [(1130, 440), (1130, 460)], "Yes", 1145, 455)
    decision(group, 1000, 460, 260, 55,
             ["Is file size outside", "the accepted range?"])
    arrow(group, [(1260, 487), (1275, 487)], "Yes", 1267, 479)
    box(group, 1275, 468, 70, 40, ["413: File", "too large"], size=9, rounded=True)
    arrow(group, [(1130, 515), (1130, 535)], "No", 1143, 530)
    decision(group, 1000, 535, 260, 65,
             ["Is the MP4 within", "supported video limits?"])
    arrow(group, [(1260, 567), (1275, 567)], "No", 1268, 559)
    box(group, 1275, 547, 70, 42, ["400 / 415:", "Input error"], size=9, rounded=True)
    arrow(group, [(1130, 600), (1130, 615), (1154, 615), (1154, 630)],
          "Yes", 1146, 612)
    box(group, 980, 630, 350, 44, ["Queue watermarking job", "202 + job ID"])
    arrow(group, [(1154, 674), (1154, 695)])
    box(group, 980, 695, 350, 55,
        ["Job: processing", "Embed the survey watermark", "in each video frame"], size=11)
    arrow(group, [(1154, 750), (1154, 770)])
    decision(group, 1024, 770, 260, 60,
             ["Does the video contain", "an audio track?"])
    arrow(group, [(1154, 830), (1154, 855)], "Yes", 1171, 846)
    box(group, 1000, 855, 308, 50,
        ["Extract audio and attempt", "watermark embedding with audiowmark"])
    arrow(group, [(1154, 905), (1154, 930)])
    arrow(group, [(1024, 800), (970, 800), (970, 957), (980, 957)],
          "No", 991, 791)
    box(group, 980, 930, 350, 60,
        ["Encode final MP4; retain audio if present", "Use original sound when optional", "audio marking does not verify"], size=11)
    arrow(group, [(1154, 990), (1154, 1010)])
    box(group, 980, 1010, 350, 44,
        ["Check final video properties", "and detect its watermarks"])
    arrow(group, [(1154, 1054), (1130, 1054), (1130, 1070)])
    decision(group, 1000, 1070, 260, 60,
             ["Does the visual payload", "match the expected survey?"])
    arrow(group, [(1260, 1100), (1275, 1100)], "No", 1268, 1092)
    box(group, 1275, 1070, 70, 60,
        ["Mark job", "failed; block", "download"], fill="#ffe8e5", size=9)
    arrow(group, [(1130, 1130), (1130, 1150)], "Yes", 1146, 1145)
    decision(group, 1000, 1150, 260, 75,
             ["Is audio verification required?", "Non-silent source audio;", "video >= 5 seconds"])
    arrow(group, [(1130, 1225), (1130, 1250)], "Yes", 1146, 1242)
    decision(group, 1000, 1250, 260, 60,
             ["Is the application's audio", "watermark detected?"])
    arrow(group, [(1260, 1280), (1310, 1280), (1310, 1130)],
          "No", 1282, 1271)
    arrow(group, [(1000, 1187), (975, 1187), (975, 1340), (1154, 1340)],
          "No", 984, 1178, head=False)
    arrow(group, [(1130, 1310), (1130, 1340), (1154, 1340)],
          "Yes", 1147, 1327, head=False)
    arrow(group, [(1154, 1340), (1154, 1360)])
    box(group, 980, 1360, 350, 45,
        ["Mark job completed", "and enable download"], fill="#dff3df")
    arrow(group, [(1310, 1130), (1340, 1130), (1340, 1420), (1154, 1420)], head=False)
    arrow(group, [(1154, 1405), (1154, 1420)], head=False)
    arrow(group, [(1154, 1420), (1154, 1430)])
    box(group, 980, 1430, 350, 45,
        ["Check job status", "GET /watermark-jobs/{id}"])
    arrow(group, [(1154, 1475), (1154, 1495)])
    decision(group, 1024, 1495, 240, 60, ["Job status?"])
    arrow(group, [(1024, 1525), (970, 1525), (970, 1452), (980, 1452)])
    text(group, 997, 1490, ["Queued /", "Processing"], size=9)
    arrow(group, [(1264, 1525), (1275, 1525)], "Failed", 1308, 1490)
    box(group, 1275, 1503, 70, 45, ["Display", "job error"], size=10, rounded=True)
    arrow(group, [(1144, 1555), (1144, 1575), (1154, 1575), (1154, 1590)],
          "Completed", 1181, 1572)
    box(group, 980, 1590, 350, 55,
        ["Download processed video:", "GET /watermark-jobs/{id}/result", "200: Success / 404: Not found"],
        size=10, rounded=True)

    group = node(root, "g", id="video-detection")
    arrow(group, [(2008, 389), (2008, 428)])
    decision(group, 1928, 428, 180, 60, ["Is the MP4", "input valid?"])
    arrow(group, [(2018, 488), (2018, 530)], "Yes", 2035, 514)
    arrow(group, [(2108, 458), (2142, 458), (2142, 530)],
          "No", 2125, 450)
    box(group, 2095, 530, 98, 50, ["Return", "input error"], size=10, rounded=True)
    box(group, 1935, 530, 150, 65,
        ["Sample up to five frames", "and recover the", "visual survey payload"], size=10)
    arrow(group, [(2010, 595), (2010, 615)])
    box(group, 1935, 615, 150, 65,
        ["If audio is present,", "extract it and detect", "the audio watermark"], size=10)
    arrow(group, [(2010, 680), (2010, 700)])
    decision(group, 1928, 700, 180, 75,
             ["Is audio verification", "required? Non-silent,", "video >= 5 seconds"])
    arrow(group, [(2018, 775), (2018, 805)], "Yes", 2035, 794)
    box(group, 1935, 805, 150, 50,
        ["Require both visual", "and audio detection"], size=10)
    arrow(group, [(1928, 737), (1920, 737), (1920, 885), (1935, 885)],
          "No", 1917, 727)
    box(group, 1935, 862, 150, 46,
        ["Require visual detection", "Report audio separately"], size=10)
    arrow(group, [(2085, 830), (2100, 830), (2100, 940), (1750, 940)], head=False)
    arrow(group, [(2010, 908), (2010, 940), (1750, 940)], head=False)
    arrow(group, [(1750, 940), (1750, 975)])


def build():
    root = ET.Element(f"{{{NS}}}svg", {
        "viewBox": "0 0 2250 1690", "width": "2250", "height": "1690",
        "role": "img", "aria-labelledby": "diagram-title diagram-description",
    })
    node(root, "title", id="diagram-title").text = "System workflow: image, audio, and MP4 video"
    node(root, "desc", id="diagram-description").text = (
        "Image embedding and image detection artwork is preserved from the supplied PDF. "
        "Audio uses audiowmark with final encoded-output verification. "
        "Video models feature/watermark commit 5214168, not merged into this checkout."
    )
    node(root, "rect", width=2250, height=1690, fill="white")
    definitions = node(root, "defs")
    marker = node(definitions, "marker", id="workflow-arrow", markerWidth=7,
                  markerHeight=7, refX=6, refY=3.5, orient="auto")
    node(marker, "path", d="M0,0 L7,3.5 L0,7 Z", fill="#424b55")
    clips = node(definitions, "clipPath", id="preserved-image-artwork")
    # Preserve the original image panel, image detection branch, common entry,
    # format chooser, and result display. Audio/video are independent new layers.
    for x, y, width, height in [
        (0, 0, 2250, 300), (0, 300, 510, 825),
        (1410, 300, 700, 100), (1420, 400, 158, 200),
        (1498, 600, 3, 185), (1498, 783, 92, 4),
        (1658, 975, 195, 45),
    ]:
        node(clips, "rect", x=x, y=y, width=width, height=height)
    node(root, "rect", x=1378, y=309, width=834, height=650,
         fill="#f0f1f3", stroke="#424b55", stroke_width=2)
    baseline = ET.parse(HERE / "source" / "phase2-baseline.svg").getroot()
    original = node(root, "g", id="original-image-and-shared-artwork",
                    clip_path="url(#preserved-image-artwork)")
    for child in baseline:
        original.append(child)
    # Reconnect the unchanged image detection branch to the common result node.
    arrow(root, [(1590, 785), (1750, 785), (1750, 975)])
    audio_embedding(root)
    audio_detection(root)
    video_workflow(root)
    ET.indent(root)
    target = HERE / "system-workflow.svg"
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    print(target)


if __name__ == "__main__":
    build()
