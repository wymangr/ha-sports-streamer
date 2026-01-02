import requests
from tenacity import retry, stop_after_attempt, stop_after_delay

# Compatibility layer for local execution vs Home Assistant pyscript
try:
    # Try to use pyscript's decorators and log
    pyscript_executor  # noqa: F821
    service  # noqa: F821
    state  # noqa: F821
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

    # Mock state object for local testing
    class MockState:
        def getattr(self, entity_id):
            """Return mock attributes for local testing"""
            # You can customize this dict with your actual Roku IP for local testing
            return {"ip": "10.20.5.6"}

    state = MockState()


channelID = "782875"


@pyscript_executor
@retry(stop=(stop_after_attempt(3) | stop_after_delay(2)))
def send_request(roku_ip, url):
    r = requests.post(f"http://{roku_ip}:8060/launch/{channelID}", data={})
    if r.status_code == requests.codes.ok:
        url_params = {"u": url, "t": "v", "videoFormat": "hls", "videoName": url}
        r = requests.post(
            f"http://{roku_ip}:8060/launch/{channelID}", params=url_params, data={}
        )
        if r.status_code != requests.codes.ok:
            raise Exception(
                f"Media Assistant responed with a error! {r.status_code} {url_params}"
            )
    else:
        raise Exception(f"Media Assistant responed with a error! {r.status_code}")


@service()
def cast_to_roku(entity_id, url):
    roku_ip = state.getattr(entity_id)["ip"]
    send_request(roku_ip, url)


if __name__ == "__main__":
    # For local testing
    test_entity_id = "media_player.roku_device"
    test_url = "https://e1.thetvapp.to/hls/CSPAN/tracks-v1a1/mono.m3u8?token=DoQMQk8pxRozpN9ZkaTVZg&expires=1767150841&user_id=U3JkNTZ6dHFaZ1p1d0UyNFJYakNSbWJsNHBKQjhyZUxZbWRpSUl5Yg=="
    cast_to_roku(test_entity_id, test_url)
