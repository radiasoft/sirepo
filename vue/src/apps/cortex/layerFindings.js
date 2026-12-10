// findings of the layer made of a material, from the points of its plots:
// when it reaches each tier, and which radionuclides dominate when
import { DAY, TIERS, YEAR } from '@/apps/cortex/tiers.js';

// µSv/h of the shutdown dose rate plots, the tiers are in Sv/h
const DOSE_SCALE = 1e6;
// times after shutdown of the findings' tables, in seconds
export const FINDING_SECONDS = [0, DAY, 7 * DAY, YEAR / 12, YEAR, 10 * YEAR, 100 * YEAR, 1000 * YEAR];

// POSIT: the legends of slab.py.jinja's activity and decay heat by nuclide
const NOT_NUCLIDES = ['Others', 'Total'];

// POSIT: slab.py.jinja WASTE_SUMMARY_METRICS, the legends of the waste plots
const WASTE = {
    fetter: 'Fetter et al. (1990)',
    long: 'NRC Table 1 (long-lived)',
    shortA: 'NRC Table 2 Class A',
    shortB: 'NRC Table 2 Class B',
    shortC: 'NRC Table 2 Class C',
};

// years after shutdown from which a series is below a limit, 0 if it always
// is, null if it isn't at the end
export const belowAfter = (series, limit) => {
    let i = series.y.length;
    while (i > 0 && series.y[i - 1] < limit) {
        i--;
    }
    if (i === series.y.length) {
        return null;
    }
    return i === 0 ? 0 : series.x[i];
};

// activity or decay heat of the layer: the dominant nuclide over time, and
// the total and largest nuclide at each of FINDING_SECONDS
export const decayFindings = (report) => {
    if (! report) {
        return null;
    }
    const t = series(report, 'Total');
    const n = report.plots.filter((p) => ! NOT_NUCLIDES.includes(p.label));
    if (! t || ! n.length) {
        return null;
    }
    const x = report.x_points;
    const largest = x.map((_, i) => n.reduce((a, b) => b.points[i] > a.points[i] ? b : a));
    return {
        eras: runs(x, largest.map((p) => p.label)).map((r) => ({ ...nuclide(r.key), from: r.from, to: r.to })),
        rows: FINDING_SECONDS.map((s) => {
            const i = valueIndex(x, s / YEAR);
            if (i === null) {
                return null;
            }
            return {
                seconds: s,
                total: t.y[i],
                remaining: t.y[0] ? t.y[i] / t.y[0] : null,
                largest: {
                    ...nuclide(largest[i].label),
                    percent: t.y[i] ? 100 * largest[i].points[i] / t.y[i] : 0,
                },
            };
        }).filter(Boolean),
        shutdown: t.y[0],
        years: x.at(-1),
    };
};

// a time after shutdown to two significant digits, e.g. 13 years
export const formatYears = (years) => {
    const f = (v, unit) => {
        const n = Number(v.toPrecision(2));
        return `${n} ${unit}${n === 1 ? '' : 's'}`;
    };
    const s = years * YEAR;
    if (s < DAY) {
        return f(s / 3600, 'hour');
    }
    if (s < YEAR) {
        return f(s / DAY, 'day');
    }
    return f(years, 'year');
};

// stats of the plots of the layer which is made of the material, see
// sirepo.template.cortex _pathway_layer
// POSIT: sirepo.template.cortex _REPORT_TITLE
export const layerStats = (isPlasmaFacing) => isPlasmaFacing
    ? {
        activity: 'activity_cell_Armor',
        decay_heat: 'decayheat_Armor',
        dose: 'sdr_layer_00_Armor_OB_1_b6',
        label: 'Armor',
        waste: 'waste_summary_Armor',
        wasteScaled: 'waste_summary_Armor_struct_scaled',
    }
    : {
        activity: 'activity_cell_First_wall',
        decay_heat: 'decayheat_First_wall',
        dose: 'sdr_layer_01_First_Wall_OB_1_b6',
        label: 'First Wall',
        waste: 'waste_summary_First_wall',
        wasteScaled: 'waste_summary_First_wall_struct_scaled',
    };

// NRC class of 10 CFR 61.55 by the ratings of its tables
// POSIT: slab.py.jinja _classify_from_ratios, which shades the waste plots, as
// is sirepo.template.cortex _nrc_class, so a change to one is a change to both
export const nrcClass = (long, shortA, shortB, shortC) => {
    const table2 = () => {
        if (shortA < 1) {
            return 'Class A';
        }
        if (shortB < 1) {
            return 'Class B';
        }
        return shortC < 1 ? 'Class C' : 'GTCC';
    };
    const isShort = shortA > 0 || shortB > 0 || shortC > 0;
    if (long > 0) {
        if (long < 0.1) {
            return isShort ? table2() : 'Class A';
        }
        if (long < 1) {
            return ! isShort || shortC < 1 ? 'Class C' : 'GTCC';
        }
        return 'GTCC';
    }
    return isShort ? table2() : 'Class A';
};

