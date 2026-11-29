<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';

export interface BenchmarkCaseSummary {
  case_dir: string;
  case_uid: string;
  report_number: string;
  dataset: string;
  commodity: string;
  severity: number;
  fault_type: string;
  mechanism: string;
  patch_count: number;
  pre_hard_count: number;
  post_hard_count: number;
  route: string;
  narrative_preview: string;
}

interface ExperienceCase {
  case_id: string;
  data_source?: string;
  data_authenticity?: string;
  pattern_key?: string;
  fault?: Record<string, any>;
  dispatch?: Record<string, any>;
  actions_actual?: string[];
  outcome?: Record<string, any>;
  hso_rules_triggered?: string[];
}

const props = defineProps<{
  benchmarkCases: BenchmarkCaseSummary[];
  activeCaseDir: string;
}>();

const emit = defineEmits<{
  (e: 'open-case', caseDir: string): void;
}>();

const activeTab = ref<'phmsa' | 'experience'>('phmsa');
const loading = ref(true);
const errorMsg = ref('');

const experienceCases = ref<ExperienceCase[]>([]);
const phmsaStats = ref<Record<string, any>>({});

const searchQuery = ref('');
const familyFilter = ref('ALL');
const sevFilter = ref('ALL');
const onlyPatched = ref(false);

const previewCaseDir = ref(props.activeCaseDir);
const selectedExpId = ref('');

async function loadCaseLibrary() {
  loading.value = true;
  errorMsg.value = '';
  try {
    const resp = await fetch('/guide-api/kb/cases');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    experienceCases.value = data.experience_cases || [];
    phmsaStats.value = data.phmsa_statistics || {};
    if (experienceCases.value.length > 0) {
      selectedExpId.value = experienceCases.value[0].case_id;
    }
  } catch (err: any) {
    errorMsg.value = `Backend unreachable (${err?.message || 'offline'}). Start server.py on port 8765 to browse the Case Library.`;
  } finally {
    loading.value = false;
  }
}

onMounted(loadCaseLibrary);

const filteredBenchmark = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return props.benchmarkCases.filter((c) => {
    if (familyFilter.value !== 'ALL' && c.dataset !== familyFilter.value) return false;
    if (sevFilter.value !== 'ALL' && String(c.severity) !== sevFilter.value) return false;
    if (onlyPatched.value && c.patch_count === 0) return false;
    if (!q) return true;
    return [
      c.case_uid,
      c.report_number,
      c.dataset,
      c.commodity,
      c.fault_type,
      c.mechanism,
      c.narrative_preview,
    ]
      .join(' ')
      .toLowerCase()
      .includes(q);
  });
});

const previewCase = computed(
  () =>
    filteredBenchmark.value.find((c) => c.case_dir === previewCaseDir.value) ||
    filteredBenchmark.value[0] ||
    null
);

const filteredExperience = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return experienceCases.value.filter((c) => {
    if (!q) return true;
    return [
      c.case_id,
      c.data_source || '',
      c.pattern_key || '',
      c.fault?.type || '',
      c.fault?.description || '',
      c.dispatch?.primary || '',
      c.outcome?.lessons || '',
    ]
      .join(' ')
      .toLowerCase()
      .includes(q);
  });
});

const selectedExp = computed(
  () =>
    filteredExperience.value.find((e) => e.case_id === selectedExpId.value) ||
    filteredExperience.value[0] ||
    null
);

function prettyFamily(ds: string): string {
  if (ds === 'gas_transmission') return 'Gas Transmission';
  if (ds === 'gas_distribution') return 'Gas Distribution';
  if (ds === 'hazardous_liquid') return 'Hazardous Liquid';
  return ds;
}

const patchedTotal = computed(() => props.benchmarkCases.filter((c) => c.patch_count > 0).length);
const preHardTotal = computed(() => props.benchmarkCases.filter((c) => c.pre_hard_count > 0).length);
</script>

