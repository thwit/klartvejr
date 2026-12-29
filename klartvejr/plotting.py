import io
import sys
import base64
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('agg')
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import matplotlib.image as mpimg
import matplotlib.dates as mdates
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.offsetbox import OffsetImage, AnnotationBbox
from matplotlib import font_manager as fm
from matplotlib.transforms import Bbox as _MplBbox
from datetime import timedelta
from pathlib import Path

_BASE = Path(__file__).parent
FONT_REGULAR = _BASE / 'static' / 'NunitoSans_7pt-Regular.ttf'
FONT_BOLD    = _BASE / 'static' / 'NunitoSans_7pt-Bold.ttf'
SYMBOLS_DIR  = _BASE / 'symbols_old'

TIMEZONE = 'Europe/Copenhagen'
matplotlib.rcParams['timezone'] = TIMEZONE  # used by the date locators and formatters

COLOR_WARM   = (200/255,  44/255,  40/255)
COLOR_COLD   = ( 11/255,   9/255, 194/255)
COLOR_WIND   = ( 69/255,  69/255,  69/255)
COLOR_PRECIP = ( 51/255,  73/255, 127/255)
COLOR_BG     = (216/255, 216/255, 207/255)
COLOR_GRID   = ( 69/255,  69/255,  69/255)
COLOR_SPINE  = (197/255, 198/255, 186/255)
COLOR_BAND   = (232/255, 234/255, 230/255)

_font_regular        = fm.FontProperties(fname=str(FONT_REGULAR))
_font_bold           = fm.FontProperties(fname=str(FONT_BOLD))
_font_regular_medium = fm.FontProperties(fname=str(FONT_REGULAR), size='medium')
_font_bold_large     = fm.FontProperties(fname=str(FONT_BOLD),    size='large')

_SYMBOL_CACHE: dict = {}
for _p in SYMBOLS_DIR.glob('*.png'):
    try:
        _SYMBOL_CACHE[int(_p.stem)] = mpimg.imread(str(_p))
    except ValueError:
        pass

_tight_bbox_cache: dict[int, _MplBbox] = {}


def _myround(x, base=5):
    return base * round(x / base)


def _get_symbol_interval(hours_to_forecast):
    """Return the every-N-hour interval for weather symbol / arrow display."""
    every_n_hour = 3
    if hours_to_forecast > 72:
        every_n_hour = 6
    if hours_to_forecast > 144:
        every_n_hour = 8
    if hours_to_forecast > 180:
        every_n_hour = 12
    return every_n_hour


