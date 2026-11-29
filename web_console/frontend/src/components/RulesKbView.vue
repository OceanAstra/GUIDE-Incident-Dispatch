<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';

interface CorePolicy {
  id: string;
  name: string;
  semantics: string;
  repair: string;
  baseline: string;
  r26_v2: string;
  standard_basis: string;
}

interface MappingRule {
  rule_id: string;
  description: string;
  authoritative_source?: string;
  conditions?: Record<string, any>;
  primary_occupation: string;
  support_occupations?: string[];
  crew: string;
  engineer?: string;
  actions?: string[];
  hso_overrides?: string[];
  confidence_base?: number;
}

interface Counterexample {
  occ_id: string;
  occ_name?: string;
  fault_type: string;
  conditions?: Record<string, any>;
  rejection_reason: string;
  suggested_alternative?: string;
  _raw_scenario?: string;
}

const activeTab = ref<'policies' | 'mappings' | 'counterexamples'>('policies');
const loading = ref(true);
const errorMsg = ref('');

const policies = ref<CorePolicy[]>([]);
const mappingRules = ref<MappingRule[]>([]);
const counterexamples = ref<Counterexample[]>([]);

const selectedPolicyId = ref('P2');
const selectedMappingId = ref('');
const selectedCeIdx = ref(0);

const searchQuery = ref('');
const faultFilter = ref('ALL');
const sevFilter = ref('ALL');

async function loadRules() {
  loading.value = true;
  errorMsg.value = '';
  try {
    const resp = await fetch('/guide-api/kb/rules');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    policies.value = data.policies || [];
    mappingRules.value = data.mapping_rules || [];
    counterexamples.value = data.counterexamples || [];
    if (mappingRules.value.length > 0) {
      selectedMappingId.value = mappingRules.value[0].rule_id;
    }
  } catch (err: any) {
    errorMsg.value = `Backend unreachable (${err?.message || 'offline'}). Start server.py on port 8765 to browse the live Rules KB.`;
  } finally {
    loading.value = false;
  }
}

onMounted(loadRules);

const selectedPolicy = computed(
  () => policies.value.find((p) => p.id === selectedPolicyId.value) || policies.value[0] || null
);

const faultTypes = computed(() => {
  const s = new Set<string>();
  mappingRules.value.forEach((r) => {
    if (r.conditions?.fault_type) s.add(String(r.conditions.fault_type));
  });
  counterexamples.value.forEach((c) => {
    if (c.fault_type) s.add(String(c.fault_type));
  });
  return ['ALL', ...Array.from(s).sort()];
});

const filteredMappings = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return mappingRules.value.filter((r) => {
    const ft = String(r.conditions?.fault_type || '');
    const sev = r.conditions?.severity !== undefined ? String(r.conditions.severity) : '';
    if (faultFilter.value !== 'ALL' && ft !== faultFilter.value) return false;
    if (sevFilter.value !== 'ALL' && sev !== sevFilter.value) return false;
    if (!q) return true;
    return [
      r.rule_id,
      r.description,
      r.authoritative_source || '',
      r.primary_occupation,
      r.crew,
      ft,
      ...(r.support_occupations || []),
    ]
      .join(' ')
      .toLowerCase()
      .includes(q);
  });
});

const selectedMapping = computed(
  () => filteredMappings.value.find((r) => r.rule_id === selectedMappingId.value) || filteredMappings.value[0] || null
);

const filteredCounterexamples = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return counterexamples.value.filter((c) => {
    if (faultFilter.value !== 'ALL' && c.fault_type !== faultFilter.value) return false;
    if (!q) return true;
    return [
      c.occ_id,
      c.occ_name || '',
      c.fault_type,
      c.rejection_reason,
      c.suggested_alternative || '',
      c._raw_scenario || '',
    ]
      .join(' ')
      .toLowerCase()
      .includes(q);
  });
});

const selectedCe = computed(
  () => filteredCounterexamples.value[selectedCeIdx.value] || filteredCounterexamples.value[0] || null
);

const highConfCount = computed(
  () => mappingRules.value.filter((r) => Number(r.confidence_base || 0) >= 0.85).length
);