// waste disposal rating and shutdown dose rate of the layer: when they're
// below each tier's limit, the NRC class over time, and the values at each of
// FINDING_SECONDS
export const wasteFindings = (waste, wasteScaled, dose) => {
    const f = waste && series(waste, WASTE.fetter);
    const d = dose && dose.plots.length ? { x: dose.x_points, y: dose.plots[0].points } : null;
    if (! f && ! d) {
        return null;
    }
    const rv = { years: (f || d).x.at(-1) };
    if (f) {
        const c = [WASTE.long, WASTE.shortA, WASTE.shortB, WASTE.shortC].map((l) => series(waste, l));
        const k = c.every(Boolean)
            ? f.x.map((_, i) => nrcClass(...c.map((s) => s.y[i])))
            : null;
        const s = wasteScaled && series(wasteScaled, WASTE.fetter);
        rv.rating = {
            crossings: crossings(f, TIERS.waste_disposal_rating),
            min: Math.min(...f.y),
            shutdown: f.y[0],
        };
        rv.classes = k && runs(f.x, k).map((r) => ({ name: r.key, from: r.from, to: r.to }));
        rv.scaled = s && {
            crossings: crossings(s, TIERS.waste_disposal_rating),
            min: Math.min(...s.y),
            shutdown: s.y[0],
        };
        rv.ratingRows = FINDING_SECONDS.map((t) => {
            const i = valueIndex(f.x, t / YEAR);
            return i === null ? null : { seconds: t, rating: f.y[i], nrcClass: k && k[i] };
        });
    }
    if (d) {
        rv.dose = {
            crossings: crossings(d, TIERS.contact_dose, DOSE_SCALE),
            min: Math.min(...d.y),
            shutdown: d.y[0],
        };
        rv.doseRows = FINDING_SECONDS.map((t) => {
            const i = valueIndex(d.x, t / YEAR);
            return i === null ? null : d.y[i];
        });
    }
    rv.rows = FINDING_SECONDS.map((t, i) => ({
        seconds: t,
        rating: rv.ratingRows?.[i]?.rating,
        nrcClass: rv.ratingRows?.[i]?.nrcClass,
        dose: rv.doseRows?.[i],
    })).filter((r) => r.rating !== undefined || (r.dose !== undefined && r.dose !== null));
    delete rv.ratingRows;
    delete rv.doseRows;
    return rv;
};

// when a series is below each of the tiers' limits until the end, from the
// highest limit, for the limits it starts above
const crossings = (series, tiers, scale = 1) => {
    const rv = [];
    for (const b of tiers.bands.slice(1).reverse()) {
        const l = b.min * scale;
        if (series.y[0] < l) {
            continue;
        }
        rv.push({
            // the tier below the limit
            band: tiers.bands[tiers.bands.indexOf(b) - 1].label,
            limit: l,
            tick: b.tick,
            years: belowAfter(series, l),
        });
    }
    return rv;
};

// a nuclide's name and half-life of its legend, e.g. Fe55 (2.75 y)
const nuclide = (label) => {
    const m = label.match(/^(\S+)\s*\((.*)\)$/);
    return m ? { name: m[1], halfLife: m[2], label } : { name: label, halfLife: '', label };
};

// stretches of consecutive points by a key of each point
const runs = (x, keys) => {
    const rv = [];
    for (let i = 0; i < x.length; i++) {
        if (rv.length && rv.at(-1).key === keys[i]) {
            rv.at(-1).to = x[i];
        }
        else {
            rv.push({ key: keys[i], from: x[i], to: x[i] });
        }
    }
    return rv;
};

// a plot's points of a legend, x in years
const series = (report, label) => {
    const p = report.plots.find((p) => p.label === label);
    return p ? { x: report.x_points, y: p.points } : null;
};

// the point nearest a time, by its log, null if the time isn't in the plot
const valueIndex = (x, years) => {
    if (years === 0) {
        return 0;
    }
    if (years > x.at(-1) * 1.01) {
        return null;
    }
    let rv = 0;
    for (let i = 1; i < x.length; i++) {
        if (Math.abs(Math.log(x[i] / years)) < Math.abs(Math.log(x[rv] / years))) {
            rv = i;
        }
    }
    return rv;
};
