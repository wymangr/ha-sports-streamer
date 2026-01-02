import requests  # type: ignore[import-untyped]
from bs4 import BeautifulSoup, SoupStrainer, Tag  # type: ignore[attr-defined]
import random
import re
from PIL import Image
import os
import subprocess
import urllib
from typing import Dict, Optional, cast
import numpy as np
import logging

# Compatibility layer for local execution vs Home Assistant pyscript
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

    def service(*args, **kwargs):
        """No-op decorator for local execution"""

        def decorator(func):
            return func

        return decorator

    # Use standard Python logging
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
    )
    log = logging.getLogger(__name__)


URL = "https://thetvapp.to"
TEAMS = {
    "New York Yankees": "new-york-yankees",
    "Oklahoma City Thunder": "oklahoma-city-thunder",
    "Seattle Seahawks": "seattle-seahawks",
}
QUALITIES = ["sd", "hd", "auto"]


@pyscript_executor  # noqa: F821
def get_link(search: str) -> str:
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
        raise Exception(f"Error in 'get_link' : Error: {e} Team: {search}")


@pyscript_executor  # noqa: F821
def get_hls_stream(search_link: str, quality: str) -> str:
    def stream_request(
        url: str, params: Dict[str, str], cookies: requests.cookies.RequestsCookieJar
    ) -> str:
        stream_response = requests.get(url, params=params, cookies=cookies)
        if stream_response.status_code == 200:
            if "url" in stream_response.json().keys():
                stream_url = stream_response.json()["url"]
                regex_search = r"^https://v\d{1,2}\.thetvapp\.to"
                if re.search(regex_search, stream_url):
                    stream_url = re.sub(
                        regex_search,
                        f"https://v{random.randint(1, 18)}.thetvapp.to",
                        stream_url,
                    )
                return str(stream_url)
        return ""

    try:
        video_response = requests.get(search_link)
        if video_response.status_code == 200:
            cookies = video_response.cookies
            video_soup = BeautifulSoup(video_response.content, "html.parser")
            stream_name_element: Optional[Tag] = cast(
                Optional[Tag], video_soup.find(id="stream_name")
            )
            if stream_name_element is not None:
                stream_name = stream_name_element.attrs.get("name")
                if not stream_name and not isinstance(stream_name, str):
                    raise Exception(
                        f"'Stream not found in content or name' attribute not found in the stream element. Link: {search_link}, Quality: {quality}"
                    )
            else:
                raise Exception(
                    f"Stream name not found in the page content. Link: {search_link}, Quality: {quality}"
                )

            hls_url = stream_request(
                f"https://thetvapp.to/token/{stream_name}",
                {"quality": quality},
                cookies,
            )
            if hls_url:
                return hls_url
            else:
                if quality == "sd":
                    new_quality = "hd"
                elif quality == "hd":
                    new_quality = "sd"
                hls_url = stream_request(
                    f"https://thetvapp.to/token/{stream_name}",
                    {"quality": new_quality},
                    cookies,
                )
                if hls_url:
                    return hls_url
                else:
                    raise Exception(
                        f"Failed to get HLS stream from thetvapp. {search_link}"
                    )
        else:
            raise Exception(
                f"{search_link} returned bad response: {video_response.status_code}"
            )
    except Exception as e:
        raise Exception(
            f"Error in 'get_hls_stream' : Error: {e} Game Link: {search_link}"
        )


@pyscript_executor  # noqa: F821
def check_hd_available(m3u8_url: str) -> bool:
    def run_ffmpeg(file: str, retries: int = 3) -> None:
        command = [
            "ffmpeg",
            "-i",
            m3u8_url,
            "-vframes",
            "1",
            "-q:v",
            "20",
        ]
        command.append(file)
        for attempt in range(retries):
            if os.path.exists(file):
                os.remove(file)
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

    stram_snapshot = "pyscript/snapshot.jpg"
    no_hd = "pyscript/stream_unavailable.jpg"

    run_ffmpeg(stram_snapshot)

    if image_difference_percentage(stram_snapshot, no_hd) > 5:
        return True
    else:
        return False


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


def get_valid_stream(link: str, stream_quality: str) -> str:
    retries = 5
    for _ in range(retries):
        stream = get_hls_stream(link, stream_quality)
        valid = validate_m3u8_url(stream)
        if valid:
            return stream
        else:
            log.warning(f"Invalid m3u8 stream: {stream}")  # noqa: F821
    raise Exception("Failed to find a valid stream")


@service(supports_response="only")  # noqa: F821
def thetvapp_stream(search: str, quality: str = "hd") -> Dict[str, str]:
    if search in TEAMS.keys():
        search = TEAMS[search]

    search = search.lower()
    search = search.replace(" ", "-")

    link = get_link(search)
    if quality not in QUALITIES:
        raise Exception(f"Invalid quality {quality}. Must be {QUALITIES}")

    stream_quality = quality
    if quality == "auto":
        stream_quality = "hd"

    stream = get_valid_stream(link, stream_quality)

    if quality == "auto":
        if not check_hd_available(stream):
            log.warning(
                "HD Stream is only available to subscribers, trying sd stream."
            )  # noqa: F821
            stream = get_valid_stream(link, "sd")
    return {"stream": stream}
