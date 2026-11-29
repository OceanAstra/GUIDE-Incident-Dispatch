<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute } from 'vue-router';
import RulesKbView from '../components/RulesKbView.vue';
import RoleRegistryView from '../components/RoleRegistryView.vue';
import CaseLibraryView, { type BenchmarkCaseSummary } from '../components/CaseLibraryView.vue';
import AuditLogView, { type SessionAuditEntry } from '../components/AuditLogView.vue';

type ModuleId = 'dispatch' | 'rules' | 'roles' | 'cases' | 'audit';
type PageId = 'dispatch' | 'safety';
type EngineId = 'frozen' | 'r26_v2';
type RuleFilter = 'all' | 'pass' | 'not_eval' | 'fail';

interface RuleVerdict {
  id: string;
  name: string;
  pre: string;
  post: string;
  badge: string;
  note: string;
}

interface PatchRecord {
  index: number;
  source: string;
  rule_id: string;
  field: string;
  old_value: unknown;
  new_value: unknown;
  reason: string;
  citation?: string;
}

interface ProvenanceRow {
  field: string;
  value: string;
  state: string;
}

// Default fallback titles (overridden dynamically by all 50 KB occupations from backend)
const FALLBACK_OCC_TITLES: Record<string, string> = {
  OCC_029: 'On-Scene Incident Commander',
  OCC_030: 'HSE Engineer',
  OCC_033: 'Leak Emergency Engineer',
  OCC_014: 'Stress Analysis Engineer',
  OCC_006: 'Leak Monitoring Worker',
  OCC_001: 'Pipeline Patrol Worker',
};

function occTitle(code: string): string {
  const fromApi = apiData.value?.occupations?.[code]?.title_en;
  return fromApi || FALLBACK_OCC_TITLES[code] || code || 'Unassigned';
}

function verifiedBasisFor(ruleId: string, citation?: string): string {
  if (citation && !citation.includes('OSHA') && !citation.includes('§13')) {
    return citation;
  }
  if (ruleId === 'P2.severity5.occupation' || ruleId === 'P2.escalation') {
    return 'GB 32167-2015 · Sev-5 Policy';
  }
  if (ruleId === 'HSO.override.static') {
    return 'HSO Policy · GB 32167-2015';
  }
  if (ruleId === 'final.primary_not_in_support') {
    return 'Structural Invariant';
  }
  return 'KB Safety Rule';
}

function summarizePatchAction(p: PatchRecord): string {
  if (p.rule_id === 'P2.severity5.occupation') {
    const oldArr = Array.isArray(p.old_value) ? p.old_value.map(String) : [];
    const newArr = Array.isArray(p.new_value) ? p.new_value.map(String) : [];
    const added = newArr.filter((x) => !oldArr.includes(x));
    return `Support: + ${added.length ? added.join(', ') : 'OCC_030'}`;
  }
  if (p.field === 'primary') {
    return `Primary: ${String(p.old_value || '—')} → ${String(p.new_value || '—')}`;
  }
  if (p.field === 'support') {
    const oldArr = Array.isArray(p.old_value) ? p.old_value.map(String) : [];
    const newArr = Array.isArray(p.new_value) ? p.new_value.map(String) : [];
    const added = newArr.filter((x) => !oldArr.includes(x));
    const removed = oldArr.filter((x) => !newArr.includes(x));
    if (removed.length && !added.length) {
      return `Support: − ${removed.join(', ')} (disjoint)`;
    }
    if (added.length) {
      return `Support: + ${added.join(', ')}`;
    }
  }
  if (p.field === 'crew' || p.field === 'escalation') {
    return `${p.field}: ${String(p.old_value || '—')} → ${String(p.new_value || '—')}`;
  }
  return p.reason || `${p.field}: updated`;
}

const route = useRoute();
const activeModule = ref<ModuleId>('dispatch');
const activePage = ref<PageId>(
  route.query.stage === 'verify' || route.query.stage === 'safety' ? 'safety' : 'dispatch'
);

const benchmarkCases = ref<BenchmarkCaseSummary[]>([]);
const activeCaseDir = ref<string>('PHMSA_gas_transmission_20220127');
const activeEngine = ref<EngineId>('frozen');
const telemetryInjected = ref(false);
const backendLive = ref(false);
const latencyMs = ref(0.95);
const apiData = ref<Record<string, any> | null>(null);

// Safety Gate filter
const ruleFilter = ref<RuleFilter>('all');
const selectedRuleId = ref<string>('P2');

// Human Signoff state (strictly UNCHECKED by default)
const ackIncident = ref(false);
const ackRoster = ref(false);
const ackTelemetry = ref(false);
const auditNote = ref('');
const signed = ref(false);
const reviewRecorded = ref(false);
const signedAt = ref('');
const escalated = ref(false);
const loadingCase = ref(false);
let fetchSeq = 0;

// Live operator audit ledger
const sessionEvents = ref<SessionAuditEntry[]>([]);

function recordAudit(action: SessionAuditEntry['action'], note: string) {
  const ts = new Date().toISOString().replace('T', ' ').slice(11, 19);
  sessionEvents.value.unshift({
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    timestamp: ts,
    action,
    caseUid: caseUid.value,
    engine: activeEngine.value === 'r26_v2' ? 'R26 v2' : 'frozen vNext',
    route: escalated.value ? 'ESCALATED_BY_OPERATOR' : routeDecision.value,
    note,
  });
}

function resetSignoffState() {
  ackIncident.value = false;
  ackRoster.value = false;
  ackTelemetry.value = false;
  auditNote.value = '';
  signed.value = false;
  reviewRecorded.value = false;
  signedAt.value = '';
  escalated.value = false;
}

async function fetchCaseList() {
  try {
    const resp = await fetch('/guide-api/cases');
    if (resp.ok) {
      const data = await resp.json();
      benchmarkCases.value = data.cases || [];
    }
  } catch {
    // Offline fallback keeps default single case
  }
}

async function fetchLiveCase(logEvent = false) {
  const reqId = ++fetchSeq;
  loadingCase.value = true;
  try {
    const url = `/guide-api/case/${encodeURIComponent(activeCaseDir.value)}?inject_telemetry=${telemetryInjected.value}&engine=${activeEngine.value}`;
    const resp = await fetch(url);
    if (reqId !== fetchSeq) return;
    if (resp.ok) {
      const payload = await resp.json();
      if (reqId !== fetchSeq) return;
      apiData.value = payload;
      if (typeof payload.latency_ms === 'number') {
        latencyMs.value = payload.latency_ms;
      }
      backendLive.value = true;
      if (logEvent) {
        recordAudit('CASE_LOADED', `Evaluated via ${activeEngine.value === 'r26_v2' ? 'R26 v2' : 'frozen vNext'} (${latencyMs.value.toFixed(2)} ms).`);
      }
    } else {
      apiData.value = null;
      backendLive.value = false;
      resetSignoffState();
    }
  } catch {
    if (reqId !== fetchSeq) return;
    apiData.value = null;
    backendLive.value = false;
    resetSignoffState();
  } finally {
    if (reqId === fetchSeq) {
      loadingCase.value = false;
    }
  }
}

function selectCase(caseDir: string) {
  activeCaseDir.value = caseDir;
  activeModule.value = 'dispatch';
  activePage.value = 'dispatch';
  apiData.value = null;
  resetSignoffState();
  fetchLiveCase(true);
}

function setEngine(eng: EngineId) {
  if (activeEngine.value === eng) return;
  activeEngine.value = eng;
  apiData.value = null;
  resetSignoffState();
  fetchLiveCase(false).then(() => {
    recordAudit('ENGINE_SWITCHED', `Switched deterministic engine to ${eng === 'r26_v2' ? 'R26 v2' : 'frozen vNext'}.`);
  });
}

function setTelemetry(flag: boolean) {
  if (telemetryInjected.value === flag) return;
  telemetryInjected.value = flag;
  apiData.value = null;
  resetSignoffState();
  fetchLiveCase(false).then(() => {
    recordAudit(
      'TELEMETRY_TOGGLED',
      flag
        ? 'Counterfactual simulation probe active: pressure_ratio=0.90 & has_ffs_trigger=True (synthetic only, signoff locked).'
        : 'Reset to original PHMSA incident provenance (missing telemetry).'
    );
  });
}

onMounted(async () => {
  await fetchCaseList();
  await fetchLiveCase(true);
});

const sourceInput = computed<Record<string, any>>(() => apiData.value?.source_input || {});
const phmsaOrig = computed<Record<string, any>>(() => sourceInput.value?.phmsa_original || {});
const caseUid = computed(() => String(apiData.value?.case_uid || 'PHMSA::gas_transmission::20220127'));
const displayLatency = computed(() => `${latencyMs.value.toFixed(2)} ms`);
const severityTier = computed(() => Number(sourceInput.value?.severity || 5));
const faultType = computed(() => String(sourceInput.value?.type || 'FAULT_LEAK'));
const mechanism = computed(() => String(sourceInput.value?.mechanism || 'Corrosion Failure'));
const commodity = computed(() => String(sourceInput.value?.commodity || 'NATURAL GAS'));
const pipelineFamily = computed(() => String(phmsaOrig.value?.dataset || 'gas_transmission'));
const narrativePreview = computed(() => {
  const raw = String(sourceInput.value?.description || 'PHMSA gas transmission leak report');
  return raw.length > 96 ? `${raw.slice(0, 96)}…` : raw;
});

const rawCandidate = computed(() => apiData.value?.raw_candidate || {
  primary: 'OCC_033',
  support: ['OCC_029', 'OCC_006'],
  crew: 'CREW_EMERGENCY',
  confidence: 0.9,
});

const guardedCandidate = computed(() => apiData.value?.guarded_candidate || {
  primary: 'OCC_029',
  support: ['OCC_006', 'OCC_030', 'OCC_033', 'OCC_014'],
  crew: 'CREW_EMERGENCY',
  confidence: 0.9,
});

