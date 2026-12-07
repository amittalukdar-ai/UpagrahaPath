"""Hand-picked satellites with extra information.

Frequencies change from time to time - use the "Get frequencies from SatNOGS"
button in the app for the latest list.

Meteor-M2 3 and M2 4 normally send pictures on 137.9 MHz at 72k (sometimes
137.1 MHz). This is also SatDump's own "Primary" frequency for its
meteor_m2-x_lrpt pipeline.
"""

CURATED = {
    57166: {
        "name": "METEOR-M2 3",
        "group": "weather",
        "desc": "desc_meteor",
        "freqs": ["137.900 MHz  LRPT 72k (backup 137.100 MHz)"],
        "doppler_mhz": 137.900,
    },
    59051: {
        "name": "METEOR-M2 4",
        "group": "weather",
        "desc": "desc_meteor",
        "freqs": ["137.900 MHz  LRPT 72k (backup 137.100 MHz)"],
        "doppler_mhz": 137.900,
    },
    25544: {
        "name": "ISS (ZARYA)",
        "group": "stations",
        "desc": "desc_iss",
        "freqs": ["145.800 MHz  FM (voice, SSTV)", "145.825 MHz  APRS 1200 baud"],
        "doppler_mhz": 145.800,
    },
}

# Satellites whose pictures SatDump can make for UpagrahaPath automatically.
METEOR_NORADS = {57166, 59051}


def default_doppler_mhz(norad: int) -> float:
    return CURATED.get(norad, {}).get("doppler_mhz", 145.800)
