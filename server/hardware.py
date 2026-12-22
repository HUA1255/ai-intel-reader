"""按厂商的固定订阅标注硬件主题。标题、标签只用于分类，不能推断业绩数据。"""

import re
from urllib.parse import urlsplit

from .publishers import DATACENTER, DEVELOPER, HARDWARE, NETWORK
from .software import canonical_link

VENDORS = {
    "nvidia": "NVIDIA", "sk-hynix": "SK hynix", "amd": "AMD", "intel": "Intel",
    "cisco": "Cisco", "dell": "Dell",
}
BY_FEED = {url: publisher for publisher in HARDWARE for url in publisher.feeds}
TOPICS = {
    "GPU": r"\b(?:gpus?|rtx|geforce|cuda|radeon|instinct|blackwell)\b|显卡",
    "CPU": r"\b(?:cpus?|epyc|ryzen|xeon)\b|中央处理器",
    "计算": r"\b(?:comput(?:e|ing)|supercomput\w*|processors?|accelerators?|inference)\b|计算|芯片",
    "HBM": r"\bhbm\w*\b|高带宽内存",
    "存储": r"\b(?:storage|memory|[glp]*ddr\w*|[dg]?ram|ssds?|nand|flash|nvme)\b|存储|内存",
    "网络": r"\b(?:networks?|networking|interconnects?|ethernet|infiniband|nvlink|switches|rdma)\b|网络|互联",
    "服务器": r"\b(?:servers?|poweredge|ucs|proliant|dgx)\b|服务器",
    "数据中心": r"\b(?:data[ -]?cent(?:er|re)s?|ai factor(?:y|ies))\b|数据中心",
}


def hardware_publisher(entry):
    return BY_FEED.get((entry.get("feed") or {}).get("feed_url"))


def hardware_key(entry):
    if not hardware_publisher(entry):
        return None
    try:
        url = urlsplit(entry["url"])
    except ValueError:
        return None
    if url.scheme in {"http", "https"} and url.hostname:
        return canonical_link(url).geturl()


def category(title, origin):
    if re.search(r"\b(?:financial results|earnings|quarterly results|revenue)\b|业绩|财报|营收", title, re.I):
        return "业绩"
    if re.search(r"\b(?:unveils?|launch(?:es)?|introduc(?:es|ing)|availability|showcases?)\b|推出|新品", title, re.I):
        return "产品"
    if origin == DEVELOPER or re.search(r"\b(?:how to|guide|architecture|benchmark\w*)\b|技术|架构", title, re.I):
        return "技术"
    return "动态"


def describe_hardware(entry, fields):
    publisher = hardware_publisher(entry)
    if not publisher:
        return
    origin = fields["origins"][0]
    fields["origins"] = entry.get("hardware_origins", [origin])
    vendor = VENDORS[publisher.name]
    label = category(entry["title"], origin)
    text = " ".join([entry["title"], *(entry.get("tags") or [])])
    topics = {name for name, pattern in TOPICS.items() if re.search(pattern, text, re.I)}
    if topics & {"GPU", "CPU"}:
        topics.add("计算")
    if "HBM" in topics:
        topics.add("存储")
    if origin == NETWORK:
        topics.add("网络")
    if origin == DATACENTER:
        topics.add("数据中心")
    if publisher.name == "sk-hynix":
        topics.add("SK 海力士")
    fields.update(
        vendor=vendor, topics=[label, *sorted(topics)], original_title=entry["title"],
        title=f"【{vendor} · {label}】{entry['title']}",
    )