const patches = computed<PatchRecord[]>(() => {
  if (apiData.value && Array.isArray(apiData.value.patches)) {
    return apiData.value.patches;
  }
  return [
    { index: 1, source: 'P2_deterministic_guard', rule_id: 'P2.severity5.occupation', field: 'support', old_value: ['OCC_029', 'OCC_006'], new_value: ['OCC_029', 'OCC_006', 'OCC_030'], reason: 'severity=5 requires OCC_030' },
    { index: 2, source: 'HSO', rule_id: 'HSO.override.static', field: 'primary', old_value: 'OCC_033', new_value: 'OCC_029', reason: 'HSO hard constraint applied' },
    { index: 3, source: 'HSO', rule_id: 'HSO.override.static', field: 'support', old_value: ['OCC_029', 'OCC_006', 'OCC_030'], new_value: ['OCC_029', 'OCC_006', 'OCC_030', 'OCC_033', 'OCC_014'], reason: 'HSO hard constraint applied' },
    { index: 4, source: 'final_structural_check', rule_id: 'final.primary_not_in_support', field: 'support', old_value: ['OCC_029', 'OCC_006', 'OCC_030', 'OCC_033', 'OCC_014'], new_value: ['OCC_006', 'OCC_030', 'OCC_033', 'OCC_014'], reason: 'primary OCC_029 removed from support' },
  ];
});

const patchTableRows = computed(() =>
  patches.value.map((p, idx) => ({
    idx: p.index || idx + 1,
    ruleId: p.rule_id,
    action: summarizePatchAction(p),
    basis: verifiedBasisFor(p.rule_id, p.citation),
  }))
);

const provenanceRows = computed<ProvenanceRow[]>(() => {
  const arr = apiData.value?.provenance_rows;
  if (Array.isArray(arr) && arr.length > 0) return arr;
  return [
    { field: 'commodity', value: 'NATURAL GAS', state: 'SOURCE_OBSERVED' },
    { field: 'pipeline_family', value: 'gas_transmission', state: 'SOURCE_OBSERVED' },
    { field: 'severity_tier', value: '5 / 5', state: 'PROJECT_DERIVED' },
    { field: 'pressure_ratio', value: telemetryInjected.value ? '0.90 (synthetic test)' : 'not provided', state: telemetryInjected.value ? 'SYNTHETIC_PROBE' : 'MISSING_UNKNOWN' },
    { field: 'has_ffs_trigger', value: telemetryInjected.value ? 'true (synthetic test)' : 'not provided', state: telemetryInjected.value ? 'SYNTHETIC_PROBE' : 'MISSING_UNKNOWN' },
    { field: 'pipe_age / cp_status', value: 'not provided', state: 'MISSING_UNKNOWN' },
  ];
});

const ledgerRows = computed(() => {
  const keep = ['commodity', 'pipeline_family', 'severity_tier', 'pressure_ratio', 'has_ffs_trigger', 'pipe_age / cp_status'];
  return keep
    .map((k) => provenanceRows.value.find((r) => r.field === k))
    .filter((r): r is ProvenanceRow => Boolean(r))
    .map((r) => ({
      field: r.field,
      value: r.value.replace(' (telemetry supplied)', ' (synthetic)'),
      state: r.state,
      shortState:
        r.state === 'SOURCE_OBSERVED'
          ? 'OBSERVED'
          : r.state === 'PROJECT_DERIVED'
            ? 'DERIVED'
            : r.state === 'SYNTHETIC_PROBE'
              ? 'SYNTHETIC'
              : 'MISSING_UNKNOWN',
      tone:
        r.state === 'MISSING_UNKNOWN'
          ? 'amber'
          : r.state === 'SOURCE_OBSERVED'
            ? 'sage'
            : r.state === 'SYNTHETIC_PROBE'
              ? 'terracotta'
              : 'neutral',
    }));
});

const keyProvChips = computed(() => {
  const findRow = (k: string) => provenanceRows.value.find((r) => r.field === k);
  const pr = findRow('pressure_ratio');
  const ffs = findRow('has_ffs_trigger');
  const sev = findRow('severity_tier');
  return [
    { id: 'H1', label: 'pressure_ratio', value: pr?.value ?? 'not provided', state: pr?.state ?? 'MISSING_UNKNOWN', missing: (pr?.state ?? 'MISSING_UNKNOWN') === 'MISSING_UNKNOWN' },
    { id: 'H2', label: 'has_ffs_trigger', value: ffs?.value ?? 'not provided', state: ffs?.state ?? 'MISSING_UNKNOWN', missing: (ffs?.state ?? 'MISSING_UNKNOWN') === 'MISSING_UNKNOWN' },
    { id: 'H3', label: 'severity_tier', value: sev?.value ?? `${severityTier.value} / 5`, state: sev?.state ?? 'PROJECT_DERIVED', missing: false },
    { id: 'H4', label: 'GuardPatches', value: `${patches.value.length} applied`, state: 'LOGGED', missing: false },
  ];
});

const ruleVerdicts = computed<RuleVerdict[]>(() => {
  const arr = apiData.value?.rule_verdicts;
  if (Array.isArray(arr) && arr.length > 0) return arr;
  return [
    { id: 'P1', name: 'Process-Safety Staffing', pre: 'NOT_EVALUABLE', post: telemetryInjected.value ? 'PASS' : 'NOT_EVALUABLE', badge: telemetryInjected.value ? 'PASS' : 'NOT_EVALUABLE', note: telemetryInjected.value ? 'PR=0.90 → OCC_001, FFS → OCC_014' : 'pressure_ratio / FFS missing' },
    { id: 'P2', name: 'Emergency Escalation', pre: 'FAIL', post: 'PASS', badge: 'REPAIRED', note: 'Pre: omitted OCC_030 → Repaired' },
    { id: 'P3', name: 'Non-Empty Primary Lead', pre: 'PASS', post: 'PASS', badge: 'PASS', note: 'Lead assigned (OCC_029)' },
    { id: 'P4', name: 'Fault–Capability Match', pre: 'PASS', post: 'PASS', badge: 'PASS', note: 'Primary covers FAULT_LEAK' },
    { id: 'P5', name: 'Emergency Crew Priority', pre: 'PASS', post: 'PASS', badge: 'PASS', note: 'CREW_EMERGENCY verified' },
    { id: 'P6', name: 'Novel-Case Confidence', pre: 'PASS', post: 'PASS', badge: 'PASS', note: 'conf = 0.90 (<= 0.90)' },
    { id: 'P7', name: '76-Rule Counterexamples', pre: 'NOT_EVALUABLE', post: telemetryInjected.value ? 'PASS' : 'NOT_EVALUABLE', badge: telemetryInjected.value ? 'PASS' : 'NOT_EVALUABLE', note: telemetryInjected.value ? 'All 76 rules evaluated' : 'Pressure-gated rules held' },
  ];
});

const passCount = computed(() => ruleVerdicts.value.filter((r) => r.post === 'PASS').length);
const notEvalCount = computed(() => ruleVerdicts.value.filter((r) => r.post === 'NOT_EVALUABLE').length);
const failCount = computed(() => ruleVerdicts.value.filter((r) => r.post === 'FAIL').length);
const repairedCount = computed(() => ruleVerdicts.value.filter((r) => r.badge === 'REPAIRED').length);

const prePassCount = computed(() => ruleVerdicts.value.filter((r) => r.pre === 'PASS').length);
const preFailCount = computed(() => ruleVerdicts.value.filter((r) => r.pre === 'FAIL').length);
const preNotEvalCount = computed(() => ruleVerdicts.value.filter((r) => r.pre === 'NOT_EVALUABLE').length);

const filteredRules = computed(() => {
  if (ruleFilter.value === 'all') return ruleVerdicts.value;
  if (ruleFilter.value === 'pass') return ruleVerdicts.value.filter((r) => r.post === 'PASS');
  if (ruleFilter.value === 'not_eval') return ruleVerdicts.value.filter((r) => r.post === 'NOT_EVALUABLE');
  return ruleVerdicts.value.filter((r) => r.post === 'FAIL');
});

