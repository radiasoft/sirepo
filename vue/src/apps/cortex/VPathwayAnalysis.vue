<template>
    <div class="row">
        <div class="col-lg-4">
            <VCortexCard title="Analysis">
                <div class="mb-3">
                    <label class="form-label" for="sr-pathway-metric">Metric</label>
                    <select
                        id="sr-pathway-metric"
                        class="form-select"
                        v-model="metric"
                    >
                        <option
                            v-for="m in options.metrics"
                            v-bind:key="m"
                            v-bind:value="m"
                        >{{ metricLabel(m) }}</option>
                    </select>
                </div>
                <div class="mb-3">
                    <label class="form-label" for="sr-pathway-cooling">Time After Shutdown</label>
                    <select
                        id="sr-pathway-cooling"
                        class="form-select"
                        v-model="coolingSeconds"
                    >
                        <option
                            v-for="c in options.coolingSeconds"
                            v-bind:key="c"
                            v-bind:value="c"
                        >{{ coolingLabel(c) }}</option>
                    </select>
                </div>
                <div class="mb-3">
                    <label class="form-label" for="sr-pathway-origins">Origins</label>
                    <select
                        id="sr-pathway-origins"
                        class="form-select"
                        v-model="origins"
                    >
                        <option
                            v-for="o in ORIGINS"
                            v-bind:key="o.value"
                            v-bind:value="o.value"
                        >{{ o.label }}</option>
                    </select>
                </div>
                <button
                    type="button"
                    class="btn btn-outline-primary"
                    v-bind:disabled="isRunning"
                    v-on:click="run"
                >
                    Run Analysis
                </button>
                <div v-if="error" class="text-danger mt-3">{{ error }}</div>
                <div class="text-muted small mt-3">
                    Attributes the metric of the layer made of this material,
                    at the time after shutdown, to the elements or nuclides the
                    layer was made of.
                </div>
            </VCortexCard>
        </div>
        <div class="col-lg-8">
            <VCortexCard title="Origins">
                <div v-if="isRunning">
                    <span class="bi bi-hourglass-split"></span>
                    Analyzing, which may take a minute or two...
                </div>
                <div v-else-if="result">
                    <div class="mb-2">
                        <b>{{ metricLabel(result.metric) }}</b>
                        of the {{ layerLabel(result.layer) }} layer,
                        {{ coolingLabel(result.coolingSeconds) }} after shutdown:
                        {{ formatValue(result.total) }} {{ result.units }}
                    </div>
                    <div v-if="tiers" class="mb-3">
                        <div class="sr-tier-scale">
                            <div
                                v-for="(b, i) in tiers.bands"
                                v-bind:key="b.label"
                                class="sr-tier-band"
                                v-bind:style="{ left: tierPosition(b.min) + '%', width: (tierPosition(tierMax(i)) - tierPosition(b.min)) + '%', background: b.color }"
                                v-bind:title="b.label"
                            >{{ b.label }}</div>
                            <div
                                class="sr-tier-marker"
                                v-bind:style="{ left: tierPosition(result.total) + '%' }"
                            ></div>
                            <div
                                class="sr-tier-marker-label small"
                                v-bind:style="markerLabelStyle()"
                            >{{ formatValue(result.total) }} {{ result.units }}</div>
                        </div>
                        <div class="sr-tier-ticks small text-muted">
                            <span
                                v-for="b in tiers.bands.slice(1)"
                                v-bind:key="b.min"
                                v-bind:style="{ left: tierPosition(b.min) + '%', top: b.tickRow ? '1.1rem' : 0 }"
                            >{{ b.tick }}</span>
                        </div>
                        <div class="text-muted small">{{ tiers.caption }}</div>
                    </div>
                    <div v-if="result.wasteClass" class="mb-2">
                        Waste classification (NRC, 10 CFR 61.55): {{ result.wasteClass }}
                        <span v-if="WASTE_CLASSES[result.wasteClass]" class="text-muted">
                            &mdash; {{ WASTE_CLASSES[result.wasteClass] }}
                        </span>
                    </div>
                    <div class="fw-bold mt-3">Original components</div>
                    <div class="text-muted small">
                        The share of the {{ metricLabel(result.metric).toLowerCase() }}
                        that comes from each {{ result.byElement ? 'element' : 'nuclide' }}
                        the layer was made of.
                    </div>
                    <table class="table table-sm">
                        <thead>
                            <tr>
                                <th>{{ result.byElement ? 'Element' : 'Nuclide' }}</th>
                                <th class="text-end">Mass</th>
                                <th class="text-end">Contribution</th>
                                <th class="text-end">{{ result.units || 'Value' }}</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="r in result.rows" v-bind:key="r.name">
                                <td>
                                    {{ r.name }}
                                    <span v-if="isImpurity(r)" class="badge bg-warning-subtle text-warning-emphasis ms-1">impurity</span>
                                </td>
                                <td class="text-end">{{ formatComposition(r.composition) }}</td>
                                <td class="text-end">{{ r.percent.toFixed(2) }}%</td>
                                <td class="text-end" v-bind:class="valueClass(r.value)">{{ formatValue(r.value) }}</td>
                            </tr>
                        </tbody>
                    </table>
                    <div v-if="result.rows.some(isImpurity)" class="text-muted small mb-2">
                        <span class="badge bg-warning-subtle text-warning-emphasis">impurity</span>
                        under {{ IMPURITY.composition }}% of the layer's mass before
                        irradiation, but at least {{ IMPURITY.factor }} times that share
                        of the {{ metricLabel(result.metric).toLowerCase() }}.
                    </div>
                    <div v-if="result.untraced.percent >= 0.01" class="text-muted small mb-2">
                        {{ result.untraced.percent.toFixed(2) }}% of the
                        {{ metricLabel(result.metric).toLowerCase() }} comes from the
                        smallest contributing radionuclides, which weren't traced
                        to their origins.
                    </div>
                    <div class="fw-bold mt-3">Radionuclides</div>
                    <div class="text-muted small">
                        The nuclides which carry the
                        {{ metricLabel(result.metric).toLowerCase() }}. Select one to
                        see how it was produced.
                    </div>
                    <table class="table table-sm">
                        <thead>
                            <tr>
                                <th>Nuclide</th>
                                <th class="text-end">Contribution</th>
                                <th class="text-end">{{ result.units || 'Value' }}</th>
                            </tr>
                        </thead>
                        <tbody>
                            <template v-for="r in result.radionuclides" v-bind:key="r.name">
                                <tr
                                    v-bind:class="{ 'sr-pathway-row': isNuclide(r.name), 'table-active': pathways[r.name] }"
                                    v-on:click="isNuclide(r.name) && selectNuclide(r.name)"
                                >
                                    <td>
                                        <span
                                            v-if="isNuclide(r.name)"
                                            class="bi"
                                            v-bind:class="pathways[r.name] ? 'bi-chevron-down' : 'bi-chevron-right'"
                                        ></span>
                                        {{ r.name }}
                                    </td>
                                    <td class="text-end">{{ r.percent.toFixed(2) }}%</td>
                                    <td class="text-end" v-bind:class="valueClass(r.value)">{{ formatValue(r.value) }}</td>
                                </tr>
                                <tr v-if="pathways[r.name]">
                                    <td colspan="3" class="ps-4">
                                        <div v-if="pathways[r.name].isLoading">
                                            <span class="bi bi-hourglass-split"></span>
                                            Tracing...
                                        </div>
                                        <div v-else-if="pathways[r.name].error" class="text-danger">
                                            {{ pathways[r.name].error }}
                                        </div>
                                        <div v-else-if="pathways[r.name].result">
                                            <div>
                                                <b>Produced from:</b>
                                                {{ formatOrigins(pathways[r.name].result.origins) }}
                                            </div>
                                            <div v-if="pathways[r.name].result.chain.length > 1">
                                                <b>Main pathway:</b>
                                                <template
                                                    v-for="(c, i) in pathways[r.name].result.chain"
                                                    v-bind:key="i"
                                                >
                                                    <span v-if="c.channel" class="text-muted">
                                                        &rarr; {{ channel(c.channel).label }} &rarr;
                                                    </span>
                                                    {{ c.name }}
                                                </template>
                                                <VTooltip
                                                    class="text-muted ms-1"
                                                    v-bind:tooltip="chainDescription(pathways[r.name].result.chain)"
                                                />
                                            </div>
                                            <div v-else-if="pathways[r.name].result.chain.length">
                                                In the material from the start.
                                            </div>
                                        </div>
                                    </td>
                                </tr>
                            </template>
                        </tbody>
                    </table>
                    <div v-if="channelsShown.length" class="text-muted small mb-2">
                        <div v-for="c in channelsShown" v-bind:key="c.label">
                            <b>{{ c.label }}</b> {{ c.description }}
                        </div>
                    </div>
                    <div v-if="result.skipped.length" class="text-muted small">
                        Not traced: {{ result.skipped.join(', ') }}
                    </div>
                </div>
                <div v-else class="text-muted">
                    Select a metric and run the analysis.
                </div>
            </VCortexCard>
        </div>
    </div>
