// Fetches the forecast from yr.no (MET Norway) on page visit and draws both charts as SVG.
// The layout mirrors plotting.py. The page supplies data-city, data-lat and data-lon on <body>.
'use strict';

const HOUR = 3600e3;
const TIMEZONE = 'Europe/Copenhagen';
const REFRESH_AFTER = 10 * 60e3;

const WARM = '#c82c28', COLD = '#0b09c2', WIND = '#454545', PRECIP = '#33497f';
const BACKGROUND = '#d8d8cf', GRID = '#454545', FRAME = '#c5c6ba', BAND = '#e8eae6';

// Drawing area, in SVG units
const WIDTH = 905, HEIGHT = 502, LEFT = 66, RIGHT = 840;
const TEMP_TOP = 153, TEMP_BOTTOM = 287, WIND_TOP = 327, WIND_BOTTOM = 461;

// yr.no symbol name -> [day, night] image in symbols/. Anything with thunder is 163.
const SYMBOLS = {
    clearsky: [1, 101], fair: [2, 102], partlycloudy: [3, 103], cloudy: [3, 3], fog: [45, 45],
    lightrain: [60, 60], rain: [63, 63], heavyrain: [63, 63],
    lightsleet: [68, 68], sleet: [68, 68], heavysleet: [69, 69],
    lightsnow: [70, 70], snow: [70, 70], heavysnow: [73, 73],
    lightrainshowers: [80, 180], rainshowers: [81, 180], heavyrainshowers: [81, 180],
    lightsleetshowers: [85, 185], sleetshowers: [85, 185], heavysleetshowers: [86, 186],
    lightsnowshowers: [83, 183], snowshowers: [83, 183], heavysnowshowers: [84, 184],
};

function symbolImage(code) {
    if (!code) return null;
    if (code.includes('thunder')) return 163;
    const [name, period] = code.split('_');
    return SYMBOLS[name]?.[period === 'night' ? 1 : 0] ?? null;
}

