"""Render the DMI page for every zip code as a static site (for GitHub Pages).

Usage: python build_static.py [OUTPUT_DIR] [--zip 2720 ...]
"""
import argparse
import locale
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from functools import partial
from pathlib import Path

import pandas as pd
from jinja2 import Environment, FileSystemLoader

from forecast import get_forecast
from plotting import get_plot

# Module level so that worker processes get Danish weekday names too
locale.setlocale(locale.LC_ALL, 'da_DK.UTF-8')

BASE = Path(__file__).parent
DEFAULT_ZIP = 2720
MAX_FAILED_SHARE = 0.05
ATTEMPTS = 3

MESSAGE_PAGE = """<!DOCTYPE html>
<html lang="da"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Klart Vejr</title></head>
<body style="font-family: Arial, sans-serif; text-align: center; margin-top: 20vh;">
<p>{}</p></body></html>
"""


def load_zip_stations():
    """Return {zipcode: station_id}."""
    zips = pd.read_csv(BASE / 'postnumre.csv')
    cities = pd.read_csv(BASE / 'citystation.csv', encoding='ISO 8859-10')
    stations = dict(zip(cities.city, cities.station))
    return {int(nr): int(stations[navn]) for nr, navn in zip(zips.nr, zips.navn) if navn in stations}


def render_station(img_dir, station):
    """Write both plots for a station. Returns an error message, or None on success."""
    for attempt in range(ATTEMPTS):
        try:
            city, df = get_forecast(station)
            for name, hours in (('48', 48), ('all', 300)):
                png = get_plot(df, city, hours, return_bytes=True)
                (img_dir / f'{station}-{name}.png').write_bytes(png)
            return None
        except Exception as e:
            error = repr(e)
            if attempt < ATTEMPTS - 1:
                time.sleep(5 * (attempt + 1))
    return error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', nargs='?', type=Path, default=BASE.parent / '_site')
    parser.add_argument('--zip', type=int, nargs='+', help='only build these zip codes')
    args = parser.parse_args()

    zip_stations = load_zip_stations()
    if args.zip:
        zip_stations = {z: zip_stations[z] for z in args.zip}
    stations = sorted(set(zip_stations.values()))

    img_dir = args.out / 'img'
    img_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(BASE / 'static', args.out / 'static', dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('*.ttf'))
    shutil.copy(BASE / 'templates' / 'favicon.ico', args.out)

    with ProcessPoolExecutor(max_workers=4) as ex:
        results = zip(stations, ex.map(partial(render_station, img_dir), stations))
        failed = {station: error for station, error in results if error}
    for station, error in failed.items():
        print(f'station {station} failed: {error}', file=sys.stderr)
    if len(failed) > MAX_FAILED_SHARE * len(stations):
        # Exiting non-zero skips the deploy, so the previous site stays up
        sys.exit(f'{len(failed)} of {len(stations)} stations failed, aborting')

    env = Environment(loader=FileSystemLoader(BASE / 'templates'), autoescape=True)
    template = env.get_template('index.html')
    version = datetime.now().strftime('%Y%m%d%H')  # stops browsers showing last hour's images
    # URLs are relative so the site works at a domain root and under /klartvejr/
    for zipcode, station in zip_stations.items():
        if station in failed:
            html = MESSAGE_PAGE.format('Vejrudsigten kunne ikke hentes. Prøv igen om en time.')
        else:
            html = template.render(
                url_for=lambda _, filename: f'static/{filename}',
                src_48=f'img/{station}-48.png?v={version}',
                src_all=f'img/{station}-all.png?v={version}',
            )
        # GitHub Pages serves 2720.html at /2720
        (args.out / f'{zipcode}.html').write_text(html, encoding='utf-8')

    (args.out / 'index.html').write_text(
        '<!DOCTYPE html><meta charset="UTF-8"><title>Klart Vejr</title>'
        f'<meta http-equiv="refresh" content="0; url={DEFAULT_ZIP}">', encoding='utf-8')
    (args.out / '404.html').write_text(
        MESSAGE_PAGE.format(f'Ukendt postnummer. Prøv fx <a href="{DEFAULT_ZIP}">{DEFAULT_ZIP}</a>.'),
        encoding='utf-8')
    print(f'Built {len(zip_stations)} pages from {len(stations)} stations, {len(failed)} failed')


if __name__ == '__main__':
    main()