def get_plot(forecast, city, hours_to_forecast=48, return_fig=False, host="", return_bytes=False):
    hours_to_forecast = min(hours_to_forecast, len(forecast))
    forecast = forecast.iloc[:hours_to_forecast]

    hourly_temperatures = forecast.temp.values
    hourly_wind_speeds = forecast.windSpeed.values
    hourly_wind_gusts = forecast.windGust.values
    hourly_wind_degrees = forecast.windDegree.values

    if hours_to_forecast <= 48:
        hourly_precipitation = forecast.precip1.values.copy()
    else:
        fc = forecast.copy()
        fc["precip6"] = fc["precip6"].fillna(0)
        hourly_precipitation = fc.precip6.values.copy()

    hourly_precipitation[hourly_precipitation < 0.1] = 0.001
    hourly_symbols = forecast.symbol.values.astype(int)

    host = host.lower()
    if "aldrig" in host:
        hourly_precipitation = np.random.uniform(4, 15, len(hourly_precipitation))
        hourly_symbols = [63 for _ in range(len(hourly_symbols))]
    if "altid" in host:
        hourly_precipitation = 0
        hourly_symbols = [1 for _ in range(len(hourly_symbols))]

    hours = forecast.localTimeIso.dt.tz_convert(TIMEZONE)

    fig = Figure(figsize=(10, 4), facecolor=COLOR_BG, edgecolor=COLOR_GRID)
    FigureCanvasAgg(fig)
    axes = fig.subplots(nrows=2, ncols=1, gridspec_kw={'height_ratios': [1, 1]})
    fig.subplots_adjust(hspace=0.3)
    ax_temp, ax_wind = axes[0], axes[1]

    ax_gust = ax_wind.twinx()
    lns_wind = ax_wind.plot(hours, hourly_wind_speeds, color=COLOR_WIND, linewidth=2.5, label="Middelvind")
    if hours_to_forecast <= 48:
        lns_gust = ax_gust.plot(hours, hourly_wind_gusts, linestyle="--", color=COLOR_WARM, linewidth=1.5, label="Vindst\u00f8d")
    else:
        lns_gust = ax_gust.plot([], [], linestyle="--", color=COLOR_WARM, linewidth=1.5)

    ax_wind.set_xlim(hours.iloc[0], hours.iloc[-1])
    ax_wind.set_xticks([])

    ax_wind_yticks = list(np.arange(0, _myround(np.nanmax(hourly_wind_gusts) + 5) + 5, 5))
    ax_wind_ytickmax = max(ax_wind_yticks)
    ax_wind.set_ylim(0, ax_wind_ytickmax)
    ax_wind.yaxis.set_major_locator(ticker.MultipleLocator(5))
    ax_wind.yaxis.set_major_formatter(ticker.FuncFormatter(lambda y, pos: f"{y:g} m/s"))

    ax_gust.set_ylim(0, ax_wind_ytickmax)
    ax_gust.yaxis.set_major_locator(ticker.MultipleLocator(5))
    ax_gust.yaxis.set_major_formatter(ticker.FuncFormatter(lambda y, pos: f"{int(y*3.6):g} km/t"))

    ax_wind.yaxis.grid(visible=True, color=COLOR_GRID, alpha=0.1, linestyle='-', zorder=24)
    ax_wind.xaxis.grid(visible=True, which='major', color=COLOR_GRID, linestyle='-', zorder=25)

    ax_rain = ax_temp.twinx()

    # Precipitation subsampling interval (different from symbol interval)
    precip_interval = 1
    if hours_to_forecast > 72:
        precip_interval = 3
    if hours_to_forecast > 144:
        precip_interval = 6

    hourly_precipitation = hourly_precipitation[::precip_interval]

    lower = _myround(min(hourly_temperatures) - 5, 5)
    upper = _myround(max(hourly_temperatures) + 5, 5)
    if (upper - lower) <= 10:
        upper += 5
    min_, max_ = lower, upper

    if np.max(hourly_precipitation) >= (max_ + abs(min_)):
        hp_scaled = min_ + (hourly_precipitation - np.min(hourly_precipitation)) * (max_ - min_) / (np.max(hourly_precipitation) - np.min(hourly_precipitation))
    else:
        hp_scaled = hourly_precipitation

    ax_temp.bar(
        x=hours[::precip_interval], height=hp_scaled,
        bottom=_myround(min(hourly_temperatures) - 5, 5),
        edgecolor="none", facecolor=COLOR_PRECIP, zorder=5,
        width=precip_interval * 0.666 / 24, label="Nedb\u00f8r",
    )

    yt = hourly_temperatures
    _all_x, _all_y = [], []
    for i in range(len(yt)):
        if i > 0 and (yt[i-1] >= 0) != (yt[i] >= 0):
            frac = -yt[i-1] / (yt[i] - yt[i-1])
            _all_x.append(hours.iloc[i-1] + (hours.iloc[i] - hours.iloc[i-1]) * frac)
            _all_y.append(0.0)
        _all_x.append(hours.iloc[i])
        _all_y.append(float(yt[i]))
    _ya = np.array(_all_y)
    ax_temp.plot(_all_x, np.where(_ya >= 0, _ya, np.nan), linewidth=2.5, color=COLOR_WARM, zorder=15)
    ax_temp.plot(_all_x, np.where(_ya <= 0, _ya, np.nan), linewidth=2.5, color=COLOR_COLD, zorder=15)

    ax_rain.set_zorder(ax_temp.get_zorder())
    ax_rain.set_title(f'{city} - {hours_to_forecast // 24} dage', pad=85, font=_font_regular, fontsize=25)

    ax_temp.xaxis.tick_top()
    ax_rain.yaxis.tick_left()
    ax_temp.yaxis.tick_right()

    ax_rain.set_xlim(hours.iloc[0], hours.iloc[-1])
    ax_temp.set_xlim(hours.iloc[0], hours.iloc[-1])
    ax_rain.set_ylim(0, int(max(hourly_precipitation) + 5))
    ax_temp.set_ylim(lower, upper)

    hour_fmt = '%-H' if sys.platform.startswith('linux') else '%H'

    for ax in [ax_wind, ax_temp]:
        ax.xaxis.remove_overlapping_locs = False

        if hours_to_forecast > 5 * 24:
            ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=range(0, 24, 12)))
        elif hours_to_forecast >= 4 * 24:
            ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=range(0, 24, 6)))
        else:
            ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=range(0, 24, 3)))

        ax.xaxis.set_major_locator(mdates.DayLocator())
        if ax == ax_wind:
            ax_wind.xaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: ""))
            ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: ""))
        else:
            ax.xaxis.set_minor_formatter(mdates.DateFormatter(hour_fmt))
            if hours_to_forecast > 5 * 24:
                ax.xaxis.set_major_formatter(mdates.DateFormatter('%a'))
            else:
                ax.xaxis.set_major_formatter(mdates.DateFormatter('%A'))

        for tick in ax.xaxis.get_majorticklabels():
            tick.set_fontsize("medium")
            tick.set_horizontalalignment("left")
            tick.set_fontweight("heavy")

        ax.tick_params(axis="x", which="minor", pad=50)
        ax.tick_params(axis="x", which="major", pad=2)
        ax.tick_params(length=0, which="minor")
        ax.tick_params(length=0, which="major")

        ax.xaxis.grid(visible=True, which='major', color=COLOR_GRID, linestyle='-', linewidth=1.5, zorder=25)
        ax.yaxis.grid(visible=True, color=COLOR_GRID, alpha=.1, linestyle='-', zorder=24)
        ax.xaxis.grid(visible=True, which='minor', color=COLOR_GRID, alpha=.1, linestyle='-', zorder=24)

    for ax in [ax_rain, ax_temp, ax_wind, ax_gust]:
        plt.setp(ax.yaxis.get_minorticklabels(), fontproperties=_font_regular_medium)
        plt.setp(ax.xaxis.get_minorticklabels(), fontproperties=_font_bold_large)
        plt.setp(ax.xaxis.get_majorticklabels(), fontproperties=_font_bold_large)

    for tick in ax_temp.yaxis.get_majorticklabels():
        tick.set_horizontalalignment("right")
    ax_temp.tick_params(axis="y", which="major", pad=3)

    for tick in ax_gust.yaxis.get_majorticklabels():
        tick.set_horizontalalignment("right")
    ax_gust.tick_params(axis="y", which="major", pad=40)

    ax_temp.yaxis.set_major_formatter(ticker.FuncFormatter(
        lambda y, pos: ('%+g \u00b0C' if y > 0 else '%g \u00b0C') % y
    ))
    ax_temp.yaxis.set_major_locator(ticker.MultipleLocator(5))

    ax_rain.yaxis.set_major_locator(ticker.MaxNLocator(5, integer=True))
    ax_rain.yaxis.set_major_formatter(ticker.FuncFormatter(lambda y, pos: f"{y:g} mm"))
    ax_rain.tick_params(length=0)
    ax_gust.tick_params(length=0)

    ax_temp.yaxis.set_label_position("left")
    ax_temp.yaxis.tick_left()
    ax_rain.yaxis.set_label_position("right")
    ax_rain.yaxis.tick_right()

    ax_temp_yticks = ax_temp.get_yticks()
    for y0, y1 in zip(ax_temp_yticks[::2], ax_temp_yticks[1::2]):
        ax_temp.axhspan(y0, y1, color=COLOR_BAND, alpha=1, zorder=0)

    ax_wind_yticks = ax_wind.get_yticks()
    for y0, y1 in zip(ax_wind_yticks[::2], ax_wind_yticks[1::2]):
        ax_wind.axhspan(y0, y1, color=COLOR_BAND, alpha=1, zorder=0)

    symbol_interval = _get_symbol_interval(hours_to_forecast)

    hours_ = [h for h in hours if h.hour % symbol_interval == 0]
    angles_ = [360 - a - 90 for a, h in zip(hourly_wind_degrees, hours) if h.hour % symbol_interval == 0]
    for xi, angle in zip(hours_, angles_):
        ax_wind.text(xi, -0.05, '\u2192', ha='center', va='top',
                     rotation=angle, fontsize=14, transform=ax_wind.get_xaxis_transform())

    for hour, symbol in zip(hours, hourly_symbols):
        if hour.hour % symbol_interval != 0:
            continue
        img = _SYMBOL_CACHE.get(symbol)
        if img is None:
            fallback = int(str(symbol)[1:].lstrip("0") or "0")
            img = _SYMBOL_CACHE.get(fallback)

        ib = OffsetImage(img, zoom=0.8)
        ib.image.axes = ax_rain
        ab = AnnotationBbox(
            ib,
            (mdates.date2num(hour + timedelta(minutes=60)), 1.3),
            xycoords=("data", "axes fraction"),
            frameon=False,
        )
        ax_temp.add_artist(ab)

    lns = lns_wind
    bbox_offset_x = 0.5 - 0.35 / 4
    if hours_to_forecast <= 48:
        lns += lns_gust
        bbox_offset_x = (1 - 0.35) / 2
    labs = [l.get_label() for l in lns]
    ax_wind.legend(lns, labs, frameon=False, bbox_to_anchor=(bbox_offset_x, 1.02, 0.35, 0.2),
                   loc="lower left", mode="expand", borderaxespad=0, ncol=2, prop=_font_regular)

    for ax in [ax_rain, ax_temp, ax_wind, ax_gust]:
        ax.spines[["top", "left", "right", "bottom"]].set_color(COLOR_SPINE)
        ax.spines[["top", "left", "right", "bottom"]].set_linewidth(1)

    current_time = pd.Timestamp.now(TIMEZONE).strftime('%Y-%m-%d %H:00')
    fig.text(0.075, 1.23, "Gyldig fra: " + current_time,
             fontsize=7, ha='left', va='top', fontproperties=_font_regular)

    if return_fig:
        return fig

    if hours_to_forecast not in _tight_bbox_cache:
        renderer = fig.canvas.get_renderer()
        fig.draw(renderer)
        _tight_bbox_cache[hours_to_forecast] = fig.get_tightbbox(renderer)
    buffer = io.BytesIO()
    _pad = 10 / fig.dpi
    fig.savefig(buffer, format='png', bbox_inches=_tight_bbox_cache[hours_to_forecast].padded(_pad))
    buffer.seek(0)

    if return_bytes:
        return buffer.getvalue()
    return base64.b64encode(buffer.getvalue()).decode('utf8')
