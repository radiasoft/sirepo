<template>
    <!-- one root element: VNeutronics.vue shows the tab with v-show -->
    <div>
        <div class="row">
            <div class="col-lg-4">
                <VCortexCard
                    v-for="r in RUNS.filter((x) => impurityRuns.includes(x.impurity))"
                    v-bind:key="r.impurity"
                    v-bind:title="r.title"
                >
                    <div v-if="runs[r.impurity]">
                        <b>Completed:</b> {{ util.formatDate(runs[r.impurity].completed) }}
                        <div
                            v-if="runs[r.impurity].version !== runs[r.impurity].current_version"
                            class="text-warning"
                        >
                            This simulation was run with an older model.
                        </div>
                    </div>
                    <VRunSim
                        v-if="! isViewing() && isLoaded"
                        v-bind:sim="sims[r.impurity]"
                        v-bind:viewName="impurityReport(neutronics, r.impurity)"
                    />
                </VCortexCard>
            </div>
            <div class="col-lg-4">
                <VCortexCard title="Impurities">
                    <div class="text-muted small mb-2">
                        Components with a minimum of 0. The comparison runs the
                        simulation with them at their maximum and with none of
                        them;
                        <template v-if="balance">{{ balance }} takes up the difference.</template>
                        <template v-else>the material has no other component to take up the difference.</template>
                        <template v-if="! impurityRuns.includes('max')">
                            They're at their maximum in the material's own
                            simulation, so it is compared with no impurities.
                        </template>
                    </div>
                    <table class="table table-sm">
                        <thead>
                            <tr>
                                <th>Element or Nuclide</th>
                                <th class="text-end">Max %</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="c in impurities" v-bind:key="c.material_component_name">
                                <td>{{ c.material_component_name }}</td>
                                <td class="text-end">{{ c.max_pct }}</td>
                            </tr>
                        </tbody>
                    </table>
                </VCortexCard>
            </div>
            <div class="col-lg-4">
                <VCortexCard v-bind:title="layer ? `Impurity Comparison - ${layer}` : 'Impurity Comparison'">
                    <div v-if="isLoading">
                        <span class="bi bi-hourglass-split"></span>
                        Comparing...
                    </div>
                    <div v-else-if="error" class="text-danger">{{ error }}</div>
                    <div v-else-if="! plots.length" class="text-muted">
                        {{ isViewing()
                            ? 'The impurity simulations have not been run.'
                            : impurityRuns.includes('max')
                                ? 'Run both impurity simulations to compare them.'
                                : 'Run the material\'s simulation and the No Impurities simulation to compare them.' }}
                    </div>
                    <div v-for="(classes, k) in classesByWaste" v-bind:key="k" class="mb-3">
                        <div class="fw-bold">{{ classes.title }}</div>
                        <table class="table table-sm">
                            <thead>
                                <tr>
                                    <th>Time after shutdown</th>
                                    <th>Max impurities</th>
                                    <th>No impurities</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr
                                    v-for="c in classes.rows"
                                    v-bind:key="c.coolingSeconds"
                                    v-bind:class="{ 'table-warning': c.max.nrcClass !== c.min.nrcClass }"
                                >
                                    <td>{{ coolingLabel(c.coolingSeconds) }}</td>
                                    <td>{{ classLabel(c.max) }}</td>
                                    <td>{{ classLabel(c.min) }}</td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                    <div v-if="sameScaledClasses" class="mb-3">
                        The structure scaled waste disposal rating gives the same classes.
                    </div>
                    <div v-if="plots.length" class="text-muted small mb-3">
                        NRC 10 CFR 61.55 class; highlighted rows change class.
                        "Fetter &gt; 1" means the Fetter et al. (1990) rating is over 1.
                        Each plot shows the values with the impurities at their maximum
                        (solid) and with none (dashed), and below, their ratio (×1 is no
                        difference). The ratio is left out where both values are
                        negligible: waste ratings below 0.01, which can't change the class.
                    </div>
                </VCortexCard>
            </div>
        </div>
        <!-- as VNeutronics.vue's reports: 1 across on a small window, 2, or 3 on a wide one -->
        <div v-if="plots.length" class="row">
            <VCol
                v-for="p in plots"
                v-bind:key="p.name"
                v-bind:maxCols="3"
            >
                <VCard
                    v-bind:viewName="impurityReport(neutronics, 'max')"
                    v-bind:title="p.title"
                    v-bind:canFullScreen="true"
                    v-bind:downloadActions="p.downloadActions"
                >
                    <img v-if="p.image" v-bind:src="p.image" class="img-fluid" v-bind:alt="p.title"/>
                    <div v-else-if="p.error">{{ p.error }}</div>
                    <div v-else>
                        <span class="bi bi-hourglass-split"></span>
                        Loading plot...
                    </div>
                </VCard>
            </VCol>
        </div>
    </div>
</template>

