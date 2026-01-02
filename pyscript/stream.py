import requests  # type: ignore[import-untyped]
from bs4 import BeautifulSoup, SoupStrainer, Tag  # type: ignore[attr-defined]
import random
import re
from PIL import Image
import os
import subprocess
import urllib
from typing import Dict, Optional
import numpy as np
from urllib.parse import urljoin, urlparse
import logging

try:
    # Try to use pyscript's decorators and log
    pyscript_executor  # noqa: F821
    service  # noqa: F821
    log  # noqa: F821
except NameError:
    # Running locally - provide no-op decorators and standard logging

    def pyscript_executor(func):
        """No-op decorator for local execution"""
        return func

    def service(**decorator_kwargs):
        """No-op decorator for local execution"""

        def decorator(func):
            return func

        # Handle both @service and @service(...) syntax
        if len(decorator_kwargs) == 0 and callable(
            decorator_kwargs.get("supports_response", None)
        ):
            return decorator_kwargs["supports_response"]
        return decorator

    # Use standard Python logging
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
    )
    log = logging.getLogger(__name__)


URL = "https://thetvapp.to"
TEAMS = {
    "thetvapp": {
        "New York Yankees": "new-york-yankees",
        "Oklahoma City Thunder": "oklahoma-city-thunder",
        "Seattle Seahawks": "seattle-seahawks",
    },
    "sportyhunter": {},
    "vivatops": {},
}
QUALITIES = ["sd", "hd", "auto"]

UNSUPPORTED_EMBEDS = [
    "emb.apl385.me",
]


def extract_video_urls(webpage_url: str, quality: str = "hd") -> Optional[str]:
    """
    Extracts HLS video stream URL from supported streaming sites.

    Supported sites:
    - thetvapp.to
    - sportyhunter.com

    Args:
        webpage_url: The URL of the webpage to scrape
        quality: Video quality preference ('hd' or 'sd') - only applies to thetvapp.to

    Returns:
        Video URL string or None if no video found
    """
    if "thetvapp.to" in webpage_url:
        retries = 5
        for _ in range(retries):
            stream = _extract_thetvapp(webpage_url, quality)
            if stream is None:
                return None
            valid = validate_m3u8_url(stream)
            if valid:
                valid = validate_thetvapp_feed(stream)
                if valid:
                    break
    elif "sportyhunter.com" in webpage_url:
        stream = _extract_sportyhunter(webpage_url)
        if stream is None:
            return None
        valid = validate_m3u8_url(stream)
    elif "vivatops.top" in webpage_url:
        stream = _extract_vivatops(webpage_url)
        if stream is None:
            return None
        valid = validate_m3u8_url(stream)

    else:
        log.warning(f"Unsupported site: {webpage_url}")
        return None

    if valid:
        return stream
    else:
        log.warning(f"Invalid m3u8 stream: {stream}")
        return None


