<template>
    <div class="col-md-12 col-xxl-8">
        <VCard
            v-if="isReady"
            v-bind:viewName="isViewing() ? 'simulationStatus' : 'simulationSettings'"
            v-bind:title="report().title"
        >
            <div v-if="hasPlots" class="float-end text-end">
                <button
                    class="btn btn-sm btn-outline-secondary"
                    v-on:click="downloadOutputZip"
                    v-bind:disabled="isDownloading"
                    title="Download output files"
                >
                    <span v-if="isDownloading" class="spinner-border spinner-border-sm"></span>
                    <span v-else class="bi bi-download"></span>
                </button>
                <div v-if="downloadError" class="text-danger small mt-1">{{ downloadError }}</div>
            </div>
            <div class="row">
                <div class="col-lg-4">
                    <div v-if="simSummary">
                        <div>
                            <b>Completed:</b> {{ util.formatDate(simSummary.completed) }}
                            <b>Version:</b> {{ simSummary.version }}
                        </div>
                        <div v-if="isSimOutOfDate()" class="mb-3">
                            This simulation was run with an older model.
                        </div>
                        <div v-else>
                            This simulation was run with the most recent model.
                        </div>
                    </div>
                    <div v-else-if="isLoadingPlots">
                        <span class="bi bi-hourglass-split"></span>
                        Loading plots...
                    </div>
                    <div v-if="! isViewing()" class="mt-3">
                        <VNeutronicsSim
                            v-bind:materialId="materialId"
                            v-bind:neutronics="neutronics"
                            v-on:simCompleted="loadAndRebuild()"
                            v-on:simStarted="onSimStarted()"
                        />
                    </div>
                </div>
                <div class="col-lg-8">
                    <div
                        v-if="simSummary && simSummary.results && simSummary.results.length"
                        class="fw-bold mb-2"
                    >
                        Damage, gas production &amp; activation per layer
                    </div>
                    <table
                        v-if="simSummary && simSummary.results && simSummary.results.length"
                        class="table table-sm"
                    >
                        <thead>
                            <tr>
                                <th>Layer</th>
                                <th
                                    v-for="col in summaryCols"
                                    v-bind:key="col.name"
                                    class="text-end"
                                >
                                    {{ col.heading }}
                                    <div class="sr-subheading">{{ col.subheading }}</div>
                                </th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr
                                v-for="row in simSummary.results"
                                v-bind:key="row.layer"
                            >
                                <td>{{ row.layer }}<span
                                    v-if="layerMaterial(row)"
                                    class="sr-subheading"
                                >&nbsp;{{ layerMaterial(row) }}</span></td>
                                <td
                                    v-for="col in summaryCols"
                                    v-bind:key="col.name"
                                    class="text-end"
                                >{{ formatValue(row, col) }}<span
                                    v-if="col.std && row[`${col.name}_std`] !== undefined && row[`${col.name}_std`] !== null"
                                    class="sr-subheading"
                                >&nbsp;&plusmn;&nbsp;{{ formatStd(row, col) }}</span></td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>
        </VCard>
    </div>
    <VTabs
        v-if="visibleTabs().length > 1"
        class="mb-3"
        v-bind:items="visibleTabs().map((t) => ({ value: t, label: t }))"
        v-bind:modelValue="activeTab()"
        v-on:update:modelValue="selectTab"
    />
    <!-- v-show, not v-if, so every report stays mounted for full screen prev/next -->
    <component
        v-bind:is="isTabTitle(section) ? 'div' : VCortexCard"
        v-bind="isTabTitle(section) ? {} : { title: sections[section].title }"
        v-for="section in Object.keys(reportsBySection)"
        v-bind:key="section"
        v-show="sections[section].tab === activeTab()"
    >
        <VLayerFindings
            v-bind:coolingSeconds="hasPathway() ? simSummary.pathway.coolingSeconds : []"
            v-bind:isPlasmaFacing="isPlasmaFacing"
            v-bind:reports="reportsBySection[section]"
            v-bind:section="section"
            v-on:analyze="analyzePathway"
        />
        <div class="row">
            <VCol
                v-for="report in reportsBySection[section]"
                v-bind:key="report.trackBy"
                v-bind:maxCols="3"
            >
                <VCard
                    v-bind:viewName="report.viewName"
                    v-bind:title="report.title"
                    v-bind:canFullScreen="true"
                    v-bind:canNavigate="true"
                    v-bind:downloadActions="report.downloadActions"
                    v-bind:fullscreen="fullscreenKey === report.trackBy"
                    v-bind:hasNext="hasSibling(report, 1)"
                    v-bind:hasPrev="hasSibling(report, -1)"
                    v-on:next="showSibling(report, 1)"
                    v-on:prev="showSibling(report, -1)"
                    v-on:update:fullscreen="onFullscreen(report, $event)"
                >
                    <div v-if="report.error">{{ report.error }}</div>
                    <div v-if="report.image" v-bind:class="{ 'sr-slab-image': report.isStatic }">
                        <VReportImage
                            v-bind:image="report.image"
                            v-bind:alt="report.stat"
                        />
                    </div>
                    <div v-if="report.description" class="text-muted small mt-2">
                        {{ report.description }}
                    </div>
                </VCard>
            </VCol>
        </div>
    </component>
    <VImpurities
        v-if="hasImpurities()"
        v-show="activeTab() === IMPURITY_TAB"
        v-bind:materialId="materialId"
        v-bind:neutronics="neutronics"
        v-bind:components="components"
        v-bind:runs="comparedRuns"
        v-bind:impurityRuns="impurityRuns"
        v-bind:isActive="activeTab() === IMPURITY_TAB"
        v-on:simCompleted="loadAndRebuild()"
    />
    <VPathwayAnalysis
        v-if="hasPathway()"
        v-show="activeTab() === PATHWAY_TAB"
        v-bind:materialId="materialId"
        v-bind:neutronics="neutronics"
        v-bind:options="simSummary.pathway"
        v-bind:request="pathwayRequest"
        v-bind:isActive="activeTab() === PATHWAY_TAB"
    />