</template>

<script setup>
 import VCortexCard from '@/apps/cortex/VCortexCard.vue';
 import VTooltip from '@/components/VTooltip.vue';
 import { db } from '@/apps/cortex/db.js';
 import { computed, reactive, ref, watch } from 'vue';
 import { useRoute } from 'vue-router';
 import { util } from '@/services/util.js';

 const props = defineProps({
     materialId: String,
     // report name, e.g. hcpbSlabAnimation
     neutronics: String,
     // the summary's pathway: coolingSeconds and metrics, see
     // sirepo.template.cortex.pathway_options
     options: Object,
 });

 const DAY = 24 * 3600;
 // reactions and decays which produce a nuclide in a pathway, by the depletion
 // chain's reaction or decay type
 const CHANNELS = {
     '(n,gamma)': { label: '(n,γ)', description: 'neutron capture, emitting a gamma ray' },
     '(n,2n)': { label: '(n,2n)', description: 'neutron in, two neutrons out' },
     '(n,3n)': { label: '(n,3n)', description: 'neutron in, three neutrons out' },
     '(n,4n)': { label: '(n,4n)', description: 'neutron in, four neutrons out' },
     '(n,p)': { label: '(n,p)', description: 'neutron in, proton out' },
     '(n,a)': { label: '(n,α)', description: 'neutron in, alpha particle out' },
     fission: { label: 'fission', description: 'neutron-induced fission' },
     alpha: { label: 'α', description: 'alpha decay' },
     'beta-': { label: 'β⁻', description: 'beta-minus decay' },
     'beta-,alpha': { label: 'β⁻,α', description: 'beta-minus decay, then alpha emission' },
     'beta-,beta-': { label: 'β⁻β⁻', description: 'double beta-minus decay' },
     'beta-,n': { label: 'β⁻,n', description: 'beta-minus decay, then neutron emission' },
     'ec/beta+': { label: 'EC/β⁺', description: 'electron capture or beta-plus decay' },
     IT: { label: 'IT', description: 'isomeric transition, from an excited state' },
 };
 // POSIT: sirepo.template.cortex _SECONDS_PER_YEAR
 const YEAR = 365 * DAY;
 // units of a cooling time's label, largest first
 const COOLING_UNITS = [
     { name: 'year', seconds: YEAR },
     { name: 'month', seconds: YEAR / 12 },
     { name: 'week', seconds: 7 * DAY },
     { name: 'day', seconds: DAY },
 ];
 // labels of sirepo.template.cortex _PATHWAY_METRICS, which the summary's
 // pathway options list
 const METRIC_LABELS = {
     activity: 'Activity',
     contact_dose: 'Contact Dose Rate',
     decay_heat: 'Decay Heat',
     waste_disposal_rating: 'Waste Disposal Rating',
 };
 const ORIGINS = [
     { value: 'element', label: 'Elements' },
     { value: 'nuclide', label: 'Nuclides' },
 ];
 // largest radionuclides whose pathways are expanded with a new result
 const PATHWAYS_EXPANDED = 3;
 // an origin which is a small part of the layer, but a large part of the metric
 const IMPURITY = { composition: 1, factor: 10, percent: 1 };
 // tiers of a metric, shown on a log scale from min to max with the total, and
 // as a muted background of each value, none for the first tier. Each band is
 // from its min to the next band's min, tick labels the min.
 // Colors as slab.py.jinja CLASS_COLORS
 const TIERS = {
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
 const WASTE_CLASSES = {
     'Class A': 'the least restrictive class for near-surface disposal',
     'Class B': 'near-surface disposal, in a stable waste form',
     'Class C': 'near-surface disposal, in a stable form with barriers against intrusion',
     GTCC: 'greater than Class C, generally not acceptable for near-surface disposal',
 };
 // waste classification, the time of the summary's activity and decay heat
 const coolingSeconds = ref(100 * YEAR);
 const error = ref('');
 const isRunning = ref(false);
 const metric = ref(props.options.metrics[0]);
 const origins = ref(ORIGINS[0].value);
 // production pathway of each expanded radionuclide of result, by name:
 // isLoading, error and result
 const pathways = reactive({});
 const result = ref(null);
 const route = useRoute();
 // a public (featured) material is viewed by its id, not the owner's sim
 const isPublic = route.name === 'view';

 // label and description of a reaction or decay in a pathway
 const channel = (name) => CHANNELS[name] || { label: name, description: name };

 // reactions and decays in a pathway, each once, in order
 const chainChannels = (chain) => [
     ...new Set(chain.filter((c) => c.channel).map((c) => c.channel)),
 ].map(channel);

 // tooltip of a pathway's info icon, each reaction and decay
 const chainDescription = (chain) => chainChannels(chain)
     .map((c) => `${c.label}: ${c.description}`)
     .join('; ');

 // legend of the reactions and decays in the expanded pathways
 const channelsShown = computed(() => {
     const rv = {};
     for (const p of Object.values(pathways)) {
         for (const c of chainChannels(p.result?.chain || [])) {
             rv[c.label] = c;
         }
     }
     return Object.values(rv).sort((a, b) => a.label.localeCompare(b.label));
 });

 // a cooling time, e.g. 1 month, or the time of the depletion step used, which
 // may differ from the one selected
 const coolingLabel = (seconds) => {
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

 // percent of the layer's mass, small ones to two significant digits
 const formatComposition = (percent) => {
     if (percent == null) {
         return '';
     }
     return (percent >= 0.01 ? percent.toFixed(2) : percent.toPrecision(2)) + '%';
 };

 const formatOrigins = (origins) => {
     const o = origins.filter((x) => x.percent >= 0.01).slice(0, 3);
     return o.length
         ? o.map((x) => `${x.name} ${x.percent.toFixed(2)}%`).join(', ')
         : 'not attributed to the original components';
 };

 const formatValue = (value) => util.formatExponential(value) || '0';

 const isImpurity = (row) => row.composition != null
     && row.composition < IMPURITY.composition
     && row.percent >= IMPURITY.percent
     && row.percent >= IMPURITY.factor * row.composition;

 // the row which sums the rest isn't a nuclide
 const isNuclide = (name) => name !== 'Other';

 // POSIT: the material names in slab.py.jinja's cell_material_map.csv
 const layerLabel = (layer) => layer.replace(/_/g, ' ');

 // the label of the total above its marker, kept within the scale at its ends
 const markerLabelStyle = () => {
     const p = tierPosition(result.value.total);
     return {
         left: p + '%',
         transform: `translateX(${p < 10 ? 0 : p > 90 ? -100 : -50}%)`,
     };
 };

 const metricLabel = (value) => METRIC_LABELS[value] || value;

 const run = async () => {
     error.value = '';
     isRunning.value = true;
     // the model whose result this is, see the props.neutronics watch
     const n = props.neutronics;
     try {
         const r = await db.pathwayAnalysis(
             props.materialId,
             isPublic,
             n,
             metric.value,
             origins.value === 'element',
             coolingSeconds.value,
         );
         // another model may have been selected while this one was analyzed
         if (props.neutronics !== n) {
             return;
         }
         if (r.error) {
             error.value = r.error;
             result.value = null;
             return;
         }
         resetPathway();
         result.value = r;
         for (const x of r.radionuclides.slice(0, PATHWAYS_EXPANDED)) {
             if (r.pathways[x.name]) {
                 pathways[x.name] = { isLoading: false, error: '', result: r.pathways[x.name] };
             }
         }
     }
     catch (e) {
         error.value = 'Unable to run the analysis, please try again';
         result.value = null;
     }
     finally {
         isRunning.value = false;
     }
 };

 const resetPathway = () => {
     for (const k of Object.keys(pathways)) {
         delete pathways[k];
     }
 };

 const selectNuclide = async (nuclide) => {
     if (pathways[nuclide]) {
         delete pathways[nuclide];
         return;
     }
     // traced by the analysis
     if (result.value.pathways[nuclide]) {
         pathways[nuclide] = { isLoading: false, error: '', result: result.value.pathways[nuclide] };
         return;
     }
     pathways[nuclide] = { isLoading: true, error: '', result: null };
     // the reactive entry, which is replaced if the nuclide is collapsed and
     // expanded again, or removed with the result
     const p = pathways[nuclide];
     // is the reply still for an expanded nuclide of this result
     const isCurrent = () => pathways[nuclide] === p;
     try {
         const r = await db.pathwayNuclide(
             props.materialId,
             isPublic,
             props.neutronics,
             nuclide,
             result.value.coolingRequest,
         );
         if (! isCurrent()) {
             return;
         }
         if (r.error) {
             p.error = r.error;
             return;
         }
         p.result = r;
     }
     catch (e) {
         if (isCurrent()) {
             p.error = 'Unable to trace the nuclide, please try again';
         }
     }
     finally {
         p.isLoading = false;
     }
 };

 // end of a band of tiers
 const tierMax = (index) => tiers.value.bands[index + 1]?.min ?? tiers.value.max;

 // percent along the log scale of tiers, clamped to it
 const tierPosition = (value) => {
     const t = tiers.value;
     const v = Math.min(Math.max(value, t.min), t.max);
     return 100 * Math.log10(v / t.min) / Math.log10(t.max / t.min);
 };

 // tiers of the result's metric, if it has them
 const tiers = computed(() => TIERS[result.value?.metric]);

 // a value's muted background by its tier, none for the first
 const valueClass = (value) => tiers.value?.bands.findLast((b) => value >= b.min)?.valueClass;

 watch(() => props.neutronics, () => {
     error.value = '';
     resetPathway();
     result.value = null;
 });
</script>

<style scoped>
 .sr-pathway-row {
     cursor: pointer;
 }
 .sr-tier-band {
     color: white;
     font-size: 0.8rem;
     height: 100%;
     line-height: 1.5rem;
     opacity: 0.8;
     overflow: hidden;
     position: absolute;
     text-align: center;
     text-overflow: ellipsis;
     white-space: nowrap;
 }
 .sr-tier-marker {
     background: black;
     height: 2.1rem;
     position: absolute;
     top: -0.3rem;
     transform: translateX(-50%);
     width: 3px;
 }
 .sr-tier-marker-label {
     bottom: calc(100% + 0.3rem);
     font-weight: bold;
     position: absolute;
     white-space: nowrap;
 }
 .sr-tier-scale {
     height: 1.5rem;
     margin-top: 1.6rem;
     position: relative;
 }
 .sr-tier-ticks {
     height: 2.3rem;
     position: relative;
 }
 .sr-tier-ticks span {
     position: absolute;
     transform: translateX(-50%);
     white-space: nowrap;
 }
 .sr-tier-value-1 {
     --bs-table-bg: rgba(218, 165, 32, 0.2);
 }
 .sr-tier-value-2 {
     --bs-table-bg: rgba(255, 140, 0, 0.2);
 }
 .sr-tier-value-3 {
     --bs-table-bg: rgba(214, 39, 40, 0.2);
 }
</style>
