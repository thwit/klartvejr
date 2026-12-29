import requests
import numpy as np
import pandas as pd
from pathlib import Path

_BASE = Path(__file__).parent
_POSTNUMRE = set(pd.read_csv(_BASE / 'postnumre.csv', header=0)['nr'].values)
_session = requests.Session()


def valid_zipcode(zipcode):
    return len(zipcode) == 4 and zipcode.isdigit() and int(zipcode) in _POSTNUMRE


def get_forecast(station_id=None, lat=None, lon=None):
    if station_id:
        url = f"https://www.dmi.dk/NinJo2DmiDk/ninjo2dmidk?cmd=llj&id={station_id}&tz=Europe/Copenhagen"
    else:
        url = f"https://www.dmi.dk/NinJo2DmiDk/ninjo2dmidk?cmd=llj&lon={lon}&lat={lat}&tz=Europe/Copenhagen"

    r = _session.get(url, timeout=10)
    r.encoding = 'utf-8'
    res = r.json()

    df = pd.DataFrame(res["timeserie"])
    df["localTimeIso"] = pd.to_datetime(df["localTimeIso"], utc=True)
    df.set_index('localTimeIso', inplace=True)

    df_resampled = df.resample('h').asfreq()
    # Interpolate only numeric columns
    numeric_cols = df_resampled.select_dtypes(include=[np.number]).columns
    df_resampled[numeric_cols] = df_resampled[numeric_cols].interpolate(method='linear')
    df_resampled.loc[df_resampled.duplicated('windGust', keep=False), 'windGust'] = np.nan

    df_resampled['symbol'] = df['symbol'].reindex(df_resampled.index, method='nearest')
    df_resampled['windDir'] = df['windDir'].reindex(df_resampled.index, method='nearest')

    df_resampled = df_resampled.reset_index()
    # Do not interpolate string columns 'windDir' and 'symbol' (already filled by reindex with method='nearest')
    df["precip6"] = df["precip6"].fillna(0)
    df["precip6"] = df.precip6 / 6

    return res["city"], df_resampled.reset_index()[
        ["localTimeIso", "temp", "precip1", "precip6", "windSpeed", "windDegree", "symbol", "windGust"]
    ]