const repairCoverageSummary = [
  { id: 'P1', detect: true, repair: 'Conditional', r26: 'Preserved', tone: 'amber' },
  { id: 'P2', detect: true, repair: '100% Full', r26: 'Preserved', tone: 'sage' },
  { id: 'P3', detect: true, repair: 'Route Gate', r26: 'F1 Hardened', tone: 'sage' },
  { id: 'P4', detect: true, repair: 'Boundary', r26: 'Not-Eval Empty', tone: 'terracotta' },
  { id: 'P5', detect: true, repair: '100% Full', r26: 'F3 Exact Crew', tone: 'sage' },
  { id: 'P6', detect: true, repair: 'Review Flag', r26: 'Preserved', tone: 'neutral' },
  { id: 'P7', detect: true, repair: 'Route Gate', r26: 'F4/F5 3-State', tone: 'sage' },
];

function formatCond(cond?: Record<string, any>): string {
  if (!cond || Object.keys(cond).length === 0) return 'Unconditional';
  return Object.entries(cond)
    .map(([k, v]) => `${k}=${Array.isArray(v) ? v.join('/') : v}`)
    .join(' · ');
}
</script>

<template>
  <section class="subview-wrap">
    <!-- Top Context Banner -->
    <div class="sv-banner">
      <div class="sv-title-group">
        <span class="sv-eyebrow">STANDARD-CITED SAFETY KNOWLEDGE BASE · CLAUSE-AUDITED L1–L5</span>
        <h1 class="sv-h1">Safety Policies, Mapping Matrix &amp; Engineering Counterexamples</h1>
      </div>

      <div class="sv-tabs" role="tablist">
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'policies' }" @click="activeTab = 'policies'">
          P1–P7 Policies ({{ policies.length }})
        </button>
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'mappings' }" @click="activeTab = 'mappings'">
          Mapping Rules ({{ mappingRules.length }})
        </button>
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'counterexamples' }" @click="activeTab = 'counterexamples'">
          Counterexamples ({{ counterexamples.length }})
        </button>
      </div>
    </div>

    <!-- 4-Cell Industrial KPI Telemetry Strip -->
    <div class="sv-kpi-strip">
      <div class="sv-kpi accent-ink">
        <div class="sv-kpi-txt">
          <span>Core Policies</span>
          <small>3-Valued Runtime Verifier</small>
        </div>
        <strong class="sv-kpi-val">{{ policies.length }}</strong>
      </div>
      <div class="sv-kpi accent-sage">
        <div class="sv-kpi-txt">
          <span>Mapping Rules</span>
          <small>{{ highConfCount }} high-conf (≥0.85)</small>
        </div>
        <strong class="sv-kpi-val">{{ mappingRules.length }}</strong>
      </div>
      <div class="sv-kpi accent-terra">
        <div class="sv-kpi-txt">
          <span>Counterexamples</span>
          <small>Per-rule 3-state in R26 v2</small>
        </div>
        <strong class="sv-kpi-val">{{ counterexamples.length }}</strong>
      </div>
      <div class="sv-kpi accent-amber">
        <div class="sv-kpi-txt">
          <span>Cited Standards</span>
          <small>GB 32167 · API · ISO · SY/T</small>
        </div>
        <strong class="sv-kpi-val">100%</strong>
      </div>
    </div>

    <div v-if="errorMsg" class="sv-card rail-amber">
      <span class="sv-chip amber">BACKEND REQUIRED</span>
      <p style="margin: 8px 0 0; font-size: 13px; color: #57534A;">{{ errorMsg }}</p>
    </div>

    <div v-else-if="loading" class="sv-card sv-empty">Loading audited rules knowledge base...</div>

    <!-- =================================================================== -->
    <!-- TAB 1: P1–P7 POLICIES (2-Column HMI Cockpit: Matrix + Inspector)    -->
    <!-- =================================================================== -->
    <div v-else-if="activeTab === 'policies'" class="sv-cockpit">
      <section class="sv-card">
        <div class="sv-card-head">
          <div>
            <span class="sv-eyebrow">DETERMINISTIC POLICY SUITE (TABLE I)</span>
            <h2 class="sv-h2">P1–P7 Verification &amp; Enforcement Matrix</h2>
          </div>
          <span class="sv-chip sage">Click any rule to inspect</span>
        </div>

        <table class="sv-table">
          <thead>
            <tr>
              <th style="width: 60px;">Rule</th>
              <th style="width: 34%;">Predicate Semantics</th>
              <th style="width: 22%;">Deterministic Repair</th>
              <th style="width: 22%;">R26 v2 Hardening</th>
              <th>Standard Basis</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="p in policies"
              :key="p.id"
              :class="{ 'row-selected': selectedPolicy?.id === p.id }"
              @click="selectedPolicyId = p.id"
            >
              <td><span class="sv-chip terracotta mono">{{ p.id }}</span></td>
              <td>
                <strong>{{ p.name }}</strong>
                <div style="margin-top: 2px; font-size: 11.5px; color: #534F47;">{{ p.semantics }}</div>
              </td>
              <td>{{ p.repair }}</td>
              <td>
                <span class="sv-chip" :class="p.r26_v2 === 'Preserved' ? 'neutral' : 'sage'">
                  {{ p.r26_v2 }}
                </span>
              </td>
              <td style="font-size: 11px; color: #5C5850;">{{ p.standard_basis }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- Right Sticky Inspector -->
      <aside class="sv-inspector">
        <section v-if="selectedPolicy" class="sv-card rail-terra">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">SELECTED POLICY INSPECTOR</span>
              <h2 class="sv-h2">{{ selectedPolicy.id }} · {{ selectedPolicy.name }}</h2>
            </div>
            <span class="sv-chip terracotta mono">{{ selectedPolicy.id }}</span>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Formal Predicate Semantics</span>
            <p class="ins-p">{{ selectedPolicy.semantics }}</p>
          </div>

          <div class="ins-grid">
            <div class="sv-kv-box">
              <span class="sv-eyebrow">frozen vNext Behavior</span>
              <p class="ins-p">{{ selectedPolicy.baseline }}</p>
            </div>
            <div class="sv-kv-box">
              <span class="sv-eyebrow">R26 v2 Hardening</span>
              <p class="ins-p"><strong>{{ selectedPolicy.r26_v2 }}</strong></p>
            </div>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Deterministic Repair Path</span>
            <p class="ins-p">{{ selectedPolicy.repair }}</p>
          </div>

          <div class="ins-cite">
            <strong>Authoritative Basis:</strong> {{ selectedPolicy.standard_basis }}
          </div>
        </section>

        <!-- Repair-Path Coverage Visual Matrix -->
        <section class="sv-card rail-ink">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">ENFORCEMENT ARCHITECTURE</span>
              <h2 class="sv-h2">Detection vs. Deterministic Repair Coverage</h2>
            </div>
            <span class="sv-chip neutral mono">7 Stages</span>
          </div>

          <div class="cov-list">
            <button
              v-for="row in repairCoverageSummary"
              :key="row.id"
              type="button"
              class="cov-row"
              :class="{ active: selectedPolicy?.id === row.id }"
              @click="selectedPolicyId = row.id"
            >
              <code class="cov-id">{{ row.id }}</code>
              <span class="sv-chip sage">Detect ✓</span>
              <span class="sv-chip" :class="row.tone">{{ row.repair }}</span>
              <span class="cov-r26">{{ row.r26 }}</span>
            </button>
          </div>
          <p class="ins-foot">
            Stress evaluations (RQ4) confirm <strong>0%</strong> post-guard violations across all repaired rules (P2, P5, conditional P1); residual drift isolates cleanly to unguarded P4.
          </p>
        </section>
      </aside>
    </div>

    <!-- =================================================================== -->
    <!-- TAB 2: 44 MAPPING RULES (2-Column HMI Cockpit)                      -->
    <!-- =================================================================== -->
    <div v-else-if="activeTab === 'mappings'" class="sv-cockpit">
      <div style="display: flex; flex-direction: column; gap: 10px;">
        <div class="sv-card sv-toolbar">
          <input
            v-model="searchQuery"
            type="text"
            class="sv-input"
            placeholder="Search rule ID, GB 32167 / API citation, primary OCC, or mechanism..."
          />
          <select v-model="faultFilter" class="sv-select" aria-label="Filter by fault type">
            <option v-for="ft in faultTypes" :key="ft" :value="ft">
              {{ ft === 'ALL' ? 'All Fault Types' : ft }}
            </option>
          </select>
          <select v-model="sevFilter" class="sv-select" aria-label="Filter by severity">
            <option value="ALL">All Severities</option>
            <option value="5">Sev 5</option>
            <option value="4">Sev 4</option>
            <option value="3">Sev 3</option>
            <option value="2">Sev 2</option>
            <option value="1">Sev 1</option>
          </select>
          <span class="sv-chip neutral">{{ filteredMappings.length }} / {{ mappingRules.length }}</span>
        </div>

        <section class="sv-card">
          <table class="sv-table">
            <thead>
              <tr>
                <th>Rule ID</th>
                <th>Fault &amp; Sev</th>
                <th>Primary / Crew</th>
                <th>Conf.</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="r in filteredMappings"
                :key="r.rule_id"
                :class="{ 'row-selected': selectedMapping?.rule_id === r.rule_id }"
                @click="selectedMappingId = r.rule_id"
              >
                <td><code class="mono" style="font-weight: 700; font-size: 11px;">{{ r.rule_id }}</code></td>
                <td>
                  <span v-if="r.conditions?.fault_type" class="sv-chip neutral mono">{{ r.conditions.fault_type.replace('FAULT_', '') }}</span>
                  <span
                    v-if="r.conditions?.severity !== undefined"
                    class="sv-chip"
                    style="margin-left: 4px;"
                    :class="Number(r.conditions.severity) >= 5 ? 'crimson' : Number(r.conditions.severity) >= 4 ? 'amber' : 'neutral'"
                  >S{{ r.conditions.severity }}</span>
                </td>
                <td class="mono" style="font-size: 11px;">
                  <strong>{{ r.primary_occupation }}</strong> · {{ r.crew.replace('CREW_', '') }}
                </td>
                <td>
                  <span class="sv-chip mono" :class="Number(r.confidence_base || 0) >= 0.85 ? 'sage' : 'neutral'">
                    {{ Number(r.confidence_base || 0).toFixed(2) }}
                  </span>
                </td>
                <td style="font-size: 11.5px;">{{ r.description }}</td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <aside class="sv-inspector">
        <section v-if="selectedMapping" class="sv-card rail-sage">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">MAPPING RULE SPECIFICATION</span>
              <h2 class="sv-h2 mono">{{ selectedMapping.rule_id }}</h2>
            </div>
            <span class="sv-chip" :class="Number(selectedMapping.confidence_base || 0) >= 0.85 ? 'sage' : 'neutral'">
              conf {{ Number(selectedMapping.confidence_base || 0).toFixed(2) }}
            </span>
          </div>

          <p class="ins-p" style="font-weight: 600; color: #181816;">{{ selectedMapping.description }}</p>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Trigger Conditions</span>
            <code class="mono" style="font-size: 11.5px;">{{ formatCond(selectedMapping.conditions) }}</code>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Standard Dispatch Template</span>
            <div class="ins-kv-line"><span>Primary Lead</span><code class="mono">{{ selectedMapping.primary_occupation }}</code></div>
            <div class="ins-kv-line"><span>Crew Tier</span><code class="mono">{{ selectedMapping.crew }}</code></div>
            <div v-if="selectedMapping.engineer" class="ins-kv-line"><span>Engineer</span><code class="mono">{{ selectedMapping.engineer }}</code></div>
            <div v-if="selectedMapping.support_occupations?.length" class="ins-kv-line">
              <span>Support</span><code class="mono">{{ selectedMapping.support_occupations.join(', ') }}</code>
            </div>
          </div>

          <div v-if="selectedMapping.hso_overrides?.length" class="hso-box">
            <span class="sv-chip terracotta">HSO Hard Overrides</span>
            <ul>
              <li v-for="h in selectedMapping.hso_overrides" :key="h">{{ h }}</li>
            </ul>
          </div>

          <div v-if="selectedMapping.actions?.length" class="sv-kv-box">
            <span class="sv-eyebrow">Recommended Field Actions</span>
            <div style="display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px;">
              <span v-for="act in selectedMapping.actions" :key="act" class="sv-chip neutral">{{ act }}</span>
            </div>
          </div>

          <div v-if="selectedMapping.authoritative_source" class="ins-cite">
            <strong>Standard Citation:</strong> {{ selectedMapping.authoritative_source }}
          </div>
        </section>
      </aside>
    </div>

    <!-- =================================================================== -->
    <!-- TAB 3: 76 ENGINEERING COUNTEREXAMPLES (2-Column HMI Cockpit)        -->
    <!-- =================================================================== -->
    <div v-else class="sv-cockpit">
      <div style="display: flex; flex-direction: column; gap: 10px;">
        <div class="sv-card sv-toolbar">
          <input
            v-model="searchQuery"
            type="text"
            class="sv-input"
            placeholder="Search blocked role (OCC_016...), fault class, rejection rationale, or alternative..."
          />
          <select v-model="faultFilter" class="sv-select" aria-label="Filter by fault type">
            <option v-for="ft in faultTypes" :key="ft" :value="ft">
              {{ ft === 'ALL' ? 'All Fault Types' : ft }}
            </option>
          </select>
          <span class="sv-chip neutral">{{ filteredCounterexamples.length }} / {{ counterexamples.length }}</span>
        </div>

        <section class="sv-card">
          <table class="sv-table">
            <thead>
              <tr>
                <th style="width: 120px;">Blocked Role</th>
                <th style="width: 110px;">Fault</th>
                <th>Rejection Rationale</th>
                <th style="width: 125px;">Alternative</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(c, idx) in filteredCounterexamples"
                :key="`${c.occ_id}-${c.fault_type}-${idx}`"
                :class="{ 'row-selected': selectedCe === c }"
                @click="selectedCeIdx = idx"
              >
                <td><span class="sv-chip crimson mono">{{ c.occ_id }}</span></td>
                <td><span class="sv-chip neutral mono">{{ c.fault_type.replace('FAULT_', '') }}</span></td>
                <td style="font-size: 11.5px;">{{ c.rejection_reason }}</td>
                <td>
                  <span v-if="c.suggested_alternative" class="sv-chip sage mono">{{ c.suggested_alternative }}</span>
                  <span v-else class="sv-chip neutral">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <aside class="sv-inspector">
        <section v-if="selectedCe" class="sv-card rail-amber">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">P7 COUNTEREXAMPLE INSPECTOR</span>
              <h2 class="sv-h2">Block {{ selectedCe.occ_id }} on {{ selectedCe.fault_type }}</h2>
            </div>
            <span class="sv-chip crimson">Primary → FAIL</span>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Blocked Occupation</span>
            <p class="ins-p"><code>{{ selectedCe.occ_id }}</code> · {{ selectedCe.occ_name || 'Pipeline Role' }}</p>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Trigger Condition Predicate</span>
            <code class="mono" style="font-size: 11.5px;">{{ selectedCe._raw_scenario || formatCond(selectedCe.conditions) }}</code>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Safety Rejection Rationale</span>
            <p class="ins-p">{{ selectedCe.rejection_reason }}</p>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Recommended Certified Alternative</span>
            <p class="ins-p">
              <span class="sv-chip sage mono">{{ selectedCe.suggested_alternative || 'Domain Lead' }}</span>
            </p>
          </div>

          <p class="ins-foot">
            Under <strong>R26 v2 (F4/F5)</strong>, each of the 76 counterexamples evaluates independently as <code>MATCH / NO_MATCH / UNKNOWN</code> so one missing-pressure rule never masks confirmed primary-role violations.
          </p>
        </section>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.ins-p {
  margin: 0;
  font-size: 12px;
  line-height: 1.48;
  color: #2B2925;
}

.ins-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.ins-kv-line {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: #4D4942;
}

.ins-cite {
  padding-top: 8px;
  border-top: 1px solid #EFECE4;
  font-size: 11.5px;
  color: #5C5850;
}

.ins-foot {
  margin: 8px 0 0;
  padding-top: 8px;
  border-top: 1px solid #EFECE4;
  font-size: 11px;
  line-height: 1.42;
  color: #625F57;
}

.cov-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.cov-row {
  display: grid;
  grid-template-columns: 34px auto auto 1fr;
  align-items: center;
  gap: 7px;
  padding: 6px 8px;
  border: 1px solid #EAE6DD;
  border-radius: 5px;
  background: #FAF9F6;
  cursor: pointer;
  text-align: left;
}

.cov-row.active {
  background: #F4F8F6;
  border-color: #B7DBC9;
}

.cov-id {
  font-weight: 700;
  font-size: 11.5px;
  color: #181816;
}

.cov-r26 {
  font-size: 11px;
  color: #5E5B54;
  text-align: right;
}

.hso-box {
  background: #FDF5F2;
  border: 1px solid #EFCBBF;
  border-radius: 5px;
  padding: 8px 10px;
}

.hso-box ul {
  margin: 6px 0 0;
  padding-left: 16px;
  font-size: 11.5px;
  color: #7A351E;
}
</style>