<script setup>
 import VCard from '@/components/VCard.vue';
 import VCol from '@/components/layout/VCol.vue';
 import VCortexCard from '@/apps/cortex/VCortexCard.vue';
 import VRunSim from '@/components/VRunSim.vue';
 import { appState } from '@/services/appstate.js';
 import { coolingLabel } from '@/apps/cortex/tiers.js';
 import { computed, onUnmounted, reactive, ref, watch } from 'vue';
 import { db } from '@/apps/cortex/db.js';
 import { impurityReport } from '@/apps/cortex/reports.js';
 import { useRoute } from 'vue-router';
 import { util } from '@/services/util.js';

 const props = defineProps({
     materialId: String,
     // neutronics report, e.g. hcpbSlabAnimation
     neutronics: String,
     // the material's components: material_component_name, target_pct, min_pct,
     // max_pct and impurity_kind (impurity, balance or null)
     components: Array,
     // summary sims compared: max (the material's own run if impurityRuns
     // doesn't have max) and min, undefined if not run
     runs: Object,
     // impurity runs the material needs, see VNeutronics.vue
     impurityRuns: { type: Array, default: () => ['max', 'min'] },
     // the tab is shown; the runs are only compared then, on an agent
     isActive: Boolean,
 });
 const emit = defineEmits(['simCompleted']);

 const RUNS = [
     { impurity: 'max', title: 'Max Impurities Simulation' },
     { impurity: 'min', title: 'No Impurities Simulation' },
 ];
 const error = ref('');
 const isLoaded = appState.isLoadedRef;
 const isLoading = ref(false);
 const route = useRoute();
 // the comparison's classes by waste key: title and rows
 const classesByWaste = ref({});
 const layer = ref('');
 const plots = ref([]);
 // the structure scaled classes are the same, so only the others are shown
 const sameScaledClasses = ref(false);
 // VRunSim's state of each run
 const sims = reactive({ max: {}, min: {} });

 // the server's kinds, see sirepo.template.cortex impurity_kinds
 const balance = computed(() => props.components.find(
     (c) => c.impurity_kind === 'balance')?.material_component_name || '');

 const impurities = computed(() => props.components.filter(
     (c) => c.impurity_kind === 'impurity'));

 const classLabel = (c) => c.nrcClass + (c.fetterExceeds ? ' (Fetter > 1)' : '');

 const compare = async () => {
     revokeImages();
     classesByWaste.value = {};
     plots.value = [];
     sameScaledClasses.value = false;
     error.value = '';
     if (! (props.runs.max && props.runs.min)) {
         return;
     }
     isLoading.value = true;
     try {
         const r = await db.impurityComparison(props.materialId, isViewing(), props.neutronics);
         if (r.error) {
             error.value = r.error;
             return;
         }
         layer.value = r.layer;
         classesByWaste.value = r.classes;
         sameScaledClasses.value = r.sameScaledClasses;
         // as VNeutronics.vue's reports, for util.reportDownloadActions
         plots.value = r.plots.map((x) => {
             const p = reactive({ ...x, error: '', image: null });
             p.downloadActions = util.reportDownloadActions(p);
             return p;
         });
         loadImages(plots.value);
     }
     catch (e) {
         error.value = 'Unable to compare the simulations, please try again';
     }
     finally {
         isLoading.value = false;
     }
 };

 // a public (featured) material is viewed by its id, not the owner's sim
 const isViewing = () => route.name === 'view';

 // the saved comparison's images, one at a time, unless compared again
 const loadImages = async (list) => {
     for (const p of list) {
         if (plots.value !== list) {
             return;
         }
         try {
             const b = await db.impurityImage(props.materialId, isViewing(), props.neutronics, p.name);
             if (! b) {
                 throw new Error('no image');
             }
             if (plots.value !== list) {
                 return;
             }
             p.image = URL.createObjectURL(b);
         }
         catch (e) {
             p.error = 'Unable to load the plot';
         }
     }
 };

 const revokeImages = () => {
     for (const p of plots.value) {
         if (p.image) {
             URL.revokeObjectURL(p.image);
         }
     }
 };

 onUnmounted(revokeImages);

 // as VNeutronicsSim, a run is complete when it has a frame and reports
 for (const r of RUNS) {
     watch(() => sims[r.impurity].frameCount, () => {
         if (sims[r.impurity].frameCount && sims[r.impurity].reports) {
             emit('simCompleted');
         }
     });
 }

 // the runs last compared, so showing the tab again doesn't compare them again
 let compared = null;

 // compare when the tab is shown, if the runs changed since the last time or
 // it failed; VNeutronics reloads the summary when either run completes
 watch(
     () => [props.isActive, props.neutronics, props.runs.max?.completed, props.runs.min?.completed],
     () => {
         const k = [props.neutronics, props.runs.max?.completed, props.runs.min?.completed].join();
         if (props.isActive && ! isLoading.value && (k !== compared || error.value)) {
             compared = k;
             compare();
         }
     },
     { immediate: true },
 );
</script>
