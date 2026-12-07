// tiers of the cortex pathway analysis metrics and cooling times, shared by
// the analysis and the findings of each neutronics tab

export const DAY = 24 * 3600;
// POSIT: sirepo.template.cortex _SECONDS_PER_YEAR
export const YEAR = 365 * DAY;
// units of a cooling time's label, largest first
const COOLING_UNITS = [
    { name: 'year', seconds: YEAR },
    { name: 'month', seconds: YEAR / 12 },
    { name: 'week', seconds: 7 * DAY },
    { name: 'day', seconds: DAY },
];
// tiers of a metric, shown on a log scale from min to max with the total, and
// as a muted background of each value, none for the first tier. Each band is
// from its min to the next band's min, tick labels the min.
// Colors as slab.py.jinja CLASS_COLORS
export const TIERS = {
    contact_dose: {
        min: 1e-6,
        max: 1e4,
        bands: [
            { min: 1e-6, label: 'Hands-on', color: '#2ca02c' },
            { min: 1e-5, label: 'Shielded hands-on', color: '#daa520', tick: '10 µSv/h', valueClass: 'sr-tier-value-1' },
            { min: 2e-3, label: 'Remote', color: '#ff8c00', tick: '2 mSv/h', valueClass: 'sr-tier-value-2' },
            { min: 1e-2, label: 'Beyond remote handling', color: '#d62728', tick: '10 mSv/h', tickRow: 1, valueClass: 'sr-tier-value-3' },
        ],
        caption: 'Contact dose rate limits for recycling fusion materials: hands-on handling below 10 µSv/h, shielded hands-on below 2 mSv/h and remote handling below 10 mSv/h, e.g. Gilbert et al., Waste assessment of European DEMO fusion reactor designs, Fusion Engineering and Design (2018). The contact dose rate is at the material\'s surface, whatever the amount of the material.',
    },
    waste_disposal_rating: {
        min: 1e-3,
        max: 1e2,
        bands: [
            { min: 1e-3, label: 'Class A', color: '#2ca02c' },
            { min: 0.1, label: 'Class C', color: '#ff8c00', tick: '0.1', valueClass: 'sr-tier-value-2' },
            { min: 1, label: 'Exceeds Class C', color: '#d62728', tick: '1', valueClass: 'sr-tier-value-3' },
        ],
        caption: 'The rating sums each radionuclide\'s specific activity relative to its limit (Fetter et al., 1990, which extends the NRC Class C limits for long-lived radionuclides, 10 CFR 61.55). As for those, below 0.1 of the limits is Class A, up to 1 is Class C, and above 1 isn\'t suitable for near-surface disposal. The NRC classification below also considers short-lived radionuclides, so it may differ.',
    },
};
// NRC waste classes, as openmc.Material.waste_classification names them
export const WASTE_CLASSES = {
    'Class A': 'the least restrictive class for near-surface disposal',
    'Class B': 'near-surface disposal, in a stable waste form',
    'Class C': 'near-surface disposal, in a stable form with barriers against intrusion',
    GTCC: 'greater than Class C, generally not acceptable for near-surface disposal',
};

// a cooling time, e.g. 1 month, or the time of the depletion step used, which
// may differ from the one selected
export const coolingLabel = (seconds) => {
    for (const u of COOLING_UNITS) {
        const n = Math.round(seconds / u.seconds);
        if (n >= 1 && Math.abs(n * u.seconds - seconds) < 1) {
            return `${n} ${u.name}${n === 1 ? '' : 's'}`;
        }
    }
    return seconds < YEAR
        ? `${(seconds / DAY).toPrecision(3)} days`
        : `${(seconds / YEAR).toPrecision(3)} years`;
};

// a value's muted background class by its tier, none for the first
export const tierValueClass = (tiers, value) => tiers?.bands.findLast((b) => value >= b.min)?.valueClass;