<template>
  <section class="subview-wrap">
    <div class="sv-banner">
      <div class="sv-title-group">
        <span class="sv-eyebrow">PHMSA STRATIFIED BENCHMARK &amp; EXPERIENCE REPOSITORY</span>
        <h1 class="sv-h1">Case Library ({{ benchmarkCases.length }} PHMSA Benchmark · {{ experienceCases.length }} Curated Experience Cases)</h1>
      </div>

      <div class="sv-tabs" role="tablist">
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'phmsa' }" @click="activeTab = 'phmsa'">
          PHMSA RQ1 Benchmark ({{ benchmarkCases.length }})
        </button>
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'experience' }" @click="activeTab = 'experience'">
          Experience Repository ({{ experienceCases.length }})
        </button>
      </div>
    </div>

    <!-- 4-Cell KPI Telemetry Strip -->
    <div class="sv-kpi-strip">
      <div class="sv-kpi accent-ink">
        <div class="sv-kpi-txt">
          <span>Public PHMSA Pool</span>
          <small>3 pipeline families</small>
        </div>
        <strong class="sv-kpi-val">{{ (phmsaStats.total_incidents || 9616).toLocaleString() }}</strong>
      </div>
      <div class="sv-kpi accent-sage">
        <div class="sv-kpi-txt">
          <span>Stratified Cohort</span>
          <small>20 per family (RQ1)</small>
        </div>
        <strong class="sv-kpi-val">{{ benchmarkCases.length }}</strong>
      </div>
      <div class="sv-kpi accent-terra">
        <div class="sv-kpi-txt">
          <span>Guarded Repairs</span>
          <small>{{ preHardTotal }}→0 hard viol. · {{ patchedTotal }} patched</small>
        </div>
        <strong class="sv-kpi-val">{{ patchedTotal }}/{{ benchmarkCases.length }}</strong>
      </div>
      <div class="sv-kpi accent-amber">
        <div class="sv-kpi-txt">
          <span>Experience Cases</span>
          <small>Drills &amp; historical patterns</small>
        </div>
        <strong class="sv-kpi-val">{{ experienceCases.length }}</strong>
      </div>
    </div>

    <!-- PHMSA Corpus Family Distribution Bar -->
    <div class="sv-card dist-bar-card">
      <div class="dist-head">
        <span class="sv-eyebrow">PHMSA CORPUS DISTRIBUTION (9,616 RECORDS → 60 STRATIFIED BENCHMARK)</span>
        <div class="dist-legend">
          <span><i class="dot-hl"></i>Hazardous Liquid · 5,988 (62.3%)</span>
          <span><i class="dot-gt"></i>Gas Transmission · 2,039 (21.2%)</span>
          <span><i class="dot-gd"></i>Gas Distribution · 1,589 (16.5%)</span>
        </div>
      </div>
      <div class="dist-track">
        <div class="dt-seg hl" style="width: 62.3%;"></div>
        <div class="dt-seg gt" style="width: 21.2%;"></div>
        <div class="dt-seg gd" style="width: 16.5%;"></div>
      </div>
    </div>

    <div v-if="errorMsg" class="sv-card rail-amber">
      <span class="sv-chip amber">BACKEND REQUIRED</span>
      <p style="margin: 8px 0 0; font-size: 13px; color: #57534A;">{{ errorMsg }}</p>
    </div>

    <!-- =================================================================== -->
    <!-- TAB 1: 60 PHMSA BENCHMARK (2-Col Cockpit: Table + Live Preview)     -->
    <!-- =================================================================== -->
    <div v-else-if="activeTab === 'phmsa'" class="sv-cockpit">
      <div style="display: flex; flex-direction: column; gap: 10px;">
        <div class="sv-card sv-toolbar">
          <input
            v-model="searchQuery"
            type="text"
            class="sv-input"
            placeholder="Search report number, commodity, fault class, or narrative..."
          />
          <select v-model="familyFilter" class="sv-select" aria-label="Filter by pipeline family">
            <option value="ALL">All 3 Families</option>
            <option value="gas_transmission">Gas Transmission</option>
            <option value="gas_distribution">Gas Distribution</option>
            <option value="hazardous_liquid">Hazardous Liquid</option>
          </select>
          <select v-model="sevFilter" class="sv-select" aria-label="Filter by severity">
            <option value="ALL">All Severities</option>
            <option value="5">Sev 5</option>
            <option value="4">Sev 4</option>
            <option value="3">Sev 3</option>
            <option value="2">Sev 2</option>
            <option value="1">Sev 1</option>
          </select>
          <label class="chk-toggle">
            <input v-model="onlyPatched" type="checkbox" />
            <span>Patched only</span>
          </label>
          <span class="sv-chip neutral">{{ filteredBenchmark.length }} shown</span>
        </div>

        <section class="sv-card">
          <table class="sv-table">
            <thead>
              <tr>
                <th>Incident UID</th>
                <th>Family</th>
                <th>Fault / Sev</th>
                <th>Guard Delta</th>
                <th>Route</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="c in filteredBenchmark"
                :key="c.case_dir"
                :class="{ 'row-selected': previewCase?.case_dir === c.case_dir }"
                @click="previewCaseDir = c.case_dir"
              >
                <td>
                  <code class="mono" style="font-size: 11px; font-weight: 700;">#{{ c.report_number }}</code>
                  <div style="font-size: 11px; color: #6B675E;">{{ c.commodity }}</div>
                </td>
                <td><span class="sv-chip neutral">{{ prettyFamily(c.dataset) }}</span></td>
                <td>
                  <span class="sv-chip neutral mono">{{ c.fault_type.replace('FAULT_', '') }}</span>
                  <span
                    class="sv-chip"
                    style="margin-left: 4px;"
                    :class="c.severity >= 5 ? 'crimson' : c.severity >= 4 ? 'amber' : 'neutral'"
                  >S{{ c.severity }}</span>
                </td>
                <td>
                  <span v-if="c.pre_hard_count > 0" class="sv-chip terracotta">
                    {{ c.pre_hard_count }}→{{ c.post_hard_count }} · {{ c.patch_count }}p
                  </span>
                  <span v-else class="sv-chip sage">0 FAIL · {{ c.patch_count }}p</span>
                </td>
                <td><span class="sv-chip amber mono">{{ c.route }}</span></td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <!-- Sticky Incident Preview Inspector -->
      <aside class="sv-inspector">
        <section v-if="previewCase" class="sv-card rail-ink">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">INCIDENT INTELLIGENCE PREVIEW</span>
              <h2 class="sv-h2 mono">{{ previewCase.case_uid }}</h2>
            </div>
            <span
              class="sv-chip"
              :class="previewCase.severity >= 5 ? 'crimson' : previewCase.severity >= 4 ? 'amber' : 'neutral'"
            >
              Level {{ previewCase.severity }} / 5
            </span>
          </div>

          <div class="prev-grid">
            <div class="sv-kv-box">
              <span class="sv-eyebrow">Pipeline Family</span>
              <strong>{{ prettyFamily(previewCase.dataset) }}</strong>
            </div>
            <div class="sv-kv-box">
              <span class="sv-eyebrow">Commodity</span>
              <strong>{{ previewCase.commodity }}</strong>
            </div>
            <div class="sv-kv-box">
              <span class="sv-eyebrow">Fault Class</span>
              <code class="mono" style="font-weight: 700;">{{ previewCase.fault_type }}</code>
            </div>
            <div class="sv-kv-box">
              <span class="sv-eyebrow">Guard Outcome</span>
              <strong>{{ previewCase.pre_hard_count }}→{{ previewCase.post_hard_count }} Hard · {{ previewCase.patch_count }} Patches</strong>
            </div>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">PHMSA Field Report Excerpt</span>
            <p class="prev-narr">{{ previewCase.narrative_preview || 'No narrative excerpt available.' }}</p>
          </div>

          <button type="button" class="launch-btn" @click="emit('open-case', previewCase.case_dir)">
            <span>{{ previewCase.case_dir === activeCaseDir ? 'Return to Active Case in Console' : 'Open in Live Dispatch Console' }}</span>
            <span>→</span>
          </button>
        </section>
      </aside>
    </div>

    <!-- =================================================================== -->
    <!-- TAB 2: 20 CURATED EXPERIENCE REPOSITORY CASES (2-Col Cockpit)       -->
    <!-- =================================================================== -->
    <div v-else class="sv-cockpit">
      <div style="display: flex; flex-direction: column; gap: 10px;">
        <div class="sv-card sv-toolbar">
          <input
            v-model="searchQuery"
            type="text"
            class="sv-input"
            placeholder="Search experience case ID, pattern key, primary role, or engineering lessons..."
          />
          <span class="sv-chip neutral">{{ filteredExperience.length }} / {{ experienceCases.length }} cases</span>
        </div>

        <div v-if="loading" class="sv-card sv-empty">Loading experience repository...</div>

        <section v-else class="sv-card">
          <table class="sv-table">
            <thead>
              <tr>
                <th>Case ID</th>
                <th>Fault &amp; Sev</th>
                <th>Primary / Crew</th>
                <th>Pattern &amp; Summary</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="ec in filteredExperience"
                :key="ec.case_id"
                :class="{ 'row-selected': selectedExp?.case_id === ec.case_id }"
                @click="selectedExpId = ec.case_id"
              >
                <td><span class="sv-chip terracotta mono">{{ ec.case_id }}</span></td>
                <td>
                  <span v-if="ec.fault?.type" class="sv-chip neutral mono">{{ ec.fault.type.replace('FAULT_', '') }}</span>
                  <span
                    v-if="ec.fault?.severity"
                    class="sv-chip"
                    style="margin-left: 4px;"
                    :class="Number(ec.fault.severity) >= 5 ? 'crimson' : Number(ec.fault.severity) >= 4 ? 'amber' : 'neutral'"
                  >S{{ ec.fault.severity }}</span>
                </td>
                <td class="mono" style="font-size: 11px;">
                  <strong>{{ ec.dispatch?.primary }}</strong> · {{ (ec.dispatch?.crew || '').replace('CREW_', '') }}
                </td>
                <td style="font-size: 11.5px;">{{ ec.fault?.description?.slice(0, 90) }}…</td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <aside class="sv-inspector">
        <section v-if="selectedExp" class="sv-card rail-terra">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">EXPERIENCE CASE INSPECTOR</span>
              <h2 class="sv-h2 mono">{{ selectedExp.case_id }}</h2>
            </div>
            <span v-if="selectedExp.dispatch?.crew" class="sv-chip sage mono">{{ selectedExp.dispatch.crew }}</span>
          </div>

          <div v-if="selectedExp.pattern_key" class="sv-kv-box">
            <span class="sv-eyebrow">Pattern Signature</span>
            <code class="mono" style="font-size: 11px;">{{ selectedExp.pattern_key }}</code>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Scenario Description</span>
            <p class="prev-narr">{{ selectedExp.fault?.description }}</p>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Reference Dispatch Roster</span>
            <div style="font-size: 12px; display: flex; flex-direction: column; gap: 3px;">
              <div><strong>Primary:</strong> <code class="mono">{{ selectedExp.dispatch?.primary }}</code></div>
              <div v-if="selectedExp.dispatch?.engineer"><strong>Engineer:</strong> <code class="mono">{{ selectedExp.dispatch.engineer }}</code></div>
              <div v-if="selectedExp.dispatch?.support?.length">
                <strong>Support:</strong> <code class="mono">{{ selectedExp.dispatch.support.join(', ') }}</code>
              </div>
            </div>
          </div>

          <div v-if="selectedExp.actions_actual?.length" class="sv-kv-box">
            <span class="sv-eyebrow">Field Response Actions</span>
            <div style="display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px;">
              <span v-for="act in selectedExp.actions_actual.slice(0, 6)" :key="act" class="sv-chip neutral">{{ act }}</span>
            </div>
          </div>

          <div v-if="selectedExp.outcome?.lessons" class="sv-kv-box">
            <span class="sv-eyebrow">Engineering Lessons</span>
            <p class="prev-narr">{{ selectedExp.outcome.lessons }}</p>
          </div>
        </section>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.dist-bar-card {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 10px 13px;
}

.dist-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.dist-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  font-size: 11px;
  color: #4D4942;
}

.dist-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.dist-legend i {
  width: 9px;
  height: 9px;
  border-radius: 2px;
  display: inline-block;
}

.dot-hl { background: #232426; }
.dot-gt { background: #B94E2A; }
.dot-gd { background: #186A4A; }

.dist-track {
  height: 8px;
  border-radius: 4px;
  overflow: hidden;
  display: flex;
  gap: 2px;
  background: #ECEAE3;
}

.dt-seg.hl { background: #232426; }
.dt-seg.gt { background: #B94E2A; }
.dt-seg.gd { background: #186A4A; }

.chk-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #3B3934;
  cursor: pointer;
}

.prev-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 7px;
  margin-bottom: 8px;
}

.prev-grid strong {
  font-size: 12.5px;
  color: #181816;
}

.prev-narr {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: #2E2C28;
}

.launch-btn {
  margin-top: 10px;
  width: 100%;
  height: 38px;
  padding: 0 13px;
  border: none;
  border-radius: 6px;
  background: #232426;
  color: #FFFFFF;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.launch-btn:hover { background: #33363A; }
</style>
