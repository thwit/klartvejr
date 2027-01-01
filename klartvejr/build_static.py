"""Write a static page for every zip code (for GitHub Pages). Standard library only.

The pages hold no weather data: static/forecast.js fetches it from yr.no on each visit,
so the site only has to be rebuilt when the code changes.

Usage: python build_static.py [OUTPUT_DIR]
"""
import argparse
import csv
import shutil
from html import escape
from pathlib import Path
from string import Template

BASE = Path(__file__).parent
DEFAULT_ZIP = 2720

MESSAGE_PAGE = """<!DOCTYPE html>
<html lang="da"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Klart Vejr</title></head>
<body style="font-family: Arial, sans-serif; text-align: center; margin-top: 20vh;">
<p>{}</p></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', nargs='?', type=Path, default=BASE.parent / '_site')
    out = parser.parse_args().out

    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(BASE / 'static', out / 'static', dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('STIX*.ttf'))
    shutil.copytree(BASE / 'symbols_old', out / 'symbols', dirs_exist_ok=True)
    shutil.copy(BASE / 'templates' / 'favicon.ico', out)

    template = Template((BASE / 'templates' / 'live.html').read_text(encoding='utf-8'))
    with open(BASE / 'postnumre.csv', encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    # URLs are relative so the site works at a domain root and under /klartvejr/
    for row in rows:
        html = template.substitute(
            city=escape(row['navn']),
            # yr.no rejects coordinates with more than 4 decimals
            lat=f"{float(row['visueltcenter_y']):.4f}",
            lon=f"{float(row['visueltcenter_x']):.4f}",
        )
        # GitHub Pages serves 2720.html at /2720
        (out / f"{row['nr']}.html").write_text(html, encoding='utf-8')

    (out / 'index.html').write_text(
        '<!DOCTYPE html><meta charset="UTF-8"><title>Klart Vejr</title>'
        f'<meta http-equiv="refresh" content="0; url={DEFAULT_ZIP}">', encoding='utf-8')
    (out / '404.html').write_text(
        MESSAGE_PAGE.format(f'Ukendt postnummer. Prøv fx <a href="{DEFAULT_ZIP}">{DEFAULT_ZIP}</a>.'),
        encoding='utf-8')
    print(f'Built {len(rows)} pages')


if __name__ == '__main__':
    main()
