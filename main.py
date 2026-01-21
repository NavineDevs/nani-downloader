"""
=====================================================
                NANI DOWNLOADER
=====================================================
"""

import queue
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
import typer
import inquirer
from bs4 import BeautifulSoup
from lxml import etree

# ===================== CONFIG ===================== #

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/44.0.2403.157 Safari/537.36"
    ),
    "Accept-Language": "en-US, en;q=0.5",
}

MAX_THREADS = 5
DOWNLOAD_QUEUE = queue.Queue()

# ===================== UI ===================== #

def banner():
    print(
        """
╔══════════════════════════════════════╗
║          NANI DOWNLOADER              ║
╚══════════════════════════════════════╝
"""
    )

# ===================== HELPERS ===================== #

def convert_size(size_str: str) -> float:
    size_str = size_str.replace(",", "").upper().strip()
    if "GB" in size_str:
        return float(size_str.replace("GB", "")) * 1024
    if "MB" in size_str:
        return float(size_str.replace("MB", ""))
    return 0.0

def convert_date(date_str: str) -> datetime:
    try:
        return datetime.strptime(date_str, "%m/%d/%y")
    except ValueError:
        return datetime.min

def save_links_to_file(links, output_file="links.txt"):
    try:
        with open(output_file, "w", encoding="utf-8") as f:
            for url, _, filename in links:
                f.write(f"{url}|{filename}\n" if filename else f"{url}\n")
        print(f"\n[✓] Saved {len(links)} links → {output_file}")
    except Exception as e:
        print(f"[✗] Failed to save links: {e}")

def sort_key(item):
    try:
        return int(item[1])
    except ValueError:
        return float("inf")

# ===================== NAMING ===================== #

def custom_names():
    print("\nDefault format:")
    print("<anime> - <type><ep> [uploader]\n")
    template = input(
        "Custom template (Enter for default)\n"
        "Available:\n"
        "{anime_name}, {type}, {episode_number}, "
        "{size}, {uploader}, {upload_date}\n> "
    )
    if template and "{episode_number}" not in template:
        print("⚠ Episode number is required.")
        return ""
    return template

def format_filename(template, anime, typ, ep, info, totals, ext):
    ep_full = ep.zfill(len(str(totals[typ])))
    size, uploader, date = info[1], info[3], info[4]
    if not template:
        return f"{anime} - {typ}{ep_full} [{uploader}]{ext}"
    return (
        template.format(
            anime_name=anime,
            type=typ,
            episode_number=ep_full,
            size=size,
            uploader=uploader,
            upload_date=date,
        )
        + ext
    )

# ===================== CORE ===================== #

def process_link(choice, link, name_template, total_eps):
    try:
        response = requests.get(link, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(response.content, "html.parser")
        dom = etree.HTML(str(soup))
        entries = dom.xpath('//div[contains(@class,"c_h2") or contains(@class,"c_h2b")]')
        if not entries:
            return
        if choice == "Biggest Size":
            entries.sort(key=lambda d: convert_size(d.xpath(".//b/text()")[1]))
        elif choice == "Most Downloaded":
            entries.sort(key=lambda d: int(d.xpath(".//b/text()")[2]))
        else:
            entries.sort(key=lambda d: convert_date(d.xpath(".//b/text()")[4]))
        best = entries[-1]
        info = best.xpath(".//b/text()")
        links = best.xpath(".//a/@href")
        ep_num = link.split("/")[-1]
        ep_type = link.split("/")[-2]
        if len(links) < 2 or "tokyoinsider" not in links[1]:
            DOWNLOAD_QUEUE.put([f"INVALID | {ep_type}:{ep_num}", ep_num, None])
            return
        download_url = links[1]
        filename = None
        if name_template != "0":
            anime_name = link.split("/")[-3].replace(":", "")
            ext = download_url[-4:]
            filename = format_filename(
                name_template,
                anime_name,
                ep_type,
                ep_num,
                info,
                total_eps,
                ext,
            )
        DOWNLOAD_QUEUE.put([download_url, ep_num, filename])
        print(f"[✓] {ep_type.upper()} {ep_num}")
    except Exception as e:
        print(f"[✗] Failed {link}: {e}")

def fetch_downloads(choice, links, name_template, total_eps):
    with ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
        executor.map(
            lambda l: process_link(choice, l, name_template, total_eps),
            links,
        )
    results = []
    while not DOWNLOAD_QUEUE.empty():
        results.append(DOWNLOAD_QUEUE.get())
    results.sort(key=sort_key)
    save_links_to_file(results)

def append_links(range_vals, episodes, links):
    start, end = map(int, range_vals)
    for i in range(start, end + 1):
        links.append(
            "https://www.tokyoinsider.com"
            + episodes[-i].xpath("./@href")[0]
        )

# ===================== ENTRY ===================== #

def main():
    banner()
    url = input("[?] Enter anime URL example:[https://www.tokyoinsider.com/F/One_Piece_(TV)]: ").strip()
    print("\n[+] Initializing downloader...")
    print("[+] Fetching anime page...\n")

    page = requests.get(url, headers=HEADERS)
    dom = etree.HTML(page.text)
    all_eps = dom.xpath('//*[contains(@class,"download-link")]')

    categories = {
        "episode": "Episodes",
        "ova": "OVAs",
        "special": "Specials",
        "movie": "Movies",
    }

    links = []
    totals = {}

    for key, label in categories.items():
        items = [e for e in all_eps if key in e.xpath(".//em/text()")]
        totals[key] = len(items)
        if items:
            choice = typer.prompt(
                f"{len(items)} {label} found (0 = skip)",
                default=f"1-{len(items)}",
            )
            if choice != "0":
                append_links(choice.split("-"), items, links)

    sort_choice = inquirer.list_input(
        "Download preference",
        choices=["Biggest Size", "Most Downloaded", "Latest"],
    )

    name_choice = input("\nCustom filenames? (y/n): ").lower()
    name_template = custom_names() if name_choice in ("y", "yes") else "0"

    print("\n[+] Processing downloads...\n")
    fetch_downloads(sort_choice, links, name_template, totals)

if __name__ == "__main__":
    main()
