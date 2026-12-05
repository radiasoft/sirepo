<template>
    <VCortexCard
        v-if="decay || waste"
        v-bind:title="`Findings: ${stats.label}`"
    >
        <div v-if="decay" class="row">
            <div class="col-lg-5">
                <p>
                    <b>{{ DECAY[section].label }}:</b>
                    {{ formatValue(decay.shutdown) }} {{ DECAY[section].units }} at shutdown,
                    {{ formatFraction(decayRow(10 * YEAR)?.remaining) }} of that after
                    10 years and {{ formatFraction(decayRow(100 * YEAR)?.remaining) }}
                    after 100 years.
                </p>
                <p>
                    <b>Largest radionuclide over time:</b>{{ ' ' }}
                    <template v-for="(e, i) in decay.eras" v-bind:key="i">
                        {{ i ? ', ' : '' }}{{ e.label }}
                        {{ i ? `from ${formatYears(e.from)}` : 'from shutdown' }}</template>.
                </p>
                <div v-if="coolingSeconds.length" class="text-muted small">
                    Select a radionuclide to see how it was produced
                    (Isotopic Pathway Analysis).
                </div>
            </div>
            <div class="col-lg-7">
                <table class="table table-sm">
                    <thead>
                        <tr>
                            <th>After shutdown</th>
                            <th class="text-end">{{ DECAY[section].units }}</th>
                            <th class="text-end">Remaining</th>
                            <th>Largest radionuclide</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-for="r in decay.rows" v-bind:key="r.seconds">
                            <td>{{ timeLabel(r.seconds) }}</td>
                            <td class="text-end">{{ formatValue(r.total) }}</td>
                            <td class="text-end">{{ r.seconds ? formatFraction(r.remaining) : '' }}</td>
                            <td>
                                <a
                                    v-if="canAnalyze(r.seconds)"
                                    href="#"
                                    v-on:click.prevent="analyze(DECAY[section].metric, r.seconds, r.largest.name)"
                                >{{ r.largest.name }}</a>
                                <span v-else>{{ r.largest.name }}</span>
                                <span class="text-muted">
                                    ({{ r.largest.halfLife }}) {{ formatPercent(r.largest.percent) }}
                                </span>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </div>
        <div v-if="waste" class="row">
            <div class="col-lg-5">
                <p v-if="waste.rating">
                    <b>Waste disposal rating (Fetter):</b>
                    {{ crossingText(waste.rating, TIERS.waste_disposal_rating, formatRating, true) }}
                </p>
                <p v-if="isScaledShown()">
                    <b>Structure alone:</b>
                    {{ crossingText(waste.scaled, TIERS.waste_disposal_rating, formatRating, true) }}
                </p>
                <p v-if="waste.classes">
                    <b>NRC class (10 CFR 61.55):</b>{{ ' ' }}
                    <template v-for="(c, i) in waste.classes" v-bind:key="i">
                        {{ i ? ', ' : '' }}{{ c.name }}
                        {{ i ? `from ${formatYears(c.from)}` : 'from shutdown' }}</template>.
                    <span v-if="stricter() === 'fetter'">
                        The Fetter rating is in a stricter tier at times: it
                        limits more long-lived radionuclides than the NRC
                        tables, and some differently.
                    </span>
                    <span v-else-if="stricter() === 'nrc'">
                        The NRC class is stricter than the Fetter rating's tier
                        at times: their limits for the same long-lived
                        radionuclides differ, and the NRC also limits
                        short-lived ones (Table 2).
                    </span>
                </p>
                <p v-if="waste.dose">
                    <b>Shutdown dose rate:</b>
                    {{ crossingText(waste.dose, TIERS.contact_dose, formatDose) }}
                </p>
                <div v-if="waste.dose" class="text-muted small mb-2">
                    The shutdown dose rate is in place, from the whole blanket.
                    The 10 mSv/h, 2 mSv/h and 10 µSv/h handling limits are for
                    the contact dose rate of a removed component, which the
                    Isotopic Pathway Analysis reports.
                </div>
                <div v-if="coolingSeconds.length && waste.rating" class="text-muted small">
                    Select Analyze to see which radionuclides set the rating.
                </div>
            </div>
            <div class="col-lg-7">
                <table class="table table-sm">
                    <thead>
                        <tr>
                            <th>After shutdown</th>
                            <th v-if="waste.rating" class="text-end">Rating</th>
                            <th v-if="waste.classes">NRC class</th>
                            <th v-if="waste.dose" class="text-end">Dose rate</th>
                            <th v-if="coolingSeconds.length && waste.rating"></th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-for="r in waste.rows" v-bind:key="r.seconds">
                            <td>{{ timeLabel(r.seconds) }}</td>
                            <td
                                v-if="waste.rating"
                                class="text-end"
                                v-bind:class="tierValueClass(TIERS.waste_disposal_rating, r.rating)"
                            >{{ formatRating(r.rating) }}</td>
                            <td v-if="waste.classes">{{ r.nrcClass }}</td>
                            <td v-if="waste.dose" class="text-end">{{ formatDose(r.dose) }}</td>
                            <td v-if="coolingSeconds.length && waste.rating">
                                <a
                                    v-if="canAnalyze(r.seconds)"
                                    href="#"
                                    v-on:click.prevent="analyze('waste_disposal_rating', r.seconds)"
                                >Analyze</a>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </div>
    </VCortexCard>
