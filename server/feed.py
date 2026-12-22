"""面向授权程序的 RSS 2.0 摘要，只含原文标题、链接和稳定标识。"""

import re
from xml.etree import ElementTree as ET

from fastapi import Response


def rss(url, items):
    document = ET.Element("rss", version="2.0")
    channel = ET.SubElement(document, "channel")
    ET.SubElement(channel, "title").text = "AI 与计算产业"
    ET.SubElement(channel, "link").text = url
    ET.SubElement(channel, "description").text = "按发现时间倒序排列的最新原文"
    for item in items:
        if not item["url"]:
            continue
        node = ET.SubElement(channel, "item")
        title = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", item["title"])
        ET.SubElement(node, "title").text = title
        ET.SubElement(node, "link").text = item["url"]
        ET.SubElement(node, "guid", isPermaLink="false").text = item["id"]
    return Response(
        ET.tostring(document, encoding="utf-8", xml_declaration=True),
        media_type="application/rss+xml", headers={"Cache-Control": "private, no-store"},
    )