@pyscript_executor  # noqa: F821
def _make_request(
    url: str, referer: str = None, timeout: int = 2, cookies=None, params=None
) -> requests.Response:
    """Helper function to make HTTP requests with consistent headers"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    if referer:
        headers["Referer"] = referer
    return requests.get(
        url, headers=headers, timeout=timeout, cookies=cookies, params=params
    )


def _extract_thetvapp(webpage_url: str, quality: str) -> Optional[str]:
    """Extract HLS stream from thetvapp.to"""
    try:
        response = _make_request(webpage_url, timeout=5)
        if response.status_code != 200:
            return None

        soup = BeautifulSoup(response.content, "html.parser")
        stream_element = soup.find(id="stream_name")
        if not stream_element or "name" not in stream_element.attrs:
            return None

        stream_name = stream_element.attrs["name"]

        # Try requested quality first, then fallback
        for q in [quality, "hd" if quality == "sd" else "sd"]:
            token_url = f"https://thetvapp.to/token/{stream_name}"
            stream_response = _make_request(
                token_url, params={"quality": q}, cookies=response.cookies, timeout=5
            )

            if stream_response.status_code == 200:
                data = stream_response.json()
                if "url" in data:
                    stream_url = data["url"]
                    # Randomize CDN server (v1-v18)
                    if re.search(r"^https://v\d{1,2}\.thetvapp\.to", stream_url):
                        stream_url = re.sub(
                            r"^https://v\d{1,2}\.thetvapp\.to",
                            f"https://v{random.randint(1, 18)}.thetvapp.to",
                            stream_url,
                        )
                    return stream_url

        return None
    except Exception as e:
        log.warning(f"Error extracting from thetvapp: {e}")
        return None


def _extract_sportyhunter(webpage_url: str) -> Optional[str]:
    """Extract HLS stream from sportyhunter.com - follows nested iframes

    Dynamically detects available servers from the page and tries each one
    """
    # First, get the page to detect available servers
    try:
        response = _make_request(webpage_url, timeout=5)

        # Extract available server indices from eidx links
        eidx_values = re.findall(r"eidx=(\d+)", response.text)
        available_servers = sorted(set([int(x) for x in eidx_values]))

        # If no servers found in links, try default (no eidx param) only
        if not available_servers:
            available_servers = [0]

        # Always include the original URL (no eidx) if not already present
        if 0 not in available_servers:
            available_servers.insert(0, 0)

        print(f"Available servers: {available_servers}")

    except Exception as e:
        log.warning(f"Error extracting from sportyhunter: {e}")
        return None

    # Try each available server
    for server_idx in available_servers:
        print(f"  Trying server {server_idx}...", end=" ", flush=True)

        # Build URL with server parameter
        if server_idx == 0:
            # Try original URL without eidx param
            base_url = re.sub(r"[?&]eidx=\d+", "", webpage_url)
            test_url = base_url
        else:
            # Add or update eidx parameter
            base_url = re.sub(r"[?&]eidx=\d+", "", webpage_url)
            separator = "&" if "?" in base_url else "?"
            test_url = f"{base_url}{separator}eidx={server_idx}"

        try:
            response = _make_request(test_url, timeout=5)

            # Find all iframes
            iframe_pattern = r'<iframe[^>]+src=["\']([^"\']+)["\']'
            iframes = re.findall(iframe_pattern, response.text, re.IGNORECASE)

            if not iframes:
                print("no iframes")
                continue

            print(f"{len(iframes)} iframe(s)", flush=True)

            for iframe_url in iframes:
                if not iframe_url.startswith("http"):
                    iframe_url = urljoin(test_url, iframe_url)

                # Skip unsupported embed providers
                skip_embed = False
                for domain in UNSUPPORTED_EMBEDS:
                    if domain in iframe_url:
                        skip_embed = True
                        break
                if skip_embed:
                    embed_domain = urlparse(iframe_url).netloc
                    print(f"    Skipping unsupported: {embed_domain}")
                    continue

                print(
                    f"    Following iframe: {urlparse(iframe_url).netloc}...",
                    end=" ",
                    flush=True,
                )

                # Follow up to 4 levels of nested iframes with timeout
                try:
                    video_url = _follow_nested_iframes(
                        iframe_url, test_url, max_depth=4
                    )
                    if video_url:
                        valid = validate_m3u8_url(video_url)
                        if not valid:
                            continue
                        else:
                            print("✓ Found video!")
                            if server_idx != available_servers[0]:
                                print(f"Found video on server {server_idx}")
                            return video_url
                    else:
                        print("no video")
                except requests.exceptions.Timeout:
                    log.warning("timeout")
                    continue
                except Exception as e:
                    log.warning(f"error: {str(e)[:30]}")
                    continue

        except requests.exceptions.Timeout:
            log.warning(f"timeout")
            continue
        except Exception as e:
            log.warning(f"error: {str(e)[:30]}")
            continue  # Try next server

    return None


def _extract_vivatops(webpage_url: str) -> Optional[str]:
    """Extract HLS stream from vivatops.top - follows nested iframes"""
    try:
        response = _make_request(webpage_url, timeout=5)

        # Find all iframes
        iframe_pattern = r'<iframe[^>]+src=["\']([^"\']+)["\']'
        iframes = re.findall(iframe_pattern, response.text, re.IGNORECASE)

        for iframe_url in iframes:
            if not iframe_url.startswith("http"):
                iframe_url = urljoin(webpage_url, iframe_url)

            # Skip unsupported embed providers
            skip_embed = False
            for domain in UNSUPPORTED_EMBEDS:
                if domain in iframe_url:
                    skip_embed = True
                    break
            if skip_embed:
                continue

            # Follow up to 4 levels of nested iframes
            try:
                video_url = _follow_nested_iframes(iframe_url, webpage_url, max_depth=4)
                if video_url:
                    return video_url
            except requests.exceptions.Timeout:
                continue
            except Exception:
                continue

        return None
    except Exception as e:
        log.warning(f"Error extracting from vivatops: {e}")
        return None


def _follow_nested_iframes(
    iframe_url: str, referer: str, max_depth: int = 4, current_depth: int = 0
) -> Optional[str]:
    """
    Recursively follow nested iframes to find HLS video URL.

    Args:
        iframe_url: URL of the iframe to check
        referer: Referer URL for the request
        max_depth: Maximum depth of nested iframes to follow
        current_depth: Current recursion depth

    Returns:
        HLS video URL string or None if not found
    """
    if current_depth >= max_depth:
        return None

    try:
        response = _make_request(iframe_url, referer=referer, timeout=5)

        # Unescape JavaScript forward slashes
        unescaped_text = response.text.replace("\\/", "/")

        # Look for m3u8 URLs with multiple patterns
        m3u8_patterns = [
            r'https?://[^\s<>"\'\\]+?\.m3u8[^\s<>"\'\\]*',  # Standard URLs
            r'["\']([^"\'\\s<>]+\.m3u8[^"\'\\s<>]*)["\']',  # Quoted URLs
        ]

        for pattern in m3u8_patterns:
            urls = re.findall(pattern, unescaped_text)
            for url in urls:
                clean_url = url.strip("\",'").replace("\\/", "/").replace("\\", "")

                # Handle relative URLs
                if not clean_url.startswith("http"):
                    if clean_url.startswith("//"):
                        clean_url = "https:" + clean_url
                    elif clean_url.startswith("/"):
                        parsed = urlparse(iframe_url)
                        clean_url = f"{parsed.scheme}://{parsed.netloc}{clean_url}"

                # Validate and return first valid URL found
                if (
                    clean_url.startswith("http")
                    and len(clean_url) > 10
                    and ".m3u8" in clean_url
                ):
                    return clean_url

        # If no videos found, look for more nested iframes
        iframe_pattern = r'<iframe[^>]+src=["\']([^"\']+)["\']'
        nested_iframes = re.findall(iframe_pattern, response.text, re.IGNORECASE)

        for nested_url in nested_iframes:
            if not nested_url.startswith("http"):
                nested_url = urljoin(iframe_url, nested_url)

            # Skip ad iframes and unsupported embed providers
            if "ad.html" in nested_url or "/ad" in nested_url.lower():
                continue

            skip_embed = False
            for domain in UNSUPPORTED_EMBEDS:
                if domain in nested_url:
                    skip_embed = True
                    break
            if skip_embed:
                continue

            video_url = _follow_nested_iframes(
                nested_url, iframe_url, max_depth, current_depth + 1
            )
            if video_url:
                return video_url

    except Exception:
        pass  # Silently fail for individual iframes

    return None


@pyscript_executor  # noqa: F821
def get_vivatops_link(search: str) -> str:
    """
    Retrieves vivatops.top link for a given match search term.
    Args:
        search: Search term for the match (case-insensitive)
    Returns:
        Vivatops.top link string or raises Exception if not found
    """
    try:
        base_url = "https://vivatops.top/"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }

        base_response = requests.get(base_url, headers=headers, timeout=10)
        if base_response.status_code != 200:
            raise Exception(
                f"Vivatops.top returned status: {base_response.status_code}"
            )

        soup = BeautifulSoup(base_response.content, "html.parser")

        # Find all div elements with "match" class
        match_elements = soup.find_all("div", class_="match")

        for match_div in match_elements:
            match_text = match_div.get_text(strip=True)

            # Check if search term is in the match text
            if search.lower() in match_text.lower():
                # Find the anchor tag within this match div
                link = match_div.find("a")
                if link and link.get("href"):
                    href = link.get("href")

                    # Build full URL if href is relative
                    if href.startswith("/"):
                        return base_url.rstrip("/") + href
                    elif href.startswith("http"):
                        return href
                    else:
                        return base_url.rstrip("/") + "/" + href

        # If not found, raise helpful error
        raise Exception(
            f"No match found for '{search}' on vivatops.top. "
            f"Try a different search term."
        )

    except requests.exceptions.Timeout:
        raise Exception(f"Timeout connecting to vivatops.top")
    except Exception as e:
        if "No match found" in str(e) or "Vivatops" in str(e):
            raise e
        raise Exception(f"Error searching vivatops: {e}")


@pyscript_executor  # noqa: F821
def get_sportyhunter_link(search: str) -> str:
    """
    Searches sportyhunter.com for match links by team name using their API.
    Returns the first match where the search term appears in the slug.

    Args:
        search: Search phrase for the team/match (case-insensitive)
    Returns:
        Sportyhunter.com match URL string or raises Exception if not found
    """
    try:
        # Use the sportyhunter API to search for matches
        search_term = search.replace(" ", "-").lower()
        api_url = f"https://sportyhunter.com/api/get-matches?q={search_term}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }

        response = requests.get(api_url, headers=headers, timeout=10)
        if response.status_code != 200:
            raise Exception(f"Sportyhunter API returned status: {response.status_code}")

        data = response.json()

        # Get live matches (prioritize these) and regular matches
        live_matches = data.get("liveMatches", [])
        matches = data.get("matches", [])
        all_matches = live_matches + matches

        if not all_matches:
            raise Exception(
                f"No matches found for '{search}' on sportyhunter.com. "
                f"Try a different search term."
            )

        # Filter matches where search term appears in the slug
        matching_matches = [
            m for m in all_matches if search_term in m.get("slug", "").lower()
        ]

        if not matching_matches:
            raise Exception(
                f"No matches found with '{search}' in the match name. "
                f"API returned {len(all_matches)} matches but none matched the search term. "
                f"Try a different search term."
            )

        # Return the first matching match (live matches come first)
        first_match = matching_matches[0]
        slug = first_match.get("slug")

        if not slug:
            raise Exception(f"Match found but missing slug/ID")

        return f"https://sportyhunter.com/match/{slug}"

    except requests.exceptions.Timeout:
        raise Exception(f"Timeout connecting to sportyhunter.com")
    except Exception as e:
        if "No match" in str(e) or "Sportyhunter" in str(e):
            raise e
        raise Exception(f"Error searching sportyhunter: {e}")


@pyscript_executor  # noqa: F821
def get_thetvapp_link(search: str) -> str:
    """
    Retrieves thetvapp.to link for a given channel search term.
    Args:
        search: Search term for the channel
    Returns:
        Thetvapp.to link string
    """
    try:
        base_response = requests.get(URL)
        if base_response.status_code == 200:
            soup = BeautifulSoup(
                base_response.content, "html.parser", parse_only=SoupStrainer("a")
            )
            for link in soup:
                if isinstance(link, Tag) and link.has_attr("href"):
                    href_value = link["href"]
                    if isinstance(href_value, str) and search in href_value:
                        search_link = URL + href_value
                        return search_link
            raise Exception(f"No channels found in search {search}")
        else:
            raise Exception(f"{URL} returned bad response: {base_response.status_code}")
    except Exception as e:
        raise Exception(f"Error in 'get_link' : Error: {e}. Search: {search}")


@pyscript_executor  # noqa: F821
def validate_m3u8_url(url: str) -> bool:
    try:
        with urllib.request.urlopen(url) as response:
            if response.status == 200:
                content_type = response.headers.get("Content-Type")
                if content_type and (
                    "application/vnd.apple.mpegurl" in content_type
                    or "audio/x-mpegurl" in content_type
                ):
                    return True
                else:
                    return False
            else:
                return False
    except Exception:
        return False


@pyscript_executor  # noqa: F821
def validate_thetvapp_feed(url: str) -> bool:
    def run_ffmpeg(live_stream_file: str, stream_url: str, retries: int = 3) -> None:
        command = [
            "ffmpeg",
            "-i",
            stream_url,
            "-vframes",
            "1",
            "-q:v",
            "20",
        ]
        command.append(live_stream_file)
        for attempt in range(retries):
            if os.path.exists(live_stream_file):
                os.remove(live_stream_file)
            try:
                if attempt == retries - 1:
                    return_code = subprocess.call(command)
                else:
                    return_code = subprocess.call(
                        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                    )

                if return_code == 0:
                    return
            except Exception as e:
                if attempt >= retries - 1:
                    raise e
        raise Exception("Max retries exceeded trying to run ffmpeg")

    def image_difference_percentage(image_path1: str, image_path2: str) -> float:
        try:
            img1 = Image.open(image_path1).convert("RGB")
            img2 = Image.open(image_path2).convert("RGB")
        except FileNotFoundError:
            raise Exception("Error: One or both image files not found.")
        except Exception as e:
            raise e

        if img1.size != img2.size:
            img2 = img2.resize(img1.size)

        arr1 = np.array(img1)
        arr2 = np.array(img2)

        diff_arr = np.abs(arr1 - arr2)
        total_pixels = arr1.size
        diff_pixels = np.count_nonzero(diff_arr)

        difference_percentage = (diff_pixels / total_pixels) * 100
        return difference_percentage

    stream_unavailable_file = "pyscript/stream_unavailable.jpg"
    live_stream_file = "pyscript/live_stream.jpg"
    if not os.path.exists(stream_unavailable_file):
        print("Stream unavailable reference image not found.")
        return True
    else:
        run_ffmpeg(live_stream_file, url)
        if image_difference_percentage(live_stream_file, stream_unavailable_file) > 5:
            return True
        else:
            return False


@service(supports_response="only")  # noqa: F821
def stream(search: str, source: str = "auto", quality: str = "hd") -> Dict[str, str]:
    stream = None
    if source in TEAMS and search in TEAMS[source].keys():
        search = TEAMS[source][search]

    if source == "thetvapp":
        search = search.lower()
        search = search.replace(" ", "-")
        link = get_thetvapp_link(search)

        if quality not in QUALITIES:
            raise Exception(f"Invalid quality {quality}. Must be {QUALITIES}")

        stream_quality = quality
        if quality == "auto":
            stream_quality = "hd"

        stream = extract_video_urls(link, stream_quality)

    elif source == "sportyhunter":
        link = get_sportyhunter_link(search)
        stream = extract_video_urls(link)

    elif source == "vivatops":
        link = get_vivatops_link(search)
        stream = extract_video_urls(link)

    elif source == "auto":
        # Try thetvapp first
        try:
            search_thetvapp = search.lower().replace(" ", "-")
            link = get_thetvapp_link(search_thetvapp)
            stream_quality = "hd" if quality == "auto" else quality
            stream = extract_video_urls(link, stream_quality)
        except Exception as e:
            log.warning(f"Auto mode: thetvapp failed - {e}")

        # If thetvapp failed, try sportyhunter
        if stream is None:
            try:
                link = get_sportyhunter_link(search)
                stream = extract_video_urls(link)
            except Exception as e:
                log.warning(f"Auto mode: sportyhunter failed - {e}")

        # If sportyhunter failed, try vivatops
        if stream is None:
            try:
                link = get_vivatops_link(search)
                stream = extract_video_urls(link)
            except Exception as e:
                log.warning(f"Auto mode: vivatops failed - {e}")

    return {"stream": stream}


if __name__ == "__main__":
    print(stream("CBS", "auto", "sd"))  # Example usage

    # print(stream("cspan", "thetvapp", "sd"))  # Example usage

    # print(stream("West Ham United", "vivatops", "sd"))  # Example usage