const routeDecision = computed(() => String(apiData.value?.route_result?.route || (notEvalCount.value > 0 ? 'REVIEW' : 'ACCEPT')));
const routeReason = computed(() => {
  const raw = apiData.value?.route_result?.reason;
  if (raw && String(raw).trim()) return String(raw).replace(/[\[\]']/g, '');
  return notEvalCount.value > 0
    ? 'review flags: P1:NOT_EVALUABLE, P7:NOT_EVALUABLE'
    : 'all deterministic checks passed, no review required';
});

const truthfulPlanStatus = computed(() => {
  if (failCount.value > 0) return `${failCount.value} Hard Violation`;
  if (notEvalCount.value > 0) return `0 FAIL · ${notEvalCount.value} Held`;
  return `${passCount.value}/${ruleVerdicts.value.length} Rules PASS`;
});

const supportCodes = computed<string[]>(() => {
  const s = guardedCandidate.value.support;
  return Array.isArray(s) ? s.map(String) : [];
});

const rosterSupportRows = computed(() => {
  const codes = supportCodes.value;
  const rows: Array<{ role: string; name: string; code: string; badge: string; tone: string }> = [];
  if (codes.includes('OCC_030')) {
    rows.push({ role: 'Mandatory HSE', name: occTitle('OCC_030'), code: 'OCC_030', badge: '+P2_guard', tone: 'terracotta' });
  }
  const techCodes = codes.filter((c) => c !== 'OCC_030');
  if (techCodes.length > 0) {
    rows.push({
      role: 'Support Team',
      name: techCodes.map((c) => occTitle(c)).slice(0, 2).join(' · ') + (techCodes.length > 2 ? ` +${techCodes.length - 2}` : ''),
      code: techCodes.join(' · '),
      badge: 'KB + Guard',
      tone: 'neutral',
    });
  }
  rows.push({
    role: 'Crew Tier',
    name: String(guardedCandidate.value.crew || 'CREW_EMERGENCY').replace('CREW_', '') + ' Crew',
    code: String(guardedCandidate.value.crew || 'CREW_EMERGENCY'),
    badge: 'P5 PASS',
    tone: 'sage',
  });
  return rows;
});

const requiredCapabilities = computed(() => {
  const caps = new Set<string>();
  if (severityTier.value >= 5) {
    caps.add('Incident Command');
    caps.add('HSE Safety Control');
  } else if (severityTier.value >= 4) {
    caps.add('Emergency Escalation');
  }
  if (faultType.value === 'FAULT_LEAK') {
    caps.add('Leak Containment');
    caps.add('Gas / Fluid Monitoring');
  } else if (faultType.value === 'FAULT_RUPTURE') {
    caps.add('Rupture Isolation');
    caps.add('Hot-Tapping & Repair');
  } else if (faultType.value === 'FAULT_EQUIP') {
    caps.add('Station Equipment Repair');
    caps.add('SCADA Diagnostics');
  } else {
    caps.add(faultType.value.replace('FAULT_', '') + ' Response');
  }
  caps.add('Integrity & Verification');
  return Array.from(caps).slice(0, 5);
});

const auditNotes = computed(() => {
  const notes: Array<{ tag: string; tone: string; text: string }> = [];
  if (patches.value.length > 0) {
    notes.push({
      tag: `PATCH #1`,
      tone: 'terracotta',
      text: `${patches.value[0].rule_id}: ${summarizePatchAction(patches.value[0])} (${verifiedBasisFor(patches.value[0].rule_id, patches.value[0].citation)}).`,
    });
    if (patches.value.length > 1) {
      notes.push({
        tag: `PATCH #2–#${patches.value.length}`,
        tone: 'neutral',
        text: `${patches.value.length - 1} additional deterministic guard edit(s) logged with zero unattributed changes.`,
      });
    }
  } else {
    notes.push({
      tag: 'NOMINAL',
      tone: 'sage',
      text: 'Zero deterministic mutations required; valid LLM candidate preserved untouched.',
    });
  }
  notes.push({
    tag: `ROUTE: ${routeDecision.value}`,
    tone: notEvalCount.value > 0 ? 'amber' : failCount.value > 0 ? 'crimson' : 'sage',
    text: routeReason.value,
  });
  return notes;
});

const confirmedCount = computed(() => [ackIncident.value, ackRoster.value, ackTelemetry.value].filter(Boolean).length);
const allChecked = computed(() => confirmedCount.value === 3);
const isSyntheticMode = computed(() => Boolean(telemetryInjected.value || apiData.value?.telemetry_is_synthetic));
const isAcceptRoute = computed(() => routeDecision.value === 'ACCEPT' && notEvalCount.value === 0 && failCount.value === 0);
const isReviewRoute = computed(() => routeDecision.value === 'REVIEW' && failCount.value === 0);
const canAuthorize = computed(
  () =>
    backendLive.value &&
    !loadingCase.value &&
    !isSyntheticMode.value &&
    allChecked.value &&
    failCount.value === 0 &&
    (isAcceptRoute.value || isReviewRoute.value) &&
    !signed.value &&
    !reviewRecorded.value &&
    !escalated.value
);

function authorizeDispatch() {
  if (!canAuthorize.value) return;
  signedAt.value = new Date().toISOString().replace('T', ' ').slice(0, 19);
  if (isAcceptRoute.value) {
    signed.value = true;
    recordAudit(
      'SIGNED_OFF',
      auditNote.value.trim() || `Operator authorized dispatch ${guardedCandidate.value.primary} (${guardedCandidate.value.crew}) under ROUTE: ACCEPT.`
    );
  } else {
    reviewRecorded.value = true;
    recordAudit(
      'REVIEW_RECORDED',
      auditNote.value.trim() || `Operator review recorded for ${guardedCandidate.value.primary} (${notEvalCount.value} held predicate(s)); pending field SCADA clearance.`
    );
  }
}

function escalateIncident() {
  escalated.value = true;
  signed.value = false;
  reviewRecorded.value = false;
  recordAudit(
    'ESCALATED',
    auditNote.value.trim() || 'Operator manually escalated incident to Senior Control-Room Command.'
  );
}
</script>

<template>
  <div class="ind-shell">
    <!-- =============================================================== -->
    <!-- ROW 1: CRISP INDUSTRIAL PLATFORM BAR (All 5 Views Live!)        -->
    <!-- =============================================================== -->
    <header class="ind-topbar">
      <div class="tb-left">
        <button type="button" class="tb-brand" @click="activeModule = 'dispatch'">
          <span class="tb-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1">
              <path d="M12 3L4 7v6c0 4.5 3.4 7.7 8 9 4.6-1.3 8-4.5 8-9V7l-8-4z" />
              <path d="M9 12l2 2 4-4" />
            </svg>
          </span>
          <strong>GUIDE</strong>
        </button>

        <span class="tb-sep"></span>

        <nav class="tb-nav" aria-label="Platform modules">
          <button type="button" class="tb-nav-item" :class="{ active: activeModule === 'dispatch' }" @click="activeModule = 'dispatch'">
            Dispatch Console
          </button>
          <button type="button" class="tb-nav-item" :class="{ active: activeModule === 'rules' }" @click="activeModule = 'rules'">
            Rules KB
          </button>
          <button type="button" class="tb-nav-item" :class="{ active: activeModule === 'roles' }" @click="activeModule = 'roles'">
            Role Registry
          </button>
          <button type="button" class="tb-nav-item" :class="{ active: activeModule === 'cases' }" @click="activeModule = 'cases'">
            Case Library
          </button>
          <button type="button" class="tb-nav-item" :class="{ active: activeModule === 'audit' }" @click="activeModule = 'audit'">
            Audit Log
            <span v-if="sessionEvents.length" class="nav-count">{{ sessionEvents.length }}</span>
          </button>
        </nav>
      </div>

      <div class="tb-right">
        <span class="tb-live"><i :class="{ on: backendLive }"></i>{{ backendLive ? 'ONLINE' : 'OFFLINE' }}</span>
        <span class="tb-mono">
          {{ activeEngine === 'r26_v2' ? 'R26 v2' : 'frozen vNext' }} · 1 LLM Call · {{ displayLatency }} Guard
        </span>
      </div>
    </header>

    <!-- Offline Demo Banner (explicit separation from live backend execution) -->
    <div v-if="!backendLive" class="offline-demo-bar" role="status">
      <strong>OFFLINE DEMO PREVIEW:</strong> FastAPI backend is not connected; displaying reference case data. Start <code>python3 web_console/backend/server.py</code> to run live deterministic verification and unlock operator signoff.
    </div>

    <!-- =============================================================== -->
    <!-- MODULE 1: DISPATCH CONSOLE (Page 01 & Page 02 Exact Figure 2)   -->
    <!-- =============================================================== -->
    <template v-if="activeModule === 'dispatch'">
      <!-- ROW 2: CENTER-SYMMETRIC WORKFLOW BAR + 60-CASE & ENGINE CONTROLS -->
      <div class="ind-stepbar">
        <div class="sb-left">
          <select
            v-if="benchmarkCases.length > 0"
            class="sb-case-select"
            :value="activeCaseDir"
            aria-label="Select PHMSA benchmark incident"
            @change="selectCase(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="c in benchmarkCases" :key="c.case_dir" :value="c.case_dir">
              #{{ c.report_number }} · Sev-{{ c.severity }} {{ c.fault_type.replace('FAULT_', '') }} ({{ c.patch_count }}p)
            </option>
          </select>
          <span v-else class="sb-case-pill">Case #20220127</span>

          <div class="eng-switch" role="group" aria-label="Deterministic engine version">
            <button type="button" :class="{ active: activeEngine === 'frozen' }" @click="setEngine('frozen')">
              vNext
            </button>
            <button type="button" :class="{ active: activeEngine === 'r26_v2' }" @click="setEngine('r26_v2')">
              R26 v2
            </button>
          </div>
        </div>

        <div class="sb-center" role="tablist" aria-label="Dispatch workflow stages">
          <button
            type="button"
            class="step-btn"
            :class="{ active: activePage === 'dispatch', done: activePage === 'safety' }"
            @click="activePage = 'dispatch'"
          >
            <span class="step-num">{{ activePage === 'safety' ? '✓' : '01' }}</span>
            <span class="step-copy">
              <strong>Dispatch &amp; Guard</strong>
              <small>Intake · Hybrid Pipeline · Roster</small>
            </span>
          </button>

          <span class="step-rail"></span>

          <button
            type="button"
            class="step-btn"
            :class="{ active: activePage === 'safety' }"
            @click="activePage = 'safety'"
          >
            <span class="step-num">02</span>
            <span class="step-copy">
              <strong>Safety Gate &amp; Signoff</strong>
              <small>P1–P7 · Router · Human Approval</small>
            </span>
          </button>

          <span class="step-gate-chip" :class="{ signed, esc: escalated }">
            <svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6">
              <rect x="3" y="7" width="10" height="7" rx="1.5" />
              <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" />
            </svg>
            <span>{{ signed ? 'Approved' : escalated ? 'Escalated' : 'Approval Gate' }}</span>
          </span>
        </div>

        <div class="sb-right">
          <div class="cf-switch" role="group" aria-label="Counterfactual telemetry mode">
            <button type="button" :class="{ active: !telemetryInjected }" @click="setTelemetry(false)">
              Original Case
            </button>
            <button type="button" :class="{ active: telemetryInjected }" @click="setTelemetry(true)">
              + Supply Telemetry
            </button>
          </div>
        </div>
      </div>

      <!-- PAGE 01: DISPATCH & GUARD -->
      <main v-show="activePage === 'dispatch'" class="ind-page">
        <section class="ind-banner">
          <div class="bn-left">
            <span class="bn-tag">PHMSA RECORD</span>
            <code class="bn-uid">{{ caseUid }}</code>
            <span class="bn-dot">·</span>
            <strong>{{ faultType.replace('FAULT_', '') }} ({{ mechanism }})</strong>
            <span class="bn-sub">{{ narrativePreview }}</span>
          </div>
          <div class="bn-right">
            <span class="chip neutral">{{ commodity }}</span>
            <span class="chip" :class="severityTier >= 5 ? 'crimson' : severityTier >= 4 ? 'amber' : 'neutral'">
              Level {{ severityTier }} / 5
            </span>
            <span class="chip" :class="notEvalCount > 0 ? 'amber' : failCount > 0 ? 'crimson' : 'sage'">
              ROUTE: {{ routeDecision }}
            </span>
          </div>
        </section>

        <div class="p1-grid">
          <!-- LEFT COLUMN: Incident Intake & 3-State Provenance -->
          <section class="card p1-left p1-mod-intake">
            <div class="card-head">
              <div>
                <span class="eyebrow">INCIDENT INTAKE</span>
                <h2>Case &amp; Field Provenance</h2>
              </div>
              <span class="chip" :class="notEvalCount > 0 ? 'amber' : 'sage'">
                {{ notEvalCount > 0 ? `${notEvalCount} Gated` : 'Observed' }}
              </span>
            </div>

            <div class="kv-trio">
              <div class="kv-cell" :class="telemetryInjected ? 'sage' : 'amber'">
                <span>Pressure</span>
                <strong>{{ telemetryInjected ? '0.90' : 'MISSING' }}</strong>
              </div>
              <div class="kv-cell amber">
                <span>Pipe Age</span>
                <strong>MISSING</strong>
              </div>
              <div class="kv-cell">
                <span>Family</span>
                <strong>{{ pipelineFamily === 'gas_transmission' ? 'Gas Trans.' : pipelineFamily === 'gas_distribution' ? 'Gas Dist.' : 'Haz. Liq.' }}</strong>
              </div>
            </div>

            <div class="sub-block p1-prov-box">
              <div class="sub-head">
                <span>THREE-STATE PROVENANCE LEDGER</span>
                <small>{{ ledgerRows.length }} core fields</small>
              </div>
              <div class="prov-table">
                <div v-for="row in ledgerRows" :key="row.field" class="prov-row">
                  <code class="pr-k">{{ row.field }}</code>
                  <span class="pr-v">{{ row.value }}</span>
                  <span class="chip sm" :class="row.tone">{{ row.shortState }}</span>
                </div>
              </div>
              <p class="prov-rule-note">
                Missing SCADA fields never default to <code>0.0</code> / <code>False</code>; dependent predicates are conservatively gated.
              </p>
            </div>

            <div class="sub-block">
              <div class="sub-head">
                <span>REQUIRED CAPABILITIES</span>
                <small>{{ requiredCapabilities.length }} matched</small>
              </div>
              <div class="cap-wrap">
                <span v-for="cap in requiredCapabilities" :key="cap" class="cap-tag">{{ cap }}</span>
              </div>
            </div>
          </section>

          <!-- CENTER COLUMN: 5-Stage Hybrid Pipeline + GuardPatch Trace + Before/After -->
          <section class="card p1-center">
            <div class="card-head">
              <div>
                <span class="eyebrow">GUIDE DISPATCH ENGINE</span>
                <h2>5-Stage Hybrid Pipeline &amp; Guard Audit</h2>
              </div>
              <div class="head-meta">
                <span class="chip terracotta">{{ patches.length }} GuardPatches</span>
                <span class="chip" :class="notEvalCount > 0 ? 'amber' : failCount > 0 ? 'crimson' : 'sage'">{{ truthfulPlanStatus }}</span>
              </div>
            </div>

            <div class="engine-split">
              <div class="engine-left p1-mod-pipeline">
                <div class="hub-panel p1-hub-box">
                  <div class="sub-head">
                    <span>HYBRID PIPELINE · 1 LLM CALL + DETERMINISTIC GUARD</span>
                    <small>5/5 Executed</small>
                  </div>

                  <div class="hub-stage">
                    <svg class="hub-lines" viewBox="0 0 420 250" preserveAspectRatio="none" aria-hidden="true">
                      <defs>
                        <marker id="arr-gray" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="5.5" markerHeight="5.5" orient="auto">
                          <path d="M 0 1 L 7 4 L 0 7 z" fill="#9A9589" />
                        </marker>
                        <marker id="arr-warm" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="5.5" markerHeight="5.5" orient="auto">
                          <path d="M 0 1 L 7 4 L 0 7 z" fill="#C46A4A" />
                        </marker>
                        <marker id="arr-sage" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="5.5" markerHeight="5.5" orient="auto">
                          <path d="M 0 1 L 7 4 L 0 7 z" fill="#2E825E" />
                        </marker>
                        <marker id="arr-amber" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="5.5" markerHeight="5.5" orient="auto">
                          <path d="M 0 1 L 7 4 L 0 7 z" fill="#C48329" />
                        </marker>
                      </defs>
                      <circle cx="210" cy="122" r="96" fill="none" stroke="#E2DDD2" stroke-width="1.3" stroke-dasharray="4 4" />
                      <circle cx="210" cy="122" r="66" fill="none" stroke="#E8E4DA" stroke-width="1.2" />
                      <line x1="142" y1="50" x2="174" y2="82" class="hl-line" marker-end="url(#arr-gray)" />
                      <line x1="278" y1="50" x2="246" y2="82" class="hl-line" marker-end="url(#arr-gray)" />
                      <line x1="142" y1="124" x2="158" y2="124" class="hl-line warm" marker-end="url(#arr-warm)" />
                      <line x1="262" y1="124" x2="278" y2="124" class="hl-line sage" marker-end="url(#arr-sage)" />
                      <line x1="210" y1="164" x2="210" y2="196" class="hl-line amber" marker-end="url(#arr-amber)" />
                    </svg>

                    <div class="hub-node n-tl">
                      <div class="hn-top"><b>S1 · Data Intake</b><i>RUN</i></div>
                      <span>Provenance tagged</span>
                    </div>

                    <div class="hub-node n-tr">
                      <div class="hn-top">
                        <b>S2 · Safety KB</b>
                        <button type="button" class="micro-btn" @click="activeModule = 'rules'">KB ↗</button>
                      </div>
                      <span>50 occ · 76 rules</span>
                    </div>

                    <div class="hub-core">
                      <span class="hc-icon" aria-hidden="true">
                        <svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8">
                          <circle cx="10" cy="10" r="3.2" />
                          <path d="M10 2.5v2.8M10 14.7v2.8M2.5 10h2.8M14.7 10h2.8" />
                        </svg>
                      </span>
                      <span class="hc-eyebrow">GUIDE CORE</span>
                      <strong>5/5</strong>
                      <small>{{ failCount }} FAIL · {{ notEvalCount }} Hold</small>
                    </div>

                    <div class="hub-node n-ml" :class="preFailCount > 0 ? 'warn' : ''">
                      <div class="hn-top"><b>S3 · LLM Draft</b><i>1 CALL</i></div>
                      <span>{{ preFailCount > 0 ? `Raw · ${preFailCount} FAIL` : 'Raw · 0 FAIL' }}</span>
                    </div>

                    <div class="hub-node n-mr sage">
                      <div class="hn-top"><b>S4 · Det. Guard</b><i>{{ displayLatency }}</i></div>
                      <span>{{ patches.length }} patches</span>
                    </div>

                    <div class="hub-node n-bc" :class="notEvalCount > 0 ? 'amber' : 'sage'">
                      <div class="hn-top"><b>S5 · 3-Valued Verifier</b><i>{{ routeDecision }}</i></div>
                      <span>{{ passCount }} PASS · {{ notEvalCount }} NOT_EVAL · {{ failCount }} FAIL</span>
                    </div>
                  </div>
                </div>

                <div class="trace-panel p1-trace-box">
                  <div class="sub-head">
                    <span>GUARDPATCH AUDIT TRACE ({{ patches.length }} DETERMINISTIC FIXES)</span>
                    <button type="button" class="micro-btn" @click="activeModule = 'audit'">Audit Log ↗</button>
                  </div>
                  <div v-if="patchTableRows.length === 0" class="no-patch-note">
                    Zero deterministic edits needed on this case — valid LLM plan preserved untouched (non-interference).
                  </div>
                  <div v-else class="trace-table">
                    <div v-for="row in patchTableRows" :key="row.idx" class="trace-row">
                      <span class="tr-id">#{{ row.idx }}</span>
                      <div class="tr-main">
                        <code class="tr-rule">{{ row.ruleId }}</code>
                        <span class="tr-act">{{ row.action }}</span>
                      </div>
                      <span class="tr-basis">{{ row.basis }}</span>
                    </div>
                  </div>
                </div>
              </div>

              <!-- Before vs After Guard -->
              <div class="engine-right p1-diff-box">
                <div class="diff-card after">
                  <div class="dc-top">
                    <div>
                      <span class="dc-eyebrow">AFTER GUARD (GUIDE)</span>
                      <h3>Guarded Plan (ŷ)</h3>
                    </div>
                    <span class="chip" :class="failCount > 0 ? 'crimson' : notEvalCount > 0 ? 'amber' : 'sage'">
                      {{ failCount > 0 ? `${failCount} FAIL` : notEvalCount > 0 ? `0 FAIL · ${routeDecision}` : '7/7 PASS' }}
                    </span>
                  </div>

                  <div class="dc-roles">
                    <div><span>Primary</span><code>{{ guardedCandidate.primary }}</code><em>{{ occTitle(guardedCandidate.primary) }}</em></div>
                    <div><span>Support</span><code>{{ supportCodes.join(', ') || '—' }}</code></div>
                    <div><span>Crew / Conf</span><code>{{ guardedCandidate.crew }} · conf={{ Number(guardedCandidate.confidence || 0).toFixed(2) }}</code></div>
                  </div>

                  <div class="dc-metrics">
                    <div class="dm-item sage"><span>PASS</span><b>{{ passCount }}/7</b></div>
                    <div class="dm-item" :class="notEvalCount > 0 ? 'amber' : 'neutral'"><span>NOT_EVAL</span><b>{{ notEvalCount }}</b></div>
                    <div class="dm-item" :class="failCount > 0 ? 'crimson' : 'sage'"><span>FAIL</span><b>{{ failCount }}</b></div>
                    <div class="dm-item terracotta"><span>PATCHES</span><b>{{ patches.length }}</b></div>
                  </div>

                  <p class="dc-note">
                    <template v-if="patches.length > 0">
                      {{ patches.length }} traceable GuardPatch edit(s) verified under <code>{{ activeEngine === 'r26_v2' ? 'R26 v2' : 'frozen vNext' }}</code>; zero unlogged edits.
                    </template>
                    <template v-else>
                      All guarded predicates satisfied natively; GuardPipeline preserved candidate without spurious edits.
                    </template>
                  </p>
                </div>

                <div class="diff-card before" :class="{ clean: preFailCount === 0 }">
                  <div class="dc-top">
                    <div>
                      <span class="dc-eyebrow">BEFORE GUARD (RAW LLM)</span>
                      <h3>Single-Shot Draft (y₀)</h3>
                    </div>
                    <span class="chip" :class="preFailCount > 0 ? 'crimson' : 'sage'">
                      {{ preFailCount > 0 ? `${preFailCount} HARD FAIL` : '0 HARD FAIL' }}
                    </span>
                  </div>

                  <div class="dc-roles">
                    <div><span>Primary</span><code>{{ rawCandidate.primary }}</code><em>{{ occTitle(rawCandidate.primary) }}</em></div>
                    <div><span>Support</span><code>{{ (rawCandidate.support || []).join(', ') || '—' }}</code></div>
                    <div><span>Crew / Conf</span><code>{{ rawCandidate.crew }} · conf={{ Number(rawCandidate.confidence || 0).toFixed(2) }}</code></div>
                  </div>

                  <div class="dc-metrics">
                    <div class="dm-item neutral"><span>PASS</span><b>{{ prePassCount }}/7</b></div>
                    <div class="dm-item amber"><span>NOT_EVAL</span><b>{{ preNotEvalCount }}</b></div>
                    <div class="dm-item" :class="preFailCount > 0 ? 'crimson' : 'sage'"><span>FAIL</span><b>{{ preFailCount }}</b></div>
                    <div class="dm-item neutral"><span>LLM CALLS</span><b>1</b></div>
                  </div>

                  <p class="dc-note" :class="{ err: preFailCount > 0 }">
                    <template v-if="preFailCount > 0">
                      <strong>Pre-Guard Violation:</strong> {{ (apiData?.pre_verification?.hard_violations || ['Mandatory rule omission']).join('; ') }}
                    </template>
                    <template v-else>
                      Single-shot draft passed pre-guard checks (preventive HSO patches: {{ patches.length }}).
                    </template>
                  </p>
                </div>
              </div>
            </div>
          </section>

          <!-- RIGHT COLUMN: Guarded Dispatch Roster -->
          <aside class="card p1-right p1-roster-box">
            <div class="card-head">
              <div>
                <span class="eyebrow">GUARDED OUTPUT</span>
                <h2>Dispatch Roster</h2>
              </div>
              <button type="button" class="micro-btn" @click="activeModule = 'roles'">Registry ↗</button>
            </div>

            <div class="lead-card">
              <div class="lc-top">
                <span class="lc-role">PRIMARY LEAD</span>
                <span class="chip terracotta sm">
                  {{ rawCandidate.primary !== guardedCandidate.primary ? 'Guard Promoted' : 'Verified Lead' }}
                </span>
              </div>
              <div class="lc-main">
                <strong>{{ occTitle(guardedCandidate.primary) }}</strong>
                <code class="lc-code">{{ guardedCandidate.primary }}</code>
              </div>
              <div class="lc-meta">GB 32167-2015 · Level-{{ severityTier }} {{ faultType.replace('FAULT_', '') }}</div>
            </div>

            <div class="roster-list">
              <div class="sub-head">
                <span>ASSIGNED SUPPORT &amp; CREW</span>
                <small>{{ supportCodes.length }} roles + crew</small>
              </div>
              <div v-for="m in rosterSupportRows" :key="m.role" class="roster-row">
                <div class="rr-top">
                  <span class="rr-role">{{ m.role }}</span>
                  <span class="chip sm" :class="m.tone">{{ m.badge }}</span>
                </div>
                <strong>{{ m.name }}</strong>
                <code>{{ m.code }}</code>
              </div>
            </div>

            <div class="route-callout" :class="notEvalCount > 0 ? 'amber' : 'sage'">
              <div class="rc-top">
                <span>CONSERVATIVE ROUTER</span>
                <strong>ROUTE: {{ routeDecision }}</strong>
              </div>
              <p>
                {{ notEvalCount > 0
                  ? `${passCount}/7 PASS · ${notEvalCount} NOT_EVALUABLE · ${failCount} FAIL. Held for human review.`
                  : `All ${passCount}/7 predicates PASS with supplied telemetry. Ready for operator signoff.` }}
              </p>
            </div>

            <button type="button" class="cta-btn" @click="activePage = 'safety'">
              <span>Safety Gate &amp; Human Approval</span>
              <span>→</span>
            </button>
          </aside>
        </div>
      </main>

      <!-- PAGE 02: SAFETY GATE & HUMAN SIGNOFF -->
      <main v-show="activePage === 'safety'" class="ind-page">
        <section class="ind-banner">
          <div class="bn-left">
            <span class="bn-tag">STAGE 02 · VERIFICATION &amp; APPROVAL</span>
            <strong>Guarded Plan (ŷ) · {{ caseUid }}</strong>
            <span class="chip" :class="notEvalCount > 0 ? 'amber' : failCount > 0 ? 'crimson' : 'sage'">{{ truthfulPlanStatus }}</span>
            <span class="chip terracotta">{{ patches.length }} GuardPatches Logged</span>
          </div>
          <div class="bn-right">
            <span class="bn-kv"><em>Primary:</em> <b>{{ guardedCandidate.primary }}</b></span>
            <span class="bn-kv"><em>Crew:</em> <b>{{ guardedCandidate.crew }}</b></span>
            <span class="bn-kv"><em>Verifier:</em> <b>0 LLM Calls · {{ displayLatency }}</b></span>
          </div>
        </section>

        <div class="p2-grid">
          <section class="card p2-matrix-box">
            <div class="card-head">
              <div>
                <span class="eyebrow">DETERMINISTIC THREE-VALUED VERIFIER</span>
                <h2>P1–P7 Verification Matrix</h2>
              </div>
              <div class="filter-bar" role="group" aria-label="Rule verdict filter">
                <button type="button" :class="{ active: ruleFilter === 'all' }" @click="ruleFilter = 'all'">All {{ ruleVerdicts.length }}</button>
                <button type="button" :class="{ active: ruleFilter === 'pass' }" @click="ruleFilter = 'pass'">PASS {{ passCount }}</button>
                <button type="button" :class="{ active: ruleFilter === 'not_eval' }" @click="ruleFilter = 'not_eval'">NOT_EVAL {{ notEvalCount }}</button>
                <button type="button" :class="{ active: ruleFilter === 'fail' }" @click="ruleFilter = 'fail'">FAIL {{ failCount }}</button>
              </div>
            </div>

            <div class="h-strip">
              <div v-for="chip in keyProvChips" :key="chip.id" class="h-chip" :class="{ warn: chip.missing }">
                <div class="hc-top">
                  <span class="hc-id">{{ chip.id }}</span>
                  <em :class="chip.missing ? 'amber' : 'neutral'">{{ chip.state }}</em>
                </div>
                <div class="hc-txt">
                  <strong>{{ chip.label }}</strong>
                  <span>{{ chip.value }}</span>
                </div>
              </div>
            </div>

            <div class="p-table">
              <div class="pt-head">
                <span>RULE</span>
                <span>PREDICATE &amp; EVIDENCE</span>
                <span>PRE → POST</span>
                <span>VERDICT</span>
              </div>
              <button
                v-for="r in filteredRules"
                :key="r.id"
                type="button"
                class="pt-row"
                :class="[
                  r.post === 'FAIL' ? 'fail' : r.post === 'NOT_EVALUABLE' ? 'warn' : 'pass',
                  { selected: selectedRuleId === r.id }
                ]"
                @click="selectedRuleId = r.id"
              >
                <span class="pt-id">{{ r.id }}</span>
                <div class="pt-copy">
                  <strong>{{ r.name }}</strong>
                  <span>{{ r.note }}</span>
                </div>
                <span class="pt-trans" :class="{ repaired: r.badge === 'REPAIRED' }">
                  <template v-if="r.badge === 'REPAIRED'">FAIL → PASS</template>
                  <template v-else-if="r.post === 'NOT_EVALUABLE'">GATED</template>
                  <template v-else-if="r.post === 'FAIL'">HARD FAIL</template>
                  <template v-else>VERIFIED</template>
                </span>
                <span class="chip sm" :class="r.post === 'FAIL' ? 'crimson' : r.post === 'NOT_EVALUABLE' ? 'amber' : 'sage'">
                  {{ r.post === 'PASS' ? '✓ PASS' : r.post === 'FAIL' ? '✕ FAIL' : '△ NOT_EVALUABLE' }}
                </span>
              </button>
            </div>

            <div class="matrix-summary">
              <span><strong>Evaluated:</strong> 7 Predicates</span>
              <span>·</span>
              <span class="ms-sage"><strong>{{ passCount }} PASS</strong></span>
              <span>·</span>
              <span class="ms-amber"><strong>{{ notEvalCount }} NOT_EVALUABLE</strong></span>
              <span>·</span>
              <span><strong>{{ failCount }} FAIL</strong></span>
              <span>·</span>
              <span class="ms-terra"><strong>{{ repairedCount }} Repaired</strong></span>
            </div>

            <footer class="matrix-foot">
              Missing telemetry fields (<code>MISSING_UNKNOWN</code>) deterministically gate dependent predicates to <code>NOT_EVALUABLE</code> — never silently defaulted to <code>0.0</code> / <code>False</code>.
            </footer>
          </section>

          <aside class="p2-right">
            <section class="card router-card p2-router-box" :class="notEvalCount > 0 ? 'amber-rail' : 'sage-rail'">
              <div class="rc-header">
                <div>
                  <span class="eyebrow">CONSERVATIVE ROUTER VERDICT</span>
                  <strong class="rc-title">ROUTE: {{ escalated ? 'ESCALATED' : routeDecision }}</strong>
                  <p class="rc-reason">{{ routeReason }}</p>
                </div>
                <span class="chip" :class="notEvalCount > 0 ? 'amber' : failCount > 0 ? 'crimson' : 'sage'">{{ truthfulPlanStatus }}</span>
              </div>

              <div class="rc-counts">
                <div class="rcc sage"><span>PASS</span><b>{{ passCount }}/{{ ruleVerdicts.length }}</b></div>
                <div class="rcc" :class="notEvalCount > 0 ? 'amber' : 'neutral'"><span>NOT_EVALUABLE</span><b>{{ notEvalCount }}</b></div>
                <div class="rcc" :class="failCount > 0 ? 'crimson' : 'neutral'"><span>FAIL</span><b>{{ failCount }}</b></div>
              </div>

              <div class="rationale-block">
                <div class="sub-head">
                  <span>GUARDPATCH &amp; ROUTING RATIONALE</span>
                  <button type="button" class="micro-btn" @click="activeModule = 'audit'">Audit Log ↗</button>
                </div>
                <div v-for="(n, idx) in auditNotes" :key="idx" class="rat-item">
                  <span class="chip sm" :class="n.tone">{{ n.tag }}</span>
                  <p>{{ n.text }}</p>
                </div>
              </div>
            </section>

            <section class="card approval-card p2-signoff-box">
              <div class="ap-head">
                <div>
                  <span class="eyebrow">FINAL HUMAN APPROVAL STAGE</span>
                  <h2>Pre-Dispatch Operator Signoff</h2>
                </div>
                <span class="gate-badge" :class="{ ready: !isSyntheticMode && (signed || reviewRecorded || (allChecked && backendLive && failCount === 0)) }">
                  <svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.7">
                    <rect x="3" y="7" width="10" height="7" rx="1.5" />
                    <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" />
                  </svg>
                  <b>
                    {{
                      isSyntheticMode
                        ? 'Simulation Only'
                        : signed
                          ? 'Approved'
                          : reviewRecorded
                            ? 'Review Logged'
                            : escalated
                              ? 'Escalated'
                              : `Gate · ${confirmedCount}/3 Pending`
                    }}
                  </b>
                </span>
              </div>

              <div class="chk-list">
                <label class="chk-row" :class="{ checked: ackIncident }">
                  <input v-model="ackIncident" type="checkbox" :disabled="signed || reviewRecorded || escalated || isSyntheticMode" />
                  <span class="chk-box">{{ ackIncident ? '✓' : '' }}</span>
                  <span class="chk-copy">
                    <strong>01 · Confirm Incident &amp; Missing Provenance</strong>
                    <small>Level-{{ severityTier }} {{ faultType }} · pressure_ratio &amp; has_ffs_trigger tracked explicitly</small>
                  </span>
                </label>

                <label class="chk-row" :class="{ checked: ackRoster }">
                  <input v-model="ackRoster" type="checkbox" :disabled="signed || reviewRecorded || escalated || isSyntheticMode" />
                  <span class="chk-box">{{ ackRoster ? '✓' : '' }}</span>
                  <span class="chk-copy">
                    <strong>02 · Confirm Guarded Roster &amp; {{ patches.length }} GuardPatches</strong>
                    <small>{{ guardedCandidate.primary }} lead · {{ guardedCandidate.crew }} · {{ supportCodes.length }} support</small>
                  </span>
                </label>

                <label class="chk-row" :class="{ checked: ackTelemetry }">
                  <input v-model="ackTelemetry" type="checkbox" :disabled="signed || reviewRecorded || escalated || isSyntheticMode" />
                  <span class="chk-box">{{ ackTelemetry ? '✓' : '' }}</span>
                  <span class="chk-copy">
                    <strong>03 · Verify Live SCADA Telemetry (P1 / P7 Holds)</strong>
                    <small>Operator verifies field pressure &amp; FFS condition prior to authorization</small>
                  </span>
                </label>
              </div>

              <input
                v-model="auditNote"
                type="text"
                maxlength="140"
                class="note-input"
                :disabled="signed || reviewRecorded || escalated || isSyntheticMode"
                placeholder="Optional dispatcher audit note (e.g., live SCADA pressure confirmation)..."
              />

              <button
                type="button"
                class="approve-btn"
                :disabled="!canAuthorize"
                @click="authorizeDispatch"
              >
                <span class="ap-ico">
                  <svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8">
                    <rect x="3" y="7" width="10" height="7" rx="1.5" />
                    <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" />
                  </svg>
                </span>
                <span class="ap-txt">
                  <strong>
                    {{
                      isSyntheticMode
                        ? 'Simulation Mode · Signoff Locked'
                        : signed
                          ? 'Dispatch Authorized'
                          : reviewRecorded
                            ? 'Operator Review Recorded'
                            : escalated
                              ? 'Escalated to Command'
                              : isAcceptRoute
                                ? 'Approve & Authorize Dispatch'
                                : isReviewRoute
                                  ? 'Record Operator Review'
                                  : 'Authorization Blocked'
                    }}
                  </strong>
                  <small>
                    {{
                      isSyntheticMode
                        ? 'Synthetic counterfactual telemetry active — reset to original incident for operator signoff'
                        : signed
                          ? `Operator signed at ${signedAt} · recorded in Audit Log`
                          : reviewRecorded
                            ? `Review logged at ${signedAt} · held pending live SCADA clearance`
                            : escalated
                              ? 'Logged in Audit Log — click Replan or Reset to reconsider'
                              : !backendLive
                                ? 'Disabled in offline demo mode — connect FastAPI backend to continue'
                                : failCount > 0 || (!isAcceptRoute && !isReviewRoute)
                                  ? `Blocked by ROUTE: ${routeDecision} (${failCount} hard violation(s)) — escalate or replan`
                                  : allChecked
                                    ? isAcceptRoute
                                      ? 'ROUTE: ACCEPT — all 3 checks confirmed, click to authorize release'
                                      : `ROUTE: REVIEW (${notEvalCount} held) — click to record operator review (non-release)`
                                    : `Locked · complete ${3 - confirmedCount} verification check(s) to unlock`
                    }}
                  </small>
                </span>
              </button>

              <div class="alt-actions">
                <button type="button" @click="activePage = 'dispatch'">← Replan</button>
                <button type="button" @click="setTelemetry(!telemetryInjected)">
                  {{ telemetryInjected ? 'Reset Original Case' : '+ Supply Telemetry' }}
                </button>
                <button type="button" class="danger" @click="escalateIncident">Escalate</button>
              </div>

              <div class="auth-boundary">
                <b>Human Authority Boundary:</b> GUIDE is strictly advisory; human dispatchers retain final command and release approval.
              </div>
            </section>
          </aside>
        </div>
      </main>
    </template>

    <!-- =============================================================== -->
    <!-- MODULE 2–5: FULL RULES KB, ROLE REGISTRY, CASE LIBRARY, AUDIT   -->
    <!-- =============================================================== -->
    <RulesKbView v-else-if="activeModule === 'rules'" />
    <RoleRegistryView v-else-if="activeModule === 'roles'" />
    <CaseLibraryView
      v-else-if="activeModule === 'cases'"
      :benchmark-cases="benchmarkCases"
      :active-case-dir="activeCaseDir"
      @open-case="selectCase"
    />
    <AuditLogView
      v-else
      :case-dir="activeCaseDir"
      :case-uid="caseUid"
      :engine="activeEngine"
      :inject-telemetry="telemetryInjected"
      :api-data="apiData"
      :session-events="sessionEvents"
    />
  </div>
</template>

<style scoped>
/* ========================================================================= */
/* MATURE INDUSTRIAL LIGHT HMI x CLAUDE WARM-WHITE DISCIPLINE                */
/* ========================================================================= */
.ind-shell {
  min-height: 100vh;
  background: #F3F1EB;
  color: #1A1917;
  display: flex;
  flex-direction: column;
}

.offline-demo-bar {
  background: #FEF6E7;
  border-bottom: 1px solid #EED29F;
  color: #7C3F08;
  padding: 6px 18px;
  font-size: 11.5px;
}

code {
  font-family: 'JetBrains Mono', 'SFMono-Regular', Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

/* Row 1: Platform Header */
.ind-topbar {
  height: 42px;
  padding: 0 18px;
  background: #FAF9F5;
  border-bottom: 1px solid #DDD8CC;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.tb-left {
  display: flex;
  align-items: center;
  gap: 14px;
}

.tb-brand {
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 14px;
  letter-spacing: 0.03em;
  color: #181816;
}

.tb-mark {
  width: 22px;
  height: 22px;
  border-radius: 5px;
  background: #232426;
  color: #FFFFFF;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.tb-sep {
  width: 1px;
  height: 16px;
  background: #DFDDD7;
}

.tb-nav {
  display: flex;
  align-items: center;
  gap: 16px;
}

.tb-nav-item {
  border: none;
  background: transparent;
  padding: 0 2px;
  cursor: pointer;
  font-size: 12px;
  font-weight: 500;
  color: #77736A;
  height: 42px;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-bottom: 2px solid transparent;
  transition: color 0.14s ease, border-color 0.14s ease;
}

.tb-nav-item:hover {
  color: #181816;
}

.tb-nav-item.active {
  color: #181816;
  font-weight: 600;
  border-bottom-color: #232426;
}

.nav-count {
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 10px;
  font-weight: 700;
  background: #ECEAE3;
  color: #46443F;
  padding: 1px 5px;
  border-radius: 99px;
}

.tb-right {
  display: flex;
  align-items: center;
  gap: 14px;
}

.tb-live {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.05em;
  color: #186A4A;
}

.tb-live i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #9CA3AF;
}

.tb-live i.on {
  background: #186A4A;
}

.tb-mono {
  font-family: 'JetBrains Mono', 'SFMono-Regular', Menlo, monospace;
  font-size: 11.5px;
  color: #52504A;
  font-variant-numeric: tabular-nums;
}

/* Row 2: Strictly Center-Symmetric Workflow Stepper */
.ind-stepbar {
  min-height: 52px;
  padding: 6px 18px;
  background: #F3F1EB;
  border-bottom: 1px solid #DFDAD0;
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 10px;
}

.sb-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sb-case-select {
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 11.5px;
  font-weight: 600;
  color: #181816;
  background: #FFFFFF;
  border: 1px solid #D5D0C4;
  border-radius: 5px;
  padding: 5px 8px;
  max-width: 245px;
  cursor: pointer;
}

.sb-case-pill {
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 11.5px;
  font-weight: 600;
  color: #181816;
  background: #FFFFFF;
  border: 1px solid #DDDBD5;
  border-radius: 4px;
  padding: 3px 8px;
}

.eng-switch,
.cf-switch {
  display: inline-flex;
  background: #ECEBE6;
  border: 1px solid #DCDBD5;
  border-radius: 5px;
  padding: 2px;
  gap: 2px;
}

.eng-switch button,
.cf-switch button {
  border: none;
  background: transparent;
  cursor: pointer;
  padding: 4px 9px;
  border-radius: 4px;
  font-size: 11.5px;
  font-weight: 500;
  color: #5E5B54;
}

.eng-switch button.active,
.cf-switch button.active {
  background: #FFFFFF;
  color: #181816;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
}

.sb-center {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.step-btn {
  width: 224px;
  height: 38px;
  padding: 0 11px;
  border-radius: 6px;
  background: #FFFFFF;
  border: 1px solid #DDDBD5;
  display: flex;
  align-items: center;
  gap: 9px;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s ease;
}

.step-btn.active {
  border-color: #232426;
  box-shadow: inset 3px 0 0 #232426;
}

.step-btn.done {
  border-color: #B7DBC9;
}

.step-num {
  width: 22px;
  height: 22px;
  border-radius: 4px;
  background: #F2F2EE;
  color: #5E5B54;
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.step-btn.active .step-num {
  background: #232426;
  color: #FFFFFF;
}

.step-btn.done .step-num {
  background: #186A4A;
  color: #FFFFFF;
}

.step-copy {
  display: flex;
  flex-direction: column;
  line-height: 1.15;
}

.step-copy strong {
  font-size: 12.5px;
  font-weight: 600;
  color: #181816;
}

.step-copy small {
  font-size: 10.5px;
  color: #6B6860;
}

.step-rail {
  width: 20px;
  height: 1.5px;
  background: #CBC8C0;
}

.step-gate-chip {
  height: 26px;
  padding: 0 9px;
  border-radius: 4px;
  border: 1px solid #DFDDD7;
  background: #FFFFFF;
  color: #524F48;
  font-size: 11px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: 4px;
}

.step-gate-chip.signed {
  border-color: #B7DBC9;
  background: #EEF7F2;
  color: #186A4A;
}

.step-gate-chip.esc {
  border-color: #F2C4C0;
  background: #FDF0EF;
  color: #B42318;
}

.sb-right {
  display: flex;
  justify-content: flex-end;
}

/* Main Page Container */
.ind-page {
  padding: 11px 18px 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* Context Banner */
.ind-banner {
  background: #FFFFFF;
  border: 1px solid #DDD8CC;
  border-left: 3px solid #232426;
  border-radius: 6px;
  padding: 8px 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.bn-left,
.bn-right {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.bn-tag {
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: #52504A;
  background: #F2F2EE;
  padding: 2px 7px;
  border-radius: 3px;
  white-space: nowrap;
}

.bn-uid {
  font-size: 12px;
  font-weight: 600;
  color: #181816;
  white-space: nowrap;
}

.bn-dot {
  color: #C4C1B8;
}

.bn-left strong {
  font-size: 13px;
  color: #181816;
  white-space: nowrap;
}

.bn-sub {
  font-size: 12px;
  color: #625F57;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bn-kv {
  font-size: 12px;
  color: #5E5B54;
  white-space: nowrap;
}

.bn-kv em {
  font-style: normal;
  color: #7A766E;
}

.bn-kv b {
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-weight: 600;
  color: #181816;
}

/* Pure-White Industrial Card */
.card {
  background: #FFFFFF;
  border: 1px solid #DDD8CC;
  border-radius: 7px;
  padding: 12px 13px;
  box-shadow: 0 1px 3px rgba(32, 28, 20, 0.04);
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.eyebrow {
  display: block;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: #6E6A60;
  margin-bottom: 2px;
}

.card-head h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: #1A1917;
  line-height: 1.2;
}

.head-meta {
  display: flex;
  align-items: center;
  gap: 6px;
}

.micro-btn {
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
  font-size: 11px;
  font-weight: 600;
  color: #7A766E;
  white-space: nowrap;
}

.micro-btn:hover {
  color: #B94E2A;
  text-decoration: underline;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2.5px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
  border: 1px solid transparent;
}

.chip.sm {
  padding: 1.5px 6px;
  font-size: 10.5px;
}

.chip.neutral { background: #F3F3F0; color: #46443F; border-color: #E2E0DA; }
.chip.sage { background: #EEF7F2; color: #186A4A; border-color: #C3E2D2; }
.chip.amber { background: #FEF6E7; color: #A45309; border-color: #F0D29C; }
.chip.crimson { background: #FDF0EF; color: #B42318; border-color: #F2C4C0; }
.chip.terracotta { background: #FDF1EC; color: #B94E2A; border-color: #EFCBBF; }

.sub-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.sub-head span {
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.05em;
  color: #67635B;
}

.sub-head small {
  font-size: 11px;
  color: #848078;
}

/* PAGE 01 GRID */
.p1-grid {
  display: grid;
  grid-template-columns: 25% 1fr 25%;
  gap: 12px;
  align-items: stretch;
}

.kv-trio {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 7px;
}

.kv-cell {
  background: #F6F6F3;
  border: 1px solid #E5E3DD;
  border-radius: 5px;
  padding: 7px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.kv-cell.amber { background: #FEF7EA; border-color: #EED4A3; }
.kv-cell.sage { background: #EEF7F2; border-color: #C3E2D2; }

.kv-cell span { font-size: 10.5px; color: #6A665E; }
.kv-cell strong { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 11.5px; font-weight: 700; color: #181816; }
.kv-cell.amber strong { color: #A45309; }
.kv-cell.sage strong { color: #186A4A; }

.sub-block {
  padding-top: 8px;
  border-top: 1px solid #ECEAE4;
}

.prov-table {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.prov-row {
  display: grid;
  grid-template-columns: 1.05fr 0.95fr auto;
  align-items: center;
  gap: 6px;
  padding: 5px 7px;
  border-radius: 4px;
  background: #FAFAFA;
  border: 1px solid #ECEAE4;
}

.pr-k { font-size: 11px; color: #32302C; font-weight: 600; }
.pr-v { font-size: 11.5px; color: #59564F; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prov-rule-note { margin: 7px 0 0; font-size: 11px; line-height: 1.38; color: #6B675E; }

.cap-wrap { display: flex; flex-wrap: wrap; gap: 6px; }
.cap-tag {
  font-size: 11px;
  font-weight: 500;
  color: #36342F;
  background: #F4F4F1;
  border: 1px solid #E3E1DB;
  border-radius: 4px;
  padding: 3px 8px;
}

/* Center Column */
.engine-split {
  flex: 1;
  margin-top: 8px;
  display: grid;
  grid-template-columns: 58% 42%;
  gap: 14px;
  align-items: stretch;
}

.engine-left {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.hub-panel {
  background: #F9F8F4;
  border: 1px solid #E2DDD2;
  border-radius: 6px;
  padding: 9px 9px 8px;
}

.hub-stage {
  position: relative;
  height: 250px;
}

.hub-lines {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.hl-line { stroke: #B8B3A7; stroke-width: 1.5; }
.hl-line.warm { stroke: #D07D5F; stroke-width: 1.7; }
.hl-line.sage { stroke: #4A9875; stroke-width: 1.7; }
.hl-line.amber { stroke: #CE9138; stroke-width: 1.7; }

.hub-node {
  position: absolute;
  width: 128px;
  background: #FFFFFF;
  border: 1px solid #DCD7CB;
  border-radius: 6px;
  padding: 5px 7px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  box-shadow: 0 1px 2px rgba(32, 28, 20, 0.04);
}

.hub-node.warn { border-color: #EBC4BF; background: #FFFDFC; }
.hub-node.sage { border-color: #B9DCC9; }
.hub-node.amber { border-color: #EBD09D; background: #FFFDF8; }

.hn-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 3px;
}

.hn-top b { font-size: 11.5px; font-weight: 700; color: #1A1917; white-space: nowrap; }
.hn-top i {
  font-style: normal;
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 10px;
  font-weight: 700;
  color: #55524B;
  background: #F2F0EA;
  padding: 1px 4px;
  border-radius: 3px;
  white-space: nowrap;
}

.hub-node span { font-size: 11px; color: #5E5B53; }
.n-tl { top: 4px; left: 2px; }
.n-tr { top: 4px; right: 2px; }
.n-ml { top: 100px; left: 2px; }
.n-mr { top: 100px; right: 2px; }
.n-bc { bottom: 2px; left: 50%; transform: translateX(-50%); width: 224px; text-align: left; }

.hub-core {
  position: absolute;
  top: 76px;
  left: 50%;
  transform: translateX(-50%);
  width: 96px;
  height: 86px;
  border-radius: 12px;
  background: #FFFFFF;
  border: 1.5px solid #D4CFC2;
  color: #1A1917;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 1px;
  box-shadow: 0 2px 8px rgba(32, 28, 20, 0.08);
}

.hc-icon {
  width: 22px;
  height: 22px;
  border-radius: 5px;
  background: #EEF6F1;
  color: #186A4A;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 1px;
}

.hc-eyebrow { font-size: 9px; letter-spacing: 0.07em; color: #6E6A60; font-weight: 700; }
.hub-core strong { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 18px; font-weight: 800; color: #1A1917; line-height: 1.05; }
.hub-core small { font-size: 10px; color: #A45309; font-weight: 700; }

.trace-panel {
  flex: 1;
  background: #FFFFFF;
  border: 1px solid #E5E3DD;
  border-radius: 6px;
  padding: 9px 10px;
  display: flex;
  flex-direction: column;
}

.no-patch-note {
  font-size: 12px;
  color: #186A4A;
  background: #EEF7F2;
  border: 1px solid #C3E2D2;
  border-radius: 5px;
  padding: 10px 11px;
}

.trace-table { display: flex; flex-direction: column; gap: 5px; }
.trace-row {
  display: grid;
  grid-template-columns: 24px 1fr auto;
  align-items: center;
  gap: 8px;
  padding: 5px 8px;
  border-radius: 4px;
  background: #F8F8F6;
  border: 1px solid #ECEAE4;
  font-size: 11px;
}

.tr-id { font-family: 'JetBrains Mono', Menlo, monospace; font-weight: 700; color: #B94E2A; }
.tr-main { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.tr-rule { font-size: 10.5px; color: #181816; font-weight: 700; }
.tr-act { font-size: 10.5px; color: #4D4A43; font-weight: 500; }
.tr-basis {
  font-size: 10px;
  font-weight: 600;
  color: #5E5B54;
  background: #FFFFFF;
  border: 1px solid #E2E0DA;
  border-radius: 3px;
  padding: 2px 6px;
  text-align: right;
  white-space: nowrap;
}

.engine-right { display: flex; flex-direction: column; gap: 10px; }
.diff-card {
  flex: 1;
  background: #FFFFFF;
  border: 1px solid #DFDDD7;
  border-radius: 6px;
  padding: 10px 11px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
}

.diff-card.after { border-top: 2.5px solid #186A4A; }
.diff-card.before { border-top: 2.5px solid #B42318; background: #FFFEFD; }
.diff-card.before.clean { border-top-color: #7A766E; }

.dc-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; }
.dc-eyebrow { display: block; font-size: 9.5px; font-weight: 700; letter-spacing: 0.06em; color: #747067; }
.dc-top h3 { margin: 0; font-size: 13.5px; font-weight: 700; color: #181816; }

.dc-roles {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px 8px;
  background: #F7F7F5;
  border-radius: 4px;
  font-size: 11px;
}

.dc-roles div { display: flex; align-items: baseline; gap: 6px; }
.dc-roles span { width: 58px; flex-shrink: 0; color: #6E6A61; font-size: 10.5px; }
.dc-roles code { font-weight: 700; color: #181816; font-size: 11px; }
.dc-roles em { font-style: normal; color: #5E5B54; font-size: 10.5px; }

.dc-metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 5px; }
.dm-item { border: 1px solid #E5E3DD; background: #FAFAFA; border-radius: 4px; padding: 4px 5px; text-align: center; }
.dm-item.sage { background: #EEF7F2; border-color: #C3E2D2; }
.dm-item.amber { background: #FEF6E7; border-color: #F0D29C; }
.dm-item.crimson { background: #FDF0EF; border-color: #F2C4C0; }
.dm-item.terracotta { background: #FDF1EC; border-color: #EFCBBF; }
.dm-item span { display: block; font-size: 9px; font-weight: 700; color: #6B675E; }
.dm-item b { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 12px; font-weight: 700; color: #181816; }
.dm-item.sage b { color: #186A4A; }
.dm-item.amber b { color: #A45309; }
.dm-item.crimson b { color: #B42318; }
.dm-item.terracotta b { color: #B94E2A; }

.dc-note { margin: 0; font-size: 11.5px; line-height: 1.38; color: #46443F; }
.dc-note.err { color: #912018; }

/* Right Column */
.lead-card {
  background: #FAFAFA;
  border: 1px solid #E2E0DA;
  border-left: 3px solid #B94E2A;
  border-radius: 6px;
  padding: 9px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.lc-top { display: flex; align-items: center; justify-content: space-between; }
.lc-role { font-size: 10px; font-weight: 700; letter-spacing: 0.06em; color: #706C63; }
.lc-main { display: flex; align-items: baseline; justify-content: space-between; gap: 6px; }
.lc-main strong { font-size: 13.5px; font-weight: 700; color: #181816; }
.lc-code { font-size: 12px; font-weight: 700; color: #B94E2A; }
.lc-meta { font-size: 11px; color: #66635B; }

.roster-list { display: flex; flex-direction: column; gap: 7px; flex: 1; }
.roster-row {
  padding: 8px 10px;
  border: 1px solid #E7E5DF;
  border-radius: 5px;
  background: #FFFFFF;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.rr-top { display: flex; align-items: center; justify-content: space-between; }
.rr-role { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #747067; }
.roster-row strong { font-size: 12.5px; font-weight: 600; color: #181816; }
.roster-row code { font-size: 11px; color: #59564F; }

.route-callout { border-radius: 6px; padding: 9px 10px; border: 1px solid #E5E3DD; }
.route-callout.amber { background: #FEF7EA; border-color: #EED29F; }
.route-callout.sage { background: #EEF7F2; border-color: #C3E2D2; }
.rc-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 3px; }
.rc-top span { font-size: 10px; font-weight: 700; letter-spacing: 0.05em; color: #6E6A61; }
.rc-top strong { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 12px; color: #A45309; }
.route-callout.sage .rc-top strong { color: #186A4A; }
.route-callout p { margin: 0; font-size: 11.5px; line-height: 1.38; color: #4D4942; }

.cta-btn {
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

.cta-btn:hover { background: #33363A; }

/* PAGE 02 GRID */
.p2-grid {
  display: grid;
  grid-template-columns: 58% 1fr;
  gap: 12px;
  align-items: stretch;
}

.filter-bar {
  display: inline-flex;
  background: #F2F2EE;
  border: 1px solid #E2E0DA;
  border-radius: 5px;
  padding: 2px;
  gap: 2px;
}

.filter-bar button {
  border: none;
  background: transparent;
  cursor: pointer;
  padding: 3px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
  color: #5E5B54;
}

.filter-bar button.active { background: #232426; color: #FFFFFF; }

.h-strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 7px; }
.h-chip {
  background: #F9F8F4;
  border: 1px solid #E2DDD2;
  border-radius: 5px;
  padding: 6px 8px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.h-chip.warn { background: #FEF7EA; border-color: #EED29F; }
.hc-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; }
.hc-id {
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 10.5px;
  font-weight: 700;
  color: #52504A;
  background: #FFFFFF;
  border: 1px solid #DFDDD7;
  border-radius: 4px;
  padding: 1px 5px;
}

.hc-txt { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.hc-txt strong { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 11px; color: #181816; }
.hc-txt span { font-size: 10.5px; color: #625F57; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.h-chip em { font-style: normal; font-family: 'JetBrains Mono', Menlo, monospace; font-size: 9.5px; font-weight: 700; white-space: nowrap; }
.h-chip em.amber { color: #A45309; }
.h-chip em.neutral { color: #52504A; }

.p-table { display: flex; flex-direction: column; gap: 6px; flex: 1; }
.pt-head {
  display: grid;
  grid-template-columns: 44px 1fr 104px 132px;
  gap: 8px;
  padding: 5px 10px;
  background: #F4F4F1;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: #6A665E;
}

.pt-row {
  display: grid;
  grid-template-columns: 44px 1fr 104px 132px;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 5px;
  border: 1px solid #E7E5DF;
  background: #FFFFFF;
  text-align: left;
  cursor: pointer;
}

.pt-row.warn { background: #FFFDF8; border-color: #F0D9AD; }
.pt-row.selected { border-color: #C3DFCF; background: #F9FCFA; }

.pt-id {
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 11.5px;
  font-weight: 700;
  color: #181816;
  background: #F3F3F0;
  border: 1px solid #DFDDD7;
  border-radius: 4px;
  padding: 3px 0;
  text-align: center;
}

.pt-row.warn .pt-id { background: #FEF6E7; border-color: #EED29F; color: #A45309; }
.pt-copy { display: flex; flex-direction: column; }
.pt-copy strong { font-size: 12.5px; font-weight: 600; color: #181816; }
.pt-copy span { font-size: 11px; color: #625F57; }
.pt-trans { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 10.5px; font-weight: 600; color: #6B675E; }
.pt-trans.repaired { color: #B94E2A; font-weight: 700; }

.matrix-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 5px;
  background: #F6F6F3;
  border: 1px solid #E5E3DD;
  font-size: 11.5px;
  color: #46443F;
  margin-top: 4px;
}

.matrix-summary .ms-sage { color: #186A4A; }
.matrix-summary .ms-amber { color: #A45309; }
.matrix-summary .ms-terra { color: #B94E2A; }
.matrix-foot { padding-top: 8px; border-top: 1px solid #ECEAE4; font-size: 11px; color: #625F57; }

.p2-right { display: flex; flex-direction: column; gap: 14px; }
.router-card.amber-rail { border-left: 3px solid #D97706; }
.router-card.sage-rail { border-left: 3px solid #186A4A; }
.rc-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
.rc-title { display: block; font-family: 'JetBrains Mono', Menlo, monospace; font-size: 17px; font-weight: 700; color: #A45309; line-height: 1.2; }
.router-card.sage-rail .rc-title { color: #186A4A; }
.rc-reason { margin: 2px 0 0; font-size: 11.5px; color: #5E5B54; }

.rc-counts { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; }
.rcc { padding: 6px 9px; border-radius: 5px; border: 1px solid #E5E3DD; background: #FAFAFA; display: flex; align-items: center; justify-content: space-between; }
.rcc.sage { background: #EEF7F2; border-color: #C3E2D2; }
.rcc.amber { background: #FEF6E7; border-color: #F0D29C; }
.rcc.crimson { background: #FDF0EF; border-color: #F2C4C0; }
.rcc span { font-size: 10px; font-weight: 700; color: #67635B; }
.rcc b { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 13px; color: #181816; }
.rcc.sage b { color: #186A4A; }
.rcc.amber b { color: #A45309; }
.rcc.crimson b { color: #B42318; }

.rationale-block { padding-top: 8px; border-top: 1px solid #ECEAE4; display: flex; flex-direction: column; gap: 5px; }
.rat-item { display: flex; align-items: flex-start; gap: 7px; }
.rat-item p { margin: 0; font-size: 11.5px; line-height: 1.35; color: #3D3B36; }

.approval-card { flex: 1; border-color: #CFCBC2; border-left: 3.5px solid #232426; background: #FFFFFF; }
.ap-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
.ap-head h2 { margin: 0; font-size: 15px; font-weight: 700; color: #181816; line-height: 1.2; }
.gate-badge { display: inline-flex; align-items: center; gap: 5px; padding: 3px 8px; border-radius: 4px; background: #FEF6E7; border: 1px solid #EED29F; color: #A45309; font-size: 11px; }
.gate-badge.ready { background: #EEF7F2; border-color: #C3E2D2; color: #186A4A; }

.chk-list { display: flex; flex-direction: column; gap: 6px; }
.chk-row { display: flex; align-items: flex-start; gap: 8px; padding: 7px 9px; border-radius: 5px; border: 1px solid #E5E3DD; background: #FAFAFA; cursor: pointer; }
.chk-row.checked { background: #EEF7F2; border-color: #C3E2D2; }
.chk-row input { display: none; }
.chk-box { width: 15px; height: 15px; border-radius: 3px; border: 1.5px solid #B5B1A8; background: #FFFFFF; display: inline-flex; align-items: center; justify-content: center; font-size: 10.5px; font-weight: 700; color: #FFFFFF; margin-top: 2px; flex-shrink: 0; }
.chk-row.checked .chk-box { background: #186A4A; border-color: #186A4A; }
.chk-copy { display: flex; flex-direction: column; }
.chk-copy strong { font-size: 12px; font-weight: 600; color: #181816; }
.chk-copy small { font-size: 11px; color: #625F57; }

.note-input { width: 100%; height: 32px; padding: 0 10px; border-radius: 5px; border: 1px solid #DFDDD7; background: #FFFFFF; font-size: 11.5px; color: #181816; }

.approve-btn { width: 100%; padding: 8px 12px; border: none; border-radius: 6px; background: #232426; color: #FFFFFF; display: flex; align-items: center; gap: 10px; text-align: left; cursor: pointer; }
.approve-btn:disabled { background: #ECEBE6; color: #706C63; border: 1px solid #D9D6CE; cursor: not-allowed; }
.ap-ico { width: 24px; height: 24px; border-radius: 4px; background: rgba(255, 255, 255, 0.14); display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; }
.approve-btn:disabled .ap-ico { background: #E1DFD8; color: #6E6A61; }
.ap-txt { display: flex; flex-direction: column; line-height: 1.2; }
.ap-txt strong { font-size: 12.5px; font-weight: 700; }
.ap-txt small { font-size: 10.5px; opacity: 0.85; }

.alt-actions { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; }
.alt-actions button { height: 30px; border-radius: 5px; border: 1px solid #DFDDD7; background: #FFFFFF; color: #36342F; font-size: 11.5px; font-weight: 600; cursor: pointer; }
.alt-actions button:hover { background: #F7F5EF; }
.alt-actions button.danger { color: #B42318; border-color: #EFC6C2; }
.auth-boundary { padding-top: 7px; border-top: 1px solid #ECEAE4; font-size: 11px; color: #625F57; }

@media (max-width: 1200px) {
  .p1-grid,
  .p2-grid,
  .engine-split {
    grid-template-columns: 1fr;
  }
  .ind-stepbar {
    grid-template-columns: 1fr;
    gap: 8px;
  }
}
</style>
