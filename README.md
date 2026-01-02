# Home Assistant Sport Streamer

A script for Home Assistant's [pyscript add-on](https://github.com/custom-components/pyscript) that finds and casts HLS video streams to Roku devices. The primary purpose is to stream live sporting events from various online sources. To cast to Roku, it requires the [Media Assistant](https://channelstore.roku.com/details/a2c18e06ca2b20a61f5196be95f707ce:e9d13d3ea0d2fd9efd8f5ebba03188aa/media-assistant) Roku app. 

## Overview

This project scrapes video stream URLs from multiple sports streaming websites and casts them directly to Roku devices in your home. It supports multiple streaming sources and automatic fallback between them.

### Supported Sources

- **thetvapp.to** - Sports and TV channels
- **sportyhunter.com** - Live sports matches
- **vivatops.top** - International sports events

## Local Testing Setup

```bash
python3.11 -m venv .venv
source .venv/Scripts/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

After setup, you can run the scripts directly:
```bash
python stream.py
python pyscript/stream.py
```

## Home Assistant Setup

### 1. Install Pyscript

Install [pyscript](https://hacs-pyscript.readthedocs.io/) from the Home Assistant Community Store (HACS).

### 2. Copy Files

Copy the `pyscript` directory from this repository into your `/homeassistant` directory (also known as `/config`).

Your directory structure should look like:
```
/homeassistant/
  └── pyscript/
      ├── stream.py
      ├── thetvapp_stream.py
      ├── cast_to_roku.py
      ├── requirements.txt
      └── stream_unavailable.jpg
```

### 3. Add Scripts

Copy the desired script from the `ha_scripts` directory to your Home Assistant scripts configuration:
- **For multi-source support:** Use `ha_scripts/stream_video.yaml` (works with `pyscript/stream.py`)
- **For thetvapp only:** Use `ha_scripts/thetvapp_cast.yaml` (works with `pyscript/thetvapp_stream.py`)

### 4. Configure Input Selects

Add the following to your `configuration.yaml`:

```yaml
input_select:
  sports_teams:
    name: Sports Teams
    options:  # These are the teams I have configured
      - Oklahoma City Thunder
      - New York Yankees
      - Seattle Seahawks
      - Manual Search
  
  cast_players:
    name: Cast Players
    options:  # Replace with your actual Roku devices
      - Living Room Roku
      - Living Room Chromecast
      - Playroom Roku
      - Bedroom Roku
  
  video_quality:
    name: Quality
    initial: hd
    options:
      - auto
      - sd
      - hd
  
  stream_source:
    name: Source
    initial: auto
    options:
      - auto
      - thetvapp
      - sportyhunter
      - vivatops
```

### 5. Restart Home Assistant

Restart Home Assistant to load the new configuration and pyscript files.

## Usage

The typical workflow involves:

1. Create a button on a Home Assistant dashboard
2. Use [browser_mod](https://github.com/thomasloven/hass-browser_mod) to create a popup with the input selects
3. Select your desired team/event, quality, source, and cast device
4. Click the play button
5. The script searches for the stream and casts it to your selected Roku device

The script will:
- Search for the sporting event across the selected source(s)
- Extract the HLS video stream URL
- Validate the stream is working
- Cast it to the selected Roku device

## File Overview

### Current Version (Multi-Source)
- **`pyscript/stream.py`** - Main streaming script supporting multiple sources (thetvapp, sportyhunter, vivatops)
- **`pyscript/cast_to_roku.py`** - Handles casting streams to Roku devices
- **`ha_scripts/stream_video.yaml`** - Home Assistant script for `stream.py`

### Legacy Version (thetvapp only)
- **`pyscript/thetvapp_stream.py`** - Original version supporting only thetvapp.to
- **`ha_scripts/thetvapp_cast.yaml`** - Home Assistant script for `thetvapp_stream.py`

> **Note:** `thetvapp_stream.py` is the old version that only supports thetvapp.to. The new `stream.py` supports multiple sources with automatic fallback. Use `stream.py` for the best experience.

## Features

- ✅ Multi-source support with automatic fallback
- ✅ Stream validation before casting
- ✅ Quality selection (auto/sd/hd)
- ✅ Local testing compatibility
- ✅ Team name aliases for easier searching
- ✅ Roku device integration
- ✅ Error handling and retry logic

## Requirements

See `requirements.txt` for Python dependencies.<br>
Home Assistant <br>
Pyscript <br>
Media Assistant Roku App

## License

This project is for personal use. Please respect the terms of service of the streaming websites.

## Contributing

This is a personal project. Feel free to fork and modify for your own use.