</template>

<script setup>
 import VCard from '@/components/VCard.vue';
 import VCol from '@/components/layout/VCol.vue';
 import VCortexCard from '@/apps/cortex/VCortexCard.vue';
 import VLayerFindings from '@/apps/cortex/VLayerFindings.vue';
 import VNeutronicsSim from '@/apps/cortex/VNeutronicsSim.vue';
 import VPathwayAnalysis from '@/apps/cortex/VPathwayAnalysis.vue';
 import VReportImage from '@/apps/cortex/VReportImage.vue';
 import VTabs from '@/components/VTabs.vue';
 import VImpurities from '@/apps/cortex/VImpurities.vue';
 import { REPORTS, impurityReport } from '@/apps/cortex/reports.js';
 import slabUrl from '@/assets/cortex/slab.png';
 import { db } from '@/apps/cortex/db.js';
 import { onMounted, onUnmounted, reactive, ref, watch } from 'vue';
 import { useRoute } from 'vue-router';
 import { useRouteQuery } from '@/components/useRouteQuery.js';
 import { util } from '@/services/util.js';
 import { SUMMARY_COLUMNS, useSummary } from '@/apps/cortex/useSummary.js';

 const props = defineProps({
     materialId: String,
     materialName: String,
     isPlasmaFacing: Boolean,
     // the material's components: material_component_name, target_pct, min_pct,
     // max_pct and impurity_kind (impurity, balance or null)
     components: Array,
     // impurity runs the material needs: max and min, or only min when its
     // own run has the impurities at their max, see
     // sirepo.template.cortex impurity_runs
     impurityRuns: { type: Array, default: () => ['max', 'min'] },
     neutronics: String,
 });
 const reportsBySection = reactive({});
 // after the report tabs, when the run has the inputs (summary pathway)
 const PATHWAY_TAB = 'Isotopic Pathway Analysis';
 const IMPURITY_TAB = 'Impurities';
 const GEOMETRY_DESCRIPTION = 'Layered slab model: armor, first wall, breeder layers and vacuum vessel. The plots show results through the slab thickness (radial position).';
 // POSIT: the keys are the sections of sirepo.template.cortex _REPORT_GROUP
 const sections = {
     steady_state: { tab: 'Steady State', title: 'Steady State' },
     flux: { tab: 'Particle Fluxes', title: 'Particle Fluxes' },
     activity: { tab: 'Activity', title: 'Activity' },
     decay_heat: { tab: 'Decay Heat', title: 'Decay Heat' },
     waste_dose: {
         tab: 'Waste & Dose Rate',
         title: 'Waste Disposal Rating & Shutdown Dose Rate',
     },
 };
 const summaryCols = SUMMARY_COLUMNS;
 const { formatValue, formatStd } = useSummary(3);
 let rebuildCounter = 0;
 let summary;
 const fullscreenKey = ref(null);
 const downloadError = ref('');
 const hasPlots = ref(false);
 const isDownloading = ref(false);
 const isLoadingPlots = ref(false);
 const isReady = ref(false);
 // an analysis asked for by a findings' link, see VPathwayAnalysis
 const pathwayRequest = ref(null);
 const route = useRoute();
 // in the url by its key, e.g. waste-dose-rate, which activeTab() checks is visible
 const selectedTabKey = useRouteQuery('tab', '');
 const simSummary = ref(null);
 // summary sims compared by the Impurities tab: max and min
 const comparedRuns = ref({});

 const downloadOutputZip = async () => {
     downloadError.value = '';
     isDownloading.value = true;
     try {
         const b = await db.loadOutputZip(props.materialId, isViewing(), props.neutronics);
         if (! b) {
             downloadError.value = 'The output files are not available';
             return;
         }
         const u = URL.createObjectURL(b);
         const a = document.createElement('a');
         a.href = u;
         a.download = util.downloadFilename(`${props.materialName} ${report().label}`, 'zip');
         a.click();
         URL.revokeObjectURL(u);
     }
     catch (e) {
         downloadError.value = 'Unable to download the output files, please try again';
     }
     finally {
         isDownloading.value = false;
     }
 };

 const layerMaterial = (row) => {
     if (row.layer === 'First Wall' && props.isPlasmaFacing) {
         return 'Eurofer';
     }
     if (row.layer === 'Armor' && ! props.isPlasmaFacing) {
         return 'Tungsten';
     }
     if (row.layer === 'Vacuum Vessel') {
         return 'SS316L(N)-IG';
     }
     return '';
 };

 const activeTab = () => {
     const v = visibleTabs();
     return v.find((t) => tabKey(t) === selectedTabKey.value) || v[0];
 };

 // run the analysis a findings' link asks for, on its tab
 const analyzePathway = (request) => {
     // a new object, so the same request runs again
     pathwayRequest.value = { ...request };
     selectTab(PATHWAY_TAB);
 };

 // after the material's run, as the other tabs, which the comparison may use
 // as its max run, so it must be rerun first if it is out of date; a viewer of
 // a public material can't run the impurity runs, so only once they have run
 const hasImpurities = () => Boolean(
     simSummary.value
         && ! isSimOutOfDate()
         && props.components
         && props.components.some((c) => c.impurity_kind === 'impurity')
         && (! isViewing() || (comparedRuns.value.max && comparedRuns.value.min))
 );

 const hasPathway = () => Boolean(simSummary.value && simSummary.value.pathway);

 const hasSibling = (report, offset) => {
     return Boolean(siblingReport(report, offset));
 };

 // a section alone on its tab doesn't need a panel title, the tab names it
 const isTabTitle = (section) => {
     return visibleTabs().length > 1 && Object.keys(reportsBySection).filter(
         s => sections[s].tab === sections[section].tab
     ).length === 1;
 };

 const isSimOutOfDate = () => {
     if (! (summary && summary.sim[props.neutronics])) {
         return true;
     }
     return summary.sim[props.neutronics].version !== summary.sim[props.neutronics].current_version;
 };

 const isViewing = () => route.name === "view";

 const onFullscreen = (report, isFullscreen) => {
     if (isFullscreen) {
         fullscreenKey.value = report.trackBy;
     }
     else if (fullscreenKey.value === report.trackBy) {
         fullscreenKey.value = null;
     }
 };

 const onSimStarted = () => {
     hasPlots.value = false;
     fullscreenKey.value = null;
     simSummary.value = null;
     for (const v in reportsBySection) {
         delete reportsBySection[v];
     }
 };

 const rebuildReports = async () => {
     for (const v in sections) {
         reportsBySection[v] = [];
     }
     let i = 0;
     for (const r of summary.plots) {
         if (r.meta.model !== props.neutronics) {
             continue;
         }
         if (r.title) {
             // only show the report title on panel
             r.panelTitle = r.title;
             r.title = "";
         }
         const p = {
             title: r.panelTitle,
             modelName: r.meta.model,
             viewName: r.meta.model,
             trackBy: r.meta.model + r.meta.stat,
             stat: r.meta.stat,
             description: r.meta.description,
             // needed by util.downloadCSV(); .image is added later by loadImages()
             x_label: r.x_label,
             y_label: r.y_label,
             x_points: r.x_points,
             plots: r.plots,
         };
         p.downloadActions = util.reportDownloadActions(p);
         reportsBySection[r.meta.section].push(p);
     }
     if (reportsBySection.steady_state && reportsBySection.steady_state.length) {
         reportsBySection.steady_state.unshift({
             title: 'Geometry',
             viewName: props.neutronics,
             trackBy: 'geometry',
             stat: 'Slab',
             description: GEOMETRY_DESCRIPTION,
             image: slabUrl,
             isStatic: true,
         });
     }
     for (const v in sections) {
         if (! reportsBySection[v].length) {
             delete reportsBySection[v];
         }
     }
     hasPlots.value = Boolean(Object.keys(reportsBySection).length);
     simSummary.value = summary.sim[props.neutronics];
     setComparedRuns();
     isReady.value = true;
     // does not await for images images to load
     rebuildCounter += 1;
     loadImages(rebuildCounter);
 };

 // the material's own run is the max one if it isn't needed
 const setComparedRuns = () => {
     const r = (i) => props.impurityRuns.includes(i)
         ? impurityReport(props.neutronics, i)
         : props.neutronics;
     comparedRuns.value = {
         max: summary?.sim[r('max')],
         min: summary?.sim[r('min')],
     };
 };

 const showSibling = (report, offset) => {
     const r = siblingReport(report, offset);
     if (r) {
         // the report must be on the displayed tab to be visible
         for (const s in reportsBySection) {
             if (reportsBySection[s].includes(r)) {
                 selectTab(sections[s].tab);
             }
         }
         fullscreenKey.value = r.trackBy;
     }
 };

 const report = () => REPORTS.find((r) => r.name === props.neutronics);

 const selectTab = (tab) => {
     // the first tab is the default, so it isn't in the url
     selectedTabKey.value = tab === visibleTabs()[0] ? '' : tabKey(tab);
 };

 const siblingReport = (report, offset) => {
     // reports in the order displayed, across all sections
     const l = Object.values(reportsBySection).flat();
     return l[l.indexOf(report) + offset];
 };

 const tabKey = (tab) => tab.toLowerCase().replace(/[^a-z0-9]+/g, '-');

 const visibleTabs = () => {
     const rv = [...new Set(Object.keys(reportsBySection).map(s => sections[s].tab))];
     if (hasPathway()) {
         rv.push(PATHWAY_TAB);
     }
     if (hasImpurities()) {
         rv.push(IMPURITY_TAB);
     }
     return rv;
 };

 const loadAndRebuild = async () => {
     // the completion of the report's run and its impurity runs
     const completed = (s) => [
         props.neutronics,
         impurityReport(props.neutronics, 'max'),
         impurityReport(props.neutronics, 'min'),
     ].map((r) => s?.sim[r]?.completed);
     isLoadingPlots.value = true;
     try {
         const s = await db.loadSummary(props.materialId, isViewing());
         const o = summary && completed(summary);
         const n = s && completed(s);
         if (o && n && o.join() === n.join()) {
             // same summary, no rebuild required
             return;
         }
         summary = s;
         if (o && n && o[0] === n[0]) {
             // only an impurity run changed
             setComparedRuns();
             return;
         }
         await rebuildReports();
     }
     finally {
         isLoadingPlots.value = false;
     }
 };

 const loadImages = async (counter) => {
     for (const s in sections) {
         if (reportsBySection[s]){
             for (const r of reportsBySection[s]) {
                 if (r.isStatic) {
                     continue;
                 }
                 r.error = '';
                 // stop loading if unloaded or rebuilt
                 if (hasPlots.value && counter === rebuildCounter) {
                     const b = await db.statImage(props.materialId, isViewing(), r.modelName, r.stat);
                     if (b) {
                         r.image = URL.createObjectURL(b);
                     }
                     else {
                         r.error ="Unable to load report";
                     }
                 }
             }
         }
     }
 };

 onMounted(async () => {
     await loadAndRebuild();
 });

 onUnmounted(() => {
     hasPlots.value = false;
 });

 watch(() => props.neutronics, async () => {
     hasPlots.value = false;
     isReady.value = false;
     simSummary.value = null;
     if (summary) {
         await rebuildReports();
     }
 });

</script>

<style scoped>
 /* match the plot report panels' image height (aspect ratio 1886 x 1410) */
 .sr-slab-image :deep(img) {
     width: 100%;
     height: auto;
     aspect-ratio: 1886 / 1410;
     object-fit: contain;
 }
</style>