const danishParts = new Intl.DateTimeFormat('da-DK', {
    timeZone: TIMEZONE, weekday: 'long', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

function danishTime(ms) {
    const p = Object.fromEntries(danishParts.formatToParts(ms).map(({ type, value }) => [type, value]));
    return {
        hour: Number(p.hour), weekday: p.weekday,
        text: `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`,
    };
}

// yr.no gives hourly steps for about 2.5 days, then 6-hour steps. Returns one row per hour from now on.
function toHourly(timeseries, now) {
    const steps = timeseries.map(({ time, data }) => {
        const d = data.instant.details;
        const next = data.next_1_hours ?? data.next_6_hours;
        return {
            time: Date.parse(time),
            temp: d.air_temperature, wind: d.wind_speed, gust: d.wind_speed_of_gust ?? null,
            direction: d.wind_from_direction,
            rain: (next?.details.precipitation_amount ?? 0) / (data.next_1_hours ? 1 : 6),  // mm per hour
            symbol: symbolImage(next?.summary.symbol_code),
        };
    });

    const rows = [];
    const end = steps.at(-1).time;
    let i = 0;
    for (let t = Math.max(steps[0].time, Math.floor(now / HOUR) * HOUR); t <= end; t += HOUR) {
        while (i < steps.length - 1 && steps[i + 1].time <= t) i++;
        const a = steps[i], b = steps[i + 1] ?? a;
        const f = a === b ? 0 : (t - a.time) / (b.time - a.time);
        const between = (x, y) => f === 0 ? x : (x === null || y === null ? null : x + (y - x) * f);
        const turn = ((b.direction - a.direction + 540) % 360) - 180;  // the short way round
        rows.push({
            time: t,
            ...danishTime(t),
            temp: between(a.temp, b.temp),
            wind: between(a.wind, b.wind),
            gust: between(a.gust, b.gust),
            direction: a.direction + turn * f,
            rain: a.rain,
            symbol: (f < 0.5 ? a.symbol : b.symbol) ?? a.symbol,
        });
    }
    return rows;
}

const roundTo5 = x => 5 * Math.round(x / 5);
const range = (from, to, step) => Array.from({ length: Math.floor((to - from) / step) + 1 }, (_, i) => from + i * step);
const escapeHtml = s => s.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);

const line = (x1, y1, x2, y2, attrs) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" ${attrs}/>`;
const text = (x, y, content, attrs = '') => `<text x="${x}" y="${y}" ${attrs}>${escapeHtml(content)}</text>`;

// Path through [x, y] points; a null point breaks the line
function path(points, attrs) {
    let d = '', pen = 'M';
    for (const p of points) {
        if (p) d += `${pen}${p[0].toFixed(1)} ${p[1].toFixed(1)}`;
        pen = p ? 'L' : 'M';
    }
    return `<path d="${d}" fill="none" stroke-linejoin="round" ${attrs}/>`;
}

function drawChart(rows, city, updatedAt, isLong) {
    const step = isLong ? 12 : 3;       // hours between labels, symbols and arrows
    const rainStep = isLong ? 6 : 1;    // hours per precipitation bar
    const last = rows.length - 1;
    const x = i => LEFT + (RIGHT - LEFT) * i / last;
    const scale = (min, max, top, bottom) => v => bottom - (bottom - top) * (v - min) / (max - min);

    const temps = rows.map(r => r.temp);
    const tempMin = roundTo5(Math.min(...temps) - 5);
    let tempMax = roundTo5(Math.max(...temps) + 5);
    if (tempMax - tempMin <= 10) tempMax += 5;
    const windMax = roundTo5(Math.max(...rows.map(r => Math.max(r.wind, r.gust ?? 0))) + 5);

    const bars = [];
    for (let i = 0; i < last; i += rainStep) {
        const hours = rows.slice(i, Math.min(i + rainStep, last));
        const rain = hours.reduce((sum, r) => sum + r.rain, 0) / hours.length;
        if (rain >= 0.1) bars.push({ from: i, hours: hours.length, rain });
    }
    const rainMax = Math.floor(Math.max(0, ...bars.map(b => b.rain)) + 5);

    const yTemp = scale(tempMin, tempMax, TEMP_TOP, TEMP_BOTTOM);
    const yRain = scale(0, rainMax, TEMP_TOP, TEMP_BOTTOM);
    const yWind = scale(0, windMax, WIND_TOP, WIND_BOTTOM);
    const svg = [`<rect width="${WIDTH}" height="${HEIGHT}" fill="${BACKGROUND}"/>`];

    // Panels with alternating bands, horizontal grid and value labels
    const panel = (top, bottom, y, ticks) => {
        svg.push(`<rect x="${LEFT}" y="${top}" width="${RIGHT - LEFT}" height="${bottom - top}" fill="#fff"/>`);
        for (let i = 1; i < ticks.length - 1; i += 2) {
            svg.push(`<rect x="${LEFT}" y="${y(ticks[i + 1])}" width="${RIGHT - LEFT}" height="${y(ticks[i]) - y(ticks[i + 1])}" fill="${BAND}"/>`);
        }
        for (const v of ticks) svg.push(line(LEFT, y(v), RIGHT, y(v), `stroke="${GRID}" stroke-opacity=".1"`));
    };
    const tempTicks = range(tempMin, tempMax, 5), windTicks = range(0, windMax, 5);
    panel(TEMP_TOP, TEMP_BOTTOM, yTemp, tempTicks);
    panel(WIND_TOP, WIND_BOTTOM, yWind, windTicks);
    for (const v of tempTicks) svg.push(text(LEFT - 6, yTemp(v) + 5, `${v > 0 ? '+' : ''}${v} °C`, 'text-anchor="end"'));
    for (const v of range(0, rainMax, Math.ceil(rainMax / 5))) svg.push(text(RIGHT + 5, yRain(v) + 5, `${v} mm`));
    for (const v of windTicks) {
        svg.push(text(LEFT - 6, yWind(v) + 5, `${v} m/s`, 'text-anchor="end"'));
        svg.push(text(RIGHT + 5, yWind(v) + 5, `${Math.round(v * 3.6)} km/t`));
    }

    for (const b of bars) {
        const width = (x(b.hours) - x(0)) * 2 / 3;
        svg.push(`<rect x="${x(b.from + b.hours / 2) - width / 2}" y="${yRain(b.rain)}" width="${width}" height="${TEMP_BOTTOM - yRain(b.rain)}" fill="${PRECIP}"/>`);
    }

    // Time axis: labels, symbols, wind arrows and vertical grid
    rows.forEach((r, i) => {
        if (r.hour % step === 0) {
            svg.push(text(x(i), 81, String(r.hour), 'text-anchor="middle" class="bold"'));
            // Hidden until loaded, as Chromium draws a broken-image icon while an SVG image loads
            if (r.symbol !== null) svg.push(`<image href="symbols/${r.symbol}.png" x="${x(i + 1) - 25}" y="87" width="50" height="44" visibility="hidden" onload="this.removeAttribute('visibility')"/>`);
            // The arrow points where the wind blows to; direction is where it comes from
            svg.push(`<path d="M-7 0H6M2 -4L6.5 0L2 4" transform="translate(${x(i)} 479) rotate(${r.direction + 90})" fill="none" stroke="#000" stroke-width="1.5"/>`);
        }
        const midnight = r.hour === 0;
        if (midnight) svg.push(text(x(i) + 1, 147, isLong ? r.weekday.slice(0, 2) : r.weekday, 'class="bold"'));
        if (midnight || r.hour % step === 0) {
            const attrs = midnight ? `stroke="${GRID}" stroke-width="2"` : `stroke="${GRID}" stroke-opacity=".1"`;
            svg.push(line(x(i), TEMP_TOP, x(i), TEMP_BOTTOM, attrs), line(x(i), WIND_TOP, x(i), WIND_BOTTOM, attrs));
        }
    });

    for (const [top, bottom] of [[TEMP_TOP, TEMP_BOTTOM], [WIND_TOP, WIND_BOTTOM]]) {
        svg.push(`<rect x="${LEFT}" y="${top}" width="${RIGHT - LEFT}" height="${bottom - top}" fill="none" stroke="${FRAME}" stroke-width="1.5"/>`);
    }

    // Temperature, split where it crosses zero so that frost is blue
    const points = [];
    temps.forEach((t, i) => {
        const before = temps[i - 1];
        if (i > 0 && (before >= 0) !== (t >= 0)) points.push([i - 1 + before / (before - t), 0]);
        points.push([i, t]);
    });
    const tempPath = (visible, color) =>
        path(points.map(([i, t]) => visible(t) ? [x(i), yTemp(t)] : null), `stroke="${color}" stroke-width="3.5"`);
    svg.push(tempPath(t => t >= 0, WARM), tempPath(t => t <= 0, COLD));

    svg.push(path(rows.map((r, i) => [x(i), yWind(r.wind)]), `stroke="${WIND}" stroke-width="3.5"`));
    const legendX = isLong ? 390 : 322;
    svg.push(line(legendX, 312, legendX + 29, 312, `stroke="${WIND}" stroke-width="3.5"`), text(legendX + 39, 317, 'Middelvind'));
    if (!isLong) {
        const gustStyle = `stroke="${WARM}" stroke-width="2" stroke-dasharray="7.5 3.5"`;
        svg.push(path(rows.map((r, i) => r.gust === null ? null : [x(i), yWind(r.gust)]), gustStyle));
        svg.push(line(481, 312, 510, 312, gustStyle), text(520, 317, 'Vindstød'));
    }

    const title = `${city} - ${Math.floor(rows.length / 24)} dage`;
    svg.push(text(WIDTH / 2, 35, title, 'text-anchor="middle" font-size="34"'));
    svg.push(text(15, 20, `Gyldig fra: ${rows[0].text}`, 'font-size="10"'));
    svg.push(text(15, 33, `Opdateret: ${danishTime(updatedAt).text}`, 'font-size="10"'));

    return `<svg viewBox="0 0 ${WIDTH} ${HEIGHT}" role="img" aria-label="Vejrudsigt for ${escapeHtml(title)}">${svg.join('')}</svg>`;
}

const { city, lat, lon } = document.body.dataset;
const statusElement = document.getElementById('status');
const chartsElement = document.getElementById('charts');
let loadedAt = 0, loading = false;

async function load() {
    if (loading) return;
    loading = true;
    try {
        // The browser's HTTP cache reuses a response until yr.no says a newer one may exist (Expires header)
        const response = await fetch(
            `https://api.met.no/weatherapi/locationforecast/2.0/complete?lat=${lat}&lon=${lon}`,
            { signal: AbortSignal.timeout(20e3) });
        if (!response.ok) throw new Error(`yr.no answered ${response.status}`);
        const { properties } = await response.json();
        const rows = toHourly(properties.timeseries, Date.now());
        const updatedAt = Date.parse(properties.meta.updated_at);
        chartsElement.innerHTML =
            drawChart(rows.slice(0, 48), city, updatedAt, false) + drawChart(rows, city, updatedAt, true);
        statusElement.hidden = true;
        loadedAt = Date.now();
    } catch (error) {
        console.error(error);
        statusElement.innerHTML = 'Vejrudsigten kunne ikke hentes. <button type="button">Prøv igen</button>';
        statusElement.querySelector('button').onclick = load;
        statusElement.hidden = false;
    } finally {
        loading = false;
    }
}

load();
// Returning to a tab that was left open also counts as a visit
document.addEventListener('visibilitychange', () => {
    if (!document.hidden && Date.now() - loadedAt > REFRESH_AFTER) load();
});