</template>

<script setup>
 import VCortexCard from '@/apps/cortex/VCortexCard.vue';
 import { TIERS, YEAR, coolingLabel, tierValueClass } from '@/apps/cortex/tiers.js';
 import { computed } from 'vue';
 import { decayFindings, formatYears, layerStats, wasteFindings } from '@/apps/cortex/layerFindings.js';
 import { util } from '@/services/util.js';

 const props = defineProps({
     // cooling times of the pathway analysis, empty without it
     coolingSeconds: {
         type: Array,
         default: () => [],
     },
     isPlasmaFacing: Boolean,
     // the section's reports, see VNeutronics rebuildReports
     reports: Array,
     // POSIT: the sections of sirepo.template.cortex _REPORT_GROUP
     section: String,
 });

 // emits the pathway analysis to run: metric, coolingSeconds and nuclide
 const emit = defineEmits(['analyze']);

 // POSIT: sirepo.template.cortex _REPORT_GROUP and _PATHWAY_METRICS
 const DECAY = {
     activity: { label: 'Activity', metric: 'activity', units: 'Bq/kg' },
     decay_heat: { label: 'Decay heat', metric: 'decay_heat', units: 'W/cm³' },
 };

 const analyze = (metric, coolingSeconds, nuclide) => {
     emit('analyze', { metric, coolingSeconds, nuclide });
 };

 const canAnalyze = (seconds) => props.coolingSeconds.some((s) => Math.abs(s - seconds) < 1);

 // a value at shutdown and when it's below each tier's limit, with the tiers'
 // labels if isBand
 const crossingText = (findings, tiers, format, isBand) => {
     const band = (label) => isBand ? ` (${label})` : '';
     const s = `${format(findings.shutdown)} at shutdown`;
     if (! findings.crossings.length) {
         return `${s}, below ${tiers.bands[1].tick}${band(tiers.bands[0].label)} throughout.`;
     }
     const rv = [s + band(tiers.bands.findLast((b) => findings.shutdown >= b.min).label)];
     for (const c of findings.crossings) {
         if (c.years === null) {
             rv.push(
                 `still above ${c.tick} at ${formatYears(waste.value.years)}`
                     + ` (lowest ${format(findings.min)})`,
             );
             break;
         }
         rv.push(`below ${c.tick}${band(c.band)} from ${formatYears(c.years)}`);
     }
     return rv.join(', ') + '.';
 };

 const decay = computed(() => DECAY[props.section] ? decayFindings(report(stats.value[props.section])) : null);

 const decayRow = (seconds) => decay.value.rows.find((r) => r.seconds === seconds);

 // a dose rate in µSv/h, in the largest unit it's at least 1 of
 const formatDose = (value) => {
     for (const [u, f] of [['Sv/h', 1e6], ['mSv/h', 1e3]]) {
         if (value >= f) {
             return `${formatNumber(value / f)} ${u}`;
         }
     }
     return `${formatNumber(value)} µSv/h`;
 };

 const formatFraction = (fraction) => fraction == null ? '' : formatPercent(100 * fraction);

 // three significant digits, large ones as exponentials
 const formatNumber = (value) => value < 1e5 ? String(Number(value.toPrecision(3))) : value.toExponential(2);

 // a percent to two significant digits, small ones as exponentials
 const formatPercent = (percent) => {
     if (percent >= 10) {
         return percent.toFixed(0) + '%';
     }
     return (percent >= 0.01 ? percent.toPrecision(2) : percent.toExponential(1)) + '%';
 };

 const formatRating = (value) => value.toPrecision(3);

 const formatValue = (value) => util.formatExponential(value) || '0';

 // the structure alone, unless the layer is all structure
 const isScaledShown = () => {
     const s = waste.value.scaled;
     return s && Math.abs(s.shutdown - waste.value.rating.shutdown) > 1e-6 * waste.value.rating.shutdown;
 };

 const report = (stat) => props.reports.find((r) => r.stat === stat);

 const stats = computed(() => layerStats(props.isPlasmaFacing));

 // which of the Fetter rating's tier and the NRC class is stricter at some
 // time, fetter or nrc, null if they agree
 const stricter = () => {
     // POSIT: the tiers of TIERS.waste_disposal_rating
     const n = { 'Class A': 0, 'Class B': 1, 'Class C': 1, GTCC: 2 };
     for (const r of waste.value.rows) {
         if (! r.nrcClass || r.rating === undefined) {
             continue;
         }
         const f = r.rating >= 1 ? 2 : r.rating >= 0.1 ? 1 : 0;
         if (f !== n[r.nrcClass]) {
             return f > n[r.nrcClass] ? 'fetter' : 'nrc';
         }
     }
     return null;
 };

 const timeLabel = (seconds) => seconds ? coolingLabel(seconds) : 'Shutdown';

 const waste = computed(() => props.section === 'waste_dose'
     ? wasteFindings(
         report(stats.value.waste),
         report(stats.value.wasteScaled),
         report(stats.value.dose),
     )
     : null);
</script>
